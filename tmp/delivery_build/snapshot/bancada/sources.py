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

    @property
    def last_access(self):
        return self.tree.ultimo_acesso

    def find_equal(self, campo, valor, acesso='primary'):
        rows = self.tree.find_equal(self.tree.fields[campo], valor, acesso)
        return (registro.encode(*row) for row in rows)

    def find_range(self, campo, limite, operador, acesso='primary'):
        rows = self.tree.find_range(self.tree.fields[campo], limite, operador, acesso)
        return (registro.encode(*row) for row in rows)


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


class SecondaryHeapSource:
    """Heap com índice separado; o scan percorre somente o heap."""

    def __init__(self, heap, index):
        self.heap = heap
        self.index = index
        self.buffer = heap.buffer
        self.arquivo = heap.arquivo

    @property
    def data_blocks(self):
        return self.heap.data_blocks

    def scan_pages(self):
        yield from self.heap.scan_pages()

    def find_rid(self, key):
        yield from self.index.find_rid(key)

    def find(self, key):
        yield from self.index.find(key)
