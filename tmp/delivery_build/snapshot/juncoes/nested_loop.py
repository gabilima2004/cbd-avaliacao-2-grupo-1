"""Nested-loop em blocos.

Com M páginas de trabalho: M - 2 páginas guardam um lote da relação externa,
1 página lê a relação interna e 1 página fica para a saída.
A relação externa é a menor (em páginas).

Custo teórico (Silberschatz; Elmasri/Navathe), em blocos lidos:
    b_ext + ceil(b_ext / (M - 2)) * b_int
O nested-loop em blocos não usa índice: lê as duas tabelas por varredura.
"""
import math

from .comum import campos, chave, paginas


class NestedLoopBlocos:
    nome = 'nested_loop_blocos'

    def __init__(self, buffer, paginas_trabalho=16):
        if paginas_trabalho < 3 or (buffer is not None and paginas_trabalho > buffer.capacity):
            raise ValueError('paginas_trabalho deve estar entre 3 e a capacidade do buffer')
        self.buffer = buffer
        self.M = paginas_trabalho
        self.stats = {}
        self.last_access = {}

    def custo_teorico(self, b_esq, b_dir):
        b_ext, b_int = min(b_esq, b_dir), max(b_esq, b_dir)
        return b_ext + math.ceil(b_ext / (self.M - 2)) * b_int

    def join(self, esquerda, direita, campo):
        c_esq, c_dir = campos(campo)
        b_esq, b_dir = paginas(esquerda), paginas(direita)
        externa_esq = b_esq <= b_dir
        if externa_esq:
            ext, inn, k_ext, k_inn = esquerda, direita, chave(c_esq), chave(c_dir)
        else:
            ext, inn, k_ext, k_inn = direita, esquerda, chave(c_dir), chave(c_esq)
        self.last_access = {'esquerda': 'scan', 'direita': 'scan'}
        self.stats = {'externa': 'esquerda' if externa_esq else 'direita',
                      'lotes_externos': 0, 'varreduras_internas': 0, 'pares': 0,
                      'max_paginas_lote': 0,
                      'custo_teorico': self.custo_teorico(b_esq, b_dir)}
        por_lote = self.M - 2

        # O lote é contado em páginas, não em registros: uma página com poucos
        # registros ocupa a mesma página de memória que uma cheia.
        lote, n_pag = [], 0
        for page in ext.scan_pages():
            lote.extend(page)
            n_pag += 1
            if n_pag == por_lote:
                yield from self._processa_lote(lote, n_pag, inn, k_ext, k_inn, externa_esq)
                lote, n_pag = [], 0
        if n_pag:
            yield from self._processa_lote(lote, n_pag, inn, k_ext, k_inn, externa_esq)

    def _processa_lote(self, lote, n_pag, inn, k_ext, k_inn, externa_esq):
        s = self.stats
        s['lotes_externos'] += 1
        s['max_paginas_lote'] = max(s['max_paginas_lote'], n_pag)
        # Dicionário só sobre o lote (no máximo M - 2 páginas): acelera a
        # comparação em CPU sem mudar o número de blocos lidos.
        tabela = {}
        for raw in lote:
            tabela.setdefault(k_ext(raw), []).append(raw)
        s['varreduras_internas'] += 1
        for page in inn.scan_pages():
            for r in page:
                for e in tabela.get(k_inn(r), ()):
                    s['pares'] += 1
                    yield (e, r) if externa_esq else (r, e)


def nested_loop_blocos(esquerda, direita, campo, buffer, paginas_trabalho=16):
    """Atalho no formato do contrato do plano."""
    return NestedLoopBlocos(buffer, paginas_trabalho).join(esquerda, direita, campo)
