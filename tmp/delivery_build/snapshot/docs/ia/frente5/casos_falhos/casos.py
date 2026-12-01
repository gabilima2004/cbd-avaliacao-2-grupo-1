"""Casos da revisão da Frente 5, rodados contra uma versão do pacote juncoes.

Uso (na raiz do repositório):
    python docs/ia/frente5/casos_falhos/casos.py docs/ia/frente5/codigo_bruto_v1   # v1
    python docs/ia/frente5/casos_falhos/casos.py .                                   # atual

Cada caso imprime OK ou FALHOU com os números medidos. Os mesmos casos, com as
mesmas asserções, são rodados antes e depois da correção.
"""
import importlib.util
import os
import random
import sys
import tempfile

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
sys.path.insert(0, RAIZ)

from buffer_heap import BufferPool, FileManager, HeapFile, registro  # noqa: E402


def carrega(base, nome='juncoes_em_teste'):
    pasta = os.path.join(os.path.abspath(base), 'juncoes')
    spec = importlib.util.spec_from_file_location(
        nome, os.path.join(pasta, '__init__.py'),
        submodule_search_locations=[pasta])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nome] = mod
    spec.loader.exec_module(mod)
    return mod


class TabelaEsparsa:
    """Páginas com um registro cada (heap depois de muitas exclusões)."""

    def __init__(self, registros):
        self.regs = registros
        self.data_blocks = len(registros)

    def scan_pages(self):
        for r in self.regs:
            yield [r]


def base(n_a, n_i, seed=42):
    rnd = random.Random(seed)
    alunos = [(i, 100000 + i, rnd.randrange(100)) for i in range(n_a)]
    insc = [(i, rnd.randrange(n_a), rnd.randrange(1, 65)) for i in range(n_i)]
    return alunos, insc


def com_heaps(n_a, n_i, fn):
    alunos, insc = base(n_a, n_i)
    with tempfile.TemporaryDirectory() as d:
        pool = BufferPool(FileManager(d), 32, 'LRU')
        try:
            a, i = HeapFile(pool, 'aluno'), HeapFile(pool, 'inscricao')
            for r in alunos:
                a.insert(registro.encode(*r))
            for r in insc:
                i.insert(registro.encode(*r))
            pool.drop_all()
            pool.reset_stats()
            return fn(pool, a, i)
        finally:
            pool.close()


def caso(nome, ok, detalhe):
    print(f"{'OK     ' if ok else 'FALHOU '} {nome}: {detalhe}")
    return ok


def main():
    j = carrega(sys.argv[1] if len(sys.argv) > 1 else RAIZ)
    resultados = []

    # C1. Lote do nested-loop com páginas incompletas: M=4 => lotes de 2 páginas.
    ext = TabelaEsparsa([registro.encode(k, 0, 0) for k in range(40)])
    inn = TabelaEsparsa([registro.encode(0, k, 0) for k in range(60)])
    op = j.NestedLoopBlocos(None, 4)
    n = sum(1 for _ in op.join(ext, inn, (0, 1)))
    resultados.append(caso('C1 nested-loop guarda no máximo M-2 páginas por lote',
                           op.stats['varreduras_internas'] == 20,
                           f"varreduras da interna={op.stats['varreduras_internas']} "
                           f"(esperado 20 = 40 páginas / 2), pares={n}"))

    # C2-C5. Sort-merge grande-grande (128 x 128 blocos), M = 16.
    def smj(pool, a, i):
        op = j.SortMerge(pool, 16)
        pares = sum(1 for _ in op.join(a, i, (0, 1)))
        antes = pool.stats()
        pool.flush()
        depois = pool.stats()
        return op, pares, antes, depois

    op, pares, antes, depois = com_heaps(3968, 3968, smj)
    teorico_livro = 768   # Silberschatz: b(2*ceil(log_{M-1}(b/M)) + 1) por lado
    es = depois['physical_reads'] + depois['physical_writes']
    resultados.append(caso('C2 sort-merge fica perto da fórmula do livro (<= 1,1x)',
                           es <= 1.1 * teorico_livro,
                           f'E/S={es} (L={depois["physical_reads"]} G={depois["physical_writes"]}), '
                           f'livro={teorico_livro}, pares={pares}'))
    gravadas_no_flush = depois['physical_writes'] - antes['physical_writes']
    resultados.append(caso('C3 corridas descartadas não são gravadas depois da junção',
                           gravadas_no_flush == 0,
                           f'gravações no flush depois da junção={gravadas_no_flush}'))
    resultados.append(caso('C4 requisições ao buffer por página, não por registro (<= 2x livro)',
                           depois['requests'] <= 2 * teorico_livro,
                           f'requisições={depois["requests"]}'))
    resultados.append(caso('C5 custo teórico informado é o da fórmula do livro',
                           op.stats['custo_teorico'] == teorico_livro,
                           f"custo_teorico={op.stats['custo_teorico']}"))

    # C6. Lado pequeno (8 blocos) cabe na memória ao lado das corridas: não é gravado.
    def smj_pp(pool, a, i):
        op = j.SortMerge(pool, 16)
        sum(1 for _ in op.join(a, i, (0, 1)))
        pool.flush()
        s = pool.stats()
        return s['physical_reads'] + s['physical_writes']

    es_pp = com_heaps(248, 248, smj_pp)
    resultados.append(caso('C6 pequena-pequena: um lado fica na memória (E/S <= 32)',
                           es_pp <= 32, f'E/S={es_pp} (livro 16; 32 = um lado gravado e relido)'))

    print('FALHAS', resultados.count(False))
    return 1 if False in resultados else 0


if __name__ == '__main__':
    raise SystemExit(main())
