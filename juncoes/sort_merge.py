"""Sort-merge join com ordenação externa.

Memória: M páginas de trabalho (paginas_trabalho).

1. Preparação de cada lado:
   - já ordenado: a tabela entrega scan_pages() em ordem do campo da junção
     (atributo `ordem`, como na B+ primária) e é lida direto, sem ordenar;
   - senão, passo 0 da ordenação externa: lê M - 1 páginas, ordena em memória e
     grava uma corrida temporária. O lado maior é preparado primeiro. O lado
     menor fica só na memória (sem gravar) se couber ao lado do que o outro
     lado precisa no merge final.
2. Redução: o merge final abre uma página por corrida, mais as páginas do lado
   em memória, mais uma de saída. Se isso passar de M, junta só as menores
   corridas necessárias (no máximo M - 1 por vez), e não um passo inteiro.
3. Merge final: intercala as corridas de cada lado e casa as chaves iguais.
   Os registros da esquerda com a mesma chave formam o grupo guardado; os da
   direita passam um a um (na mestre-detalhe, o grupo é um aluno).

As corridas passam pelo buffer pool e são descartadas no fim, inclusive em erro
ou quando o consumidor para no meio.

Custo teórico (Silberschatz, sort-merge com o último merge junto da junção),
em blocos transferidos, sem gravar o resultado, por lado com b páginas:
    ordenado:   b
    senão:      b * (2 * ceil(log_{M-1}(ceil(b / (M - 1)))) + 1)
"""
import heapq
import math

from buffer_heap import SLOTS

from .comum import caminho_disponivel, campos, chave, paginas
from .corrida import Corrida


class MemoriaInsuficiente(RuntimeError):
    pass


class _Lado:
    def __init__(self, nome, tabela, k, b):
        self.nome, self.tabela, self.k, self.b = nome, tabela, k, b
        self.tipo = None            # 'ordenado', 'memoria' ou 'corridas'
        self.memoria = None
        self.paginas_mem = 0
        self.corridas = []

    def paginas_no_merge(self):
        if self.tipo == 'ordenado':
            return 1
        if self.tipo == 'memoria':
            return self.paginas_mem
        return len(self.corridas)

    def registros(self):
        if self.tipo == 'ordenado':
            for page in self.tabela.scan_pages():
                yield from page
        elif self.tipo == 'memoria':
            yield from self.memoria
        else:
            yield from heapq.merge(*(c.le() for c in self.corridas), key=self.k)


