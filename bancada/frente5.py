"""Adaptadores da Frente 5 (nested-loop em blocos e sort-merge) para a bancada.

Seguem o contrato de `bancada/core.py`: recebem `JoinRequest` e devolvem
`JoinExecution`. Não geram dados, não limpam nem zeram o Buffer Pool, não
cronometram e não escrevem CSV; isso fica com `measure_join`.

Caminho ordenado no sort-merge: a B+ primária da frente 2 (`BPlusPrimarySource`)
entrega `scan_pages()` em ordem da chave da árvore (`tree.key_idx`). Quando essa
chave é o campo da junção, o lado é marcado com `ordem = campo` e o sort-merge
lê as folhas direto, sem gerar corridas. Na Inscrição em B+, a chave é
`aluno_id` com desempate por `inscricao_id`: a saída já sai ordenada por
`aluno_id`.
"""

from juncoes import NestedLoopBlocos, SortMerge

from .core import JoinExecution, JoinRequest


SCENARIOS = ('full_scan', 'primary_secondary', 'secondary_secondary')


def _campo(key):
    if not isinstance(key, int) or isinstance(key, bool):
        raise TypeError('as junções da frente 5 recebem o campo da chave como inteiro')
    return key


def _scan_path(source):
    # Mesmos rótulos do PHJ: o nested-loop e a ordenação leem por varredura.
    if hasattr(source, 'primary'):
        return 'clustered_data_scan'
    if hasattr(source, 'tree'):
        return 'bplus_leaf_scan'
    if hasattr(source, 'table'):
        return 'hash_full_scan'
    return 'scan'


def ordenada_por(source, campo):
    """True se `scan_pages()` da fonte sai em ordem do campo da junção."""
    tree = getattr(source, 'tree', None)
    if tree is not None:
        return tree.key_idx == campo
    return getattr(source, 'ordem', None) == campo


class FonteOrdenada:
    """Embrulho que declara a ordem física da fonte para o sort-merge.

    Não lê nada por conta própria: repassa `scan_pages()` e `data_blocks`.
    """

    def __init__(self, source, campo):
        self.source = source
        self.ordem = campo

    @property
    def data_blocks(self):
        return self.source.data_blocks

    def scan_pages(self):
        yield from self.source.scan_pages()


def _check(request: JoinRequest, allowed=()):
    unknown = set(request.options) - set(allowed)
    if unknown:
        raise ValueError(f'opções desconhecidas: {sorted(unknown)}')


class BlockNestedLoopJoinAdapter:
    name = 'block_nested_loop_join'

    def __init__(self):
        self.log = []   # métricas de cada execução, na ordem em que rodaram

    def access_paths(self, request, scenario):
        if scenario not in SCENARIOS:
            raise ValueError(f'cenário de acesso indisponível: {scenario}')
        # Nested-loop em blocos não usa índice: varre as duas relações.
        return _scan_path(request.relation_r), _scan_path(request.relation_s)

    def estimate_io(self, request, spec):
        op = NestedLoopBlocos(request.buffer, request.memory_pages)
        return op.custo_teorico(spec.r_data_pages, spec.s_data_pages)

    def execute(self, request):
        _check(request)
        op = NestedLoopBlocos(request.buffer, request.memory_pages)
        campo = (_campo(request.key_r), _campo(request.key_s))
        pairs = op.join(request.relation_r, request.relation_s, campo)

        def metrics():
            s = op.stats
            m = {
                'operator_output_pairs': s['pares'],
                'externa': s['externa'],
                'lotes_externos': s['lotes_externos'],
                'varreduras_internas': s['varreduras_internas'],
                'max_paginas_lote': s['max_paginas_lote'],
                'custo_teorico_operador': s['custo_teorico'],
                'acesso_r': op.last_access['esquerda'],
                'acesso_s': op.last_access['direita'],
            }
            self.log.append(m)
            return m

        return JoinExecution(pairs, metrics)


class SortMergeJoinAdapter:
    name = 'sort_merge_join'

    def __init__(self):
        self.log = []

    def _lados(self, request):
        cr, cs = _campo(request.key_r), _campo(request.key_s)
        r, s = request.relation_r, request.relation_s
        ord_r, ord_s = ordenada_por(r, cr), ordenada_por(s, cs)
        return ((FonteOrdenada(r, cr) if ord_r else r),
                (FonteOrdenada(s, cs) if ord_s else s), ord_r, ord_s)

    def access_paths(self, request, scenario):
        if scenario not in SCENARIOS:
            raise ValueError(f'cenário de acesso indisponível: {scenario}')
        _, _, ord_r, ord_s = self._lados(request)

        def path(source, ordenado):
            if ordenado and hasattr(source, 'primary'):
                return 'clustered_ordered_scan'
            return 'bplus_ordered_scan' if ordenado else _scan_path(source) + '+sort'
        return (path(request.relation_r, ord_r), path(request.relation_s, ord_s))

    def estimate_io(self, request, spec):
        _, _, ord_r, ord_s = self._lados(request)
        op = SortMerge(request.buffer, request.memory_pages)
        return (op.custo_teorico(spec.r_data_pages, ord_r)
                + op.custo_teorico(spec.s_data_pages, ord_s))

    def execute(self, request):
        _check(request, ('temp_prefix',))
        r, s, _, _ = self._lados(request)
        op = SortMerge(request.buffer, request.memory_pages,
                       prefixo=request.options.get('temp_prefix', 'smj'))
        campo = (_campo(request.key_r), _campo(request.key_s))
        pairs = op.join(r, s, campo)

        def metrics():
            st = op.stats
            m = {
                'operator_output_pairs': st['pares'],
                'temp_writes': st['paginas_temp_gravadas'],
                'corridas_iniciais_r': st['corridas_iniciais']['esquerda'],
                'corridas_iniciais_s': st['corridas_iniciais']['direita'],
                'merges_parciais': st['merges_parciais'],
                'paginas_temp_gravadas': st['paginas_temp_gravadas'],
                'lado_em_memoria': st['lado_em_memoria'] or '',
                'max_paginas_memoria': st['max_paginas_memoria'],
                'custo_teorico_operador': st['custo_teorico'],
                'acesso_r': op.last_access['esquerda'],
                'acesso_s': op.last_access['direita'],
            }
            self.log.append(m)
            return m

        return JoinExecution(pairs, metrics)


ADAPTERS = {
    BlockNestedLoopJoinAdapter.name: BlockNestedLoopJoinAdapter,
    SortMergeJoinAdapter.name: SortMergeJoinAdapter,
}
