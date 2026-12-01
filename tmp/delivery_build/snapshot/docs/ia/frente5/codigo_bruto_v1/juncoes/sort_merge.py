"""Sort-merge join com ordenação externa.

1. Ordenação externa de cada lado (pulada se a tabela já entrega scan_pages()
   ordenado pelo campo da junção, como a B+ primária):
   - passo 0: lê M páginas, ordena em memória e grava uma corrida temporária;
   - merges de até M - 1 corridas até que as corridas dos dois lados caibam
     juntas no merge final.
2. Merge final: lê as corridas dos dois lados ao mesmo tempo e junta as chaves
   iguais.

As corridas são arquivos heap temporários e passam pelo buffer pool.

Custo teórico (sem contar a escrita do resultado), para cada lado com b páginas:
    ordenação: 2 * b * (1 + passes_de_merge)   (0 se já ordenado)
    merge final: b
"""
import heapq
import itertools
import math

from buffer_heap import HeapFile

from .comum import REGISTROS_POR_PAGINA, caminho_disponivel, campos, chave, paginas

_ids = itertools.count()


class SortMerge:
    nome = 'sort_merge'

    def __init__(self, buffer, paginas_trabalho=16, prefixo='smj'):
        if paginas_trabalho < 3:
            raise ValueError('paginas_trabalho deve ser >= 3')
        self.buffer = buffer
        self.M = paginas_trabalho
        self.prefixo = prefixo
        self.stats = {}
        self.last_access = {}

    def custo_teorico(self, b, ordenado):
        if ordenado:
            return b
        corridas = math.ceil(b / self.M)
        passes = 0 if corridas <= 1 else math.ceil(math.log(corridas, self.M - 1))
        return 2 * b * (1 + passes) + b

    # --- ordenação externa -------------------------------------------------
    def _novo_temp(self):
        nome = f'{self.prefixo}_{next(_ids)}.tmp'
        self.buffer.fm.open(nome, 'temp')
        return HeapFile(self.buffer, nome)

    def _grava_corrida(self, registros):
        h = self._novo_temp()
        for raw in registros:
            h.insert(raw)
        self.stats['paginas_temp_gravadas'] += h.data_blocks
        return h

    def _corridas_iniciais(self, tabela, k):
        limite = self.M * REGISTROS_POR_PAGINA
        corridas, buf = [], []
        for page in tabela.scan_pages():
            buf.extend(page)
            if len(buf) >= limite:
                buf.sort(key=k)
                corridas.append(self._grava_corrida(buf))
                buf = []
        if buf:
            buf.sort(key=k)
            corridas.append(self._grava_corrida(buf))
        return corridas

    @staticmethod
    def _le(corrida):
        for page in corrida.scan_pages():
            yield from page

    def _merge(self, corridas, k):
        return heapq.merge(*(self._le(c) for c in corridas), key=k)

    def _reduz(self, corridas, k, max_corridas):
        while len(corridas) > max_corridas:
            self.stats['passes_merge'] += 1
            novas = []
            for i in range(0, len(corridas), self.M - 1):
                grupo = corridas[i:i + self.M - 1]
                novas.append(self._grava_corrida(self._merge(grupo, k)))
            corridas = novas
        return corridas

    # --- junção ------------------------------------------------------------
    def join(self, esquerda, direita, campo):
        c_esq, c_dir = campos(campo)
        k_esq, k_dir = chave(c_esq), chave(c_dir)
        acesso_esq = caminho_disponivel(esquerda, c_esq)
        acesso_dir = caminho_disponivel(direita, c_dir)
        self.last_access = {'esquerda': acesso_esq, 'direita': acesso_dir}
        b_esq, b_dir = paginas(esquerda), paginas(direita)
        self.stats = {'corridas_iniciais': [0, 0], 'passes_merge': 0,
                      'paginas_temp_gravadas': 0, 'pares': 0,
                      'custo_teorico': (self.custo_teorico(b_esq, acesso_esq == 'ordered')
                                        + self.custo_teorico(b_dir, acesso_dir == 'ordered'))}

        if acesso_esq == 'ordered':
            corr_esq = None
        else:
            corr_esq = self._corridas_iniciais(esquerda, k_esq)
            self.stats['corridas_iniciais'][0] = len(corr_esq)
        if acesso_dir == 'ordered':
            corr_dir = None
        else:
            corr_dir = self._corridas_iniciais(direita, k_dir)
            self.stats['corridas_iniciais'][1] = len(corr_dir)

        # O merge final abre uma página por corrida, mais uma de saída.
        metade = max(1, (self.M - 1) // 2)
        if corr_esq is not None:
            corr_esq = self._reduz(corr_esq, k_esq, metade)
        if corr_dir is not None:
            corr_dir = self._reduz(corr_dir, k_dir, metade)

        it_esq = (self._le_tabela(esquerda) if corr_esq is None
                  else self._merge(corr_esq, k_esq))
        it_dir = (self._le_tabela(direita) if corr_dir is None
                  else self._merge(corr_dir, k_dir))
        yield from self._merge_join(it_esq, it_dir, k_esq, k_dir)

    @staticmethod
    def _le_tabela(tabela):
        for page in tabela.scan_pages():
            yield from page

    def _merge_join(self, it_esq, it_dir, k_esq, k_dir):
        esq = next(it_esq, None)
        dir_ = next(it_dir, None)
        while esq is not None and dir_ is not None:
            ke, kd = k_esq(esq), k_dir(dir_)
            if ke < kd:
                esq = next(it_esq, None)
            elif ke > kd:
                dir_ = next(it_dir, None)
            else:
                grupo_dir = []
                while dir_ is not None and k_dir(dir_) == ke:
                    grupo_dir.append(dir_)
                    dir_ = next(it_dir, None)
                while esq is not None and k_esq(esq) == ke:
                    for d in grupo_dir:
                        self.stats['pares'] += 1
                        yield esq, d
                    esq = next(it_esq, None)


def sort_merge(esquerda, direita, campo, buffer, paginas_trabalho=16):
    """Atalho no formato do contrato do plano."""
    return SortMerge(buffer, paginas_trabalho).join(esquerda, direita, campo)