class SortMerge:
    nome = 'sort_merge'

    def __init__(self, buffer, paginas_trabalho=16, prefixo='smj'):
        if not 3 <= paginas_trabalho <= buffer.capacity:
            raise ValueError('paginas_trabalho deve estar entre 3 e a capacidade do buffer')
        self.buffer = buffer
        self.M = paginas_trabalho
        self.prefixo = prefixo
        self.stats = {}
        self.last_access = {}

    def custo_teorico(self, b, ordenado):
        if ordenado or b == 0:
            return b
        corridas, passes = math.ceil(b / (self.M - 1)), 0
        while corridas > 1:
            corridas = math.ceil(corridas / (self.M - 1))
            passes += 1
        return b * (2 * passes + 1)

    # --- auxiliares ---------------------------------------------------------
    def _memoria(self, paginas_em_uso):
        if paginas_em_uso > self.M:
            raise MemoriaInsuficiente('o operador excedeu paginas_trabalho')
        self.stats['max_paginas_memoria'] = max(self.stats['max_paginas_memoria'],
                                                paginas_em_uso)

    def _grava(self, registros):
        c = Corrida(self.buffer, self.prefixo)
        try:
            c.grava(registros)
        except BaseException:
            c.descarta()
            raise
        self.stats['paginas_temp_gravadas'] += c.paginas
        return c

    def _prepara(self, lado, reservado):
        """Passo 0. `reservado`: páginas que o outro lado usará no merge final,
        ou None se o outro lado ainda vai ser preparado (então não guarda nada)."""
        limite_mem = 0 if reservado is None else self.M - 1 - reservado
        buf, pags = [], 0
        for page in lado.tabela.scan_pages():
            buf.extend(page)
            pags += 1
            self._memoria(pags)
            if pags == self.M - 1:
                self._memoria(pags + 1)
                buf.sort(key=lado.k)
                lado.corridas.append(self._grava(buf))
                buf, pags = [], 0
        buf.sort(key=lado.k)
        if not lado.corridas and pags <= limite_mem:
            lado.tipo, lado.memoria, lado.paginas_mem = 'memoria', buf, pags
        else:
            if buf:
                self._memoria(pags + 1)
                lado.corridas.append(self._grava(buf))
            lado.tipo = 'corridas'
        self.stats['corridas_iniciais'][lado.nome] = len(lado.corridas)

    def _reduz(self, esq, dir_):
        while True:
            excesso = esq.paginas_no_merge() + dir_.paginas_no_merge() + 1 - self.M
            if excesso <= 0:
                return
            candidatos = [x for x in (esq, dir_) if x.tipo == 'corridas' and len(x.corridas) > 1]
            if not candidatos:
                raise MemoriaInsuficiente('o merge final não cabe em paginas_trabalho')
            lado = max(candidatos, key=lambda x: len(x.corridas))
            k = min(excesso + 1, self.M - 1, len(lado.corridas))
            lado.corridas.sort(key=lambda c: c.paginas)
            grupo, resto = lado.corridas[:k], lado.corridas[k:]
            self._memoria(k + 1)
            nova = self._grava(heapq.merge(*(c.le() for c in grupo), key=lado.k))
            for c in grupo:
                c.descarta()
            lado.corridas = resto + [nova]
            self.stats['merges_parciais'] += 1

    # --- junção -------------------------------------------------------------
    def join(self, esquerda, direita, campo):
        c_esq, c_dir = campos(campo)
        esq = _Lado('esquerda', esquerda, chave(c_esq), paginas(esquerda))
        dir_ = _Lado('direita', direita, chave(c_dir), paginas(direita))
        ord_e = caminho_disponivel(esquerda, c_esq) == 'ordered'
        ord_d = caminho_disponivel(direita, c_dir) == 'ordered'
        self.last_access = {'esquerda': 'ordered' if ord_e else 'scan',
                            'direita': 'ordered' if ord_d else 'scan'}
        self.stats = {'corridas_iniciais': {'esquerda': 0, 'direita': 0},
                      'merges_parciais': 0, 'paginas_temp_gravadas': 0,
                      'lado_em_memoria': None, 'max_paginas_memoria': 0, 'pares': 0,
                      'custo_teorico': (self.custo_teorico(esq.b, ord_e)
                                        + self.custo_teorico(dir_.b, ord_d))}
        if ord_e:
            esq.tipo = 'ordenado'
        if ord_d:
            dir_.tipo = 'ordenado'
        try:
            a_ordenar = sorted((x for x in (esq, dir_) if x.tipo is None),
                               key=lambda x: -x.b)
            for i, lado in enumerate(a_ordenar):
                outro = dir_ if lado is esq else esq
                reservado = outro.paginas_no_merge() if outro.tipo else None
                self._prepara(lado, reservado)
                if lado.tipo == 'memoria':
                    self.stats['lado_em_memoria'] = lado.nome
            self._reduz(esq, dir_)
            em_uso = esq.paginas_no_merge() + dir_.paginas_no_merge() + 1
            self._memoria(em_uso)
            yield from self._merge_join(esq, dir_, em_uso)
        finally:
            for c in esq.corridas + dir_.corridas:
                c.descarta()
            esq.memoria = dir_.memoria = None

    def _merge_join(self, esq, dir_, em_uso):
        # Grupo da esquerda: cabe na memória livre; se o lado já está em
        # memória, o grupo não ocupa nada além disso.
        # O resultado é lazy. A página já reservada para saída pode guardar o
        # grupo, junto com o restante de M que não está em páginas de entrada.
        livre = self.M - em_uso + 1
        limite_grupo = None if esq.tipo == 'memoria' else livre * SLOTS
        it_e, it_d = esq.registros(), dir_.registros()
        k_e, k_d = esq.k, dir_.k
        e, d = next(it_e, None), next(it_d, None)
        while e is not None and d is not None:
            ke, kd = k_e(e), k_d(d)
            if ke < kd:
                e = next(it_e, None)
            elif ke > kd:
                d = next(it_d, None)
            else:
                grupo = []
                while e is not None and k_e(e) == ke:
                    if limite_grupo is not None and len(grupo) == limite_grupo:
                        raise MemoriaInsuficiente(
                            f'chave {ke}: grupo da esquerda maior que {limite_grupo} '
                            'registros (NOT UNIQUE x NOT UNIQUE com grupo grande)')
                    grupo.append(e)
                    if limite_grupo is not None:
                        self._memoria(em_uso - 1 + math.ceil(len(grupo) / SLOTS))
                    e = next(it_e, None)
                while d is not None and k_d(d) == ke:
                    for g in grupo:
                        self.stats['pares'] += 1
                        yield g, d
                    d = next(it_d, None)


def sort_merge(esquerda, direita, campo, buffer, paginas_trabalho=16):
    """Atalho no formato do contrato do plano."""
    return SortMerge(buffer, paginas_trabalho).join(esquerda, direita, campo)
