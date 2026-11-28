import sys, os, tempfile
sys.path.insert(0, sys.argv[1])
from bplustree import BPlusTree
from mock_buffer import MockBuffer
D = tempfile.mkdtemp()

print("== S3b: estado da folha depois da excecao no Insert")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "a.bpt"), buf, ["id", "x"], "id")
t.Insert((5, 50))
try: t.Insert((7, 2 ** 40))
except Exception: pass
buf.unpin(t.path, 1)  # solta o pin vazado so para poder ler
print("  Scan:", list(t.Scan()), "| n_records:", t.n_records)

print("== S5b: cursor parado numa folha que e fundida e liberada")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "b.bpt"), buf, ["id", "x"], "id", leaf_capacity=4, fanout=4)
for i in range(8): t.Insert((i, i))
# folhas: [0,1] [2,3] [4,5,6,7] -> cursor na 2a folha
t.Reset(); [t.Read() for _ in range(3)]
print("  cursor:", t._cursor, "| folhas antes:", [ (b, r) for b, r in t._leaf_chain(t.first_leaf)])
t.Delete(3)            # 2a folha fica com 1 < min 2 -> funde com a 1a e e liberada
print("  folhas depois:", [ (b, r) for b, r in t._leaf_chain(t.first_leaf)])
print("  tipo do bloco do cursor:", bytes(buf.pin(t.path, t._cursor[0])[0:1])); buf.unpin(t.path, t._cursor[0])
print("  Read() continua devolvendo:", [t.Read() for _ in range(3)])
