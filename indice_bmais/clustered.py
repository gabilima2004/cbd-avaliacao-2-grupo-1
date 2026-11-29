"""Cópia física ordenada com índice B+ por chave secundária."""

from buffer_heap import HeapFile, registro
from .core import BMaisSecundario, check_field


class ClusteredSecondary(BMaisSecundario):
    """Visão de uma geração da tabela base, recarregada após manutenção.

    O índice resolve RIDs no heap ordenado, enquanto a organização primária
    continua servindo seus próprios acessos. A carga ocorre fora da consulta.
    """

    def __init__(self, buffer, name, *, campo=None, rows=None):
        if (campo is None) != (rows is None):
            raise ValueError('criação exige campo e registros; reabertura omite ambos')
        if campo is not None:
            check_field(campo)
        data_name = name + '.cluster'
        index_name = name + '.bplus'
        for filename, kind in ((data_name, 'data'), (index_name, 'index')):
            buffer.fm.open(filename, kind)
            exists = buffer.fm.nblocks(filename) > 0
            if exists == (campo is not None):
                raise ValueError('criação exige arquivos vazios e reabertura exige ambos os arquivos')
        heap = HeapFile(buffer, data_name)
        super().__init__(buffer, index_name, heap, campo=campo)
        self.ordem = self.campo
        if rows is not None:
            for row in sorted(rows, key=lambda row: row[campo]):
                self.insert(row[campo], heap.insert(registro.encode(*row)))

    @property
    def data_blocks(self):
        return self.tabela.data_blocks

    def scan_pages(self):
        yield from self.tabela.scan_pages()
