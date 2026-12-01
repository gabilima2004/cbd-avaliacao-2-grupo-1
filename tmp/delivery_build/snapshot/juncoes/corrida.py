"""Arquivo temporário de corrida (run) da ordenação externa.

Formato: páginas sequenciais a partir do bloco 0, sem cabeçalho de arquivo nem
lista de livres (a corrida é escrita uma vez, lida em ordem e descartada).
Cada página: bytes 0-3 = número de registros (uint32); registros a partir do
byte 128, como no heap (128 + 31 x 128 = 4.096).

Toda leitura e gravação passa pelo buffer pool:
- gravar: buffer.allocate (bloco novo, sem leitura) + pin/unpin(dirty=True);
- ler: pin/unpin de uma página por vez, sem página fixada entre yields;
- descartar: tira as páginas do pool sem gravar (o conteúdo morreu).
"""
import itertools
import struct

from buffer_heap import SLOTS, PinError
from buffer_heap.registro import RECORD

HEADER = 128
_N = struct.Struct('<I')
_ids = itertools.count()


class Corrida:
    def __init__(self, buffer, prefixo='smj'):
        self.buffer = buffer
        self.arquivo = f'{prefixo}_{next(_ids)}.run'
        buffer.fm.open(self.arquivo, 'temp')
        self.paginas = 0
        self.registros = 0

    def grava(self, registros):
        b, page, blk, n = self.buffer, None, None, 0
        try:
            for raw in registros:
                if page is None:
                    blk = b.allocate(self.arquivo)
                    page = b.pin(self.arquivo, blk)
                    n = 0
                start = HEADER + RECORD * n
                page[start:start + RECORD] = raw
                n += 1
                self.registros += 1
                if n == SLOTS:
                    _N.pack_into(page, 0, n)
                    b.unpin(self.arquivo, blk, dirty=True)
                    page = None
                    self.paginas += 1
        finally:
            if page is not None:
                _N.pack_into(page, 0, n)
                b.unpin(self.arquivo, blk, dirty=True)
                self.paginas += 1
        return self

    def le(self):
        b = self.buffer
        for blk in range(self.paginas):
            page = b.pin(self.arquivo, blk)
            try:
                n = _N.unpack_from(page, 0)[0]
                recs = [bytes(page[HEADER + RECORD * i:HEADER + RECORD * (i + 1)])
                        for i in range(n)]
            finally:
                b.unpin(self.arquivo, blk)
            yield from recs

    def descarta(self):
        """Tira as páginas da corrida do pool sem gravá-las.

        Usa buffer.remove_file se existir (proposta da frente 6). Na main ainda
        não existe: então remove os quadros diretamente. Páginas já gravadas por
        expulsão continuam contadas, como deve ser.
        """
        b = self.buffer
        if hasattr(b, 'remove_file'):
            b.remove_file(self.arquivo)
            return
        chaves = [k for k in b.frames if k[0] == self.arquivo]
        if any(b.frames[k].pins for k in chaves):
            raise PinError(f'há páginas fixadas em {self.arquivo}')
        for k in chaves:
            del b.frames[k]
