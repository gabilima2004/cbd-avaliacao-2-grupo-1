"""Fontes físicas reescaneáveis para o PHJ, com registros no codec do heap."""

from buffer_heap import registro
from arvore_b.bplustree import BPlusTree
from hash_externo import HashPrimario


class BPlusPrimarySource:
    def __init__(self, tree: BPlusTree):
        self.tree = tree
        self.buffer = tree.buffer
        self.arquivo = tree.dat

    @property
    def data_blocks(self):
        # Contagem da cadeia de folhas ativas, sem cabeçalho, nós internos ou livres.
        return self.tree.n_leaves

    def scan_pages(self):
        for rows in self.tree.scan_pages():
            yield [registro.encode(*row) for row in rows]


class HashPrimarySource:
    def __init__(self, table: HashPrimario):
        self.table = table
        self.buffer = table.buffer
        self.arquivo = table.arquivo

    @property
    def data_blocks(self):
        # Todos os buckets são percorridos, mesmo vazios; inclui overflow.
        return self.buffer.fm.nblocks(self.arquivo) - 1

    def scan_pages(self):
        yield from self.table.scan_pages()
