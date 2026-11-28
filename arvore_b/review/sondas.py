"""Sondas da Fase 2: cada uma tenta provar um defeito suspeito do codigo bruto."""
import sys, os, random, tempfile, time
sys.path.insert(0, sys.argv[1])
from bplustree import BPlusTree, T_LEAF, T_INT
from mock_buffer import MockBuffer
D = tempfile.mkdtemp()

def invariantes(t):
    """Percorre a arvore inteira e devolve a lista de violacoes encontradas."""
    erros, folhas_prof = [], set()
    def visita(b, nivel, lo, hi, is_root):
        page = t.buffer.pin(t.path, b)
        tipo = bytes(page[0:1])
        if tipo == T_LEAF:
            recs, _ = t._read_leaf(page); t.buffer.unpin(t.path, b)
            folhas_prof.add(nivel)
            if not is_root and len(recs) < t.leaf_min:
                erros.append("folha %d com %d < min %d" % (b, len(recs), t.leaf_min))
            ks = [t._key(r) for r in recs]
            if ks != sorted(ks): erros.append("folha %d fora de ordem" % b)
            for k in ks:
                if (lo is not None and k < lo) or (hi is not None and k >= hi):
                    erros.append("folha %d chave %r fora de [%r,%r)" % (b, k, lo, hi)); break
            return
        keys, ptrs = t._read_internal(page); t.buffer.unpin(t.path, b)
        if not is_root and len(ptrs) < t.int_min:
            erros.append("interno %d com %d filhos < min %d" % (b, len(ptrs), t.int_min))
        bounds = [lo] + keys + [hi]
        for i, c in enumerate(ptrs):
            visita(c, nivel + 1, bounds[i], bounds[i + 1], False)
    visita(t.root, 1, None, None, True)
    if len(folhas_prof) > 1: erros.append("folhas em profundidades %s" % folhas_prof)
    return erros

print("== S1: bulk_load com fill < 1 respeita a ocupacao minima?")
for fill, n in ((0.7, 25), (0.5, 17), (0.7, 3968 - 3)):
    buf = MockBuffer()
    t = BPlusTree.create(os.path.join(D, "s1.bpt"), buf, ["id", "x"], "id")
    t.bulk_load([(i, 0) for i in range(n)], fill)
    print("  fill=%.1f n=%d ->" % (fill, n), invariantes(t)[:3] or "OK")

print("== S2: requisicoes = acertos + faltas?")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s2.bpt"), buf, ["id", "x"], "id")
t.bulk_load([(i, 0) for i in range(3968)])
s = buf.stats(); print("  apos bulk_load:", s["requests"], "req vs", s["hits"] + s["misses"], "acertos+faltas")

print("== S3: excecao no meio de Insert deixa pin pendurado?")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s3.bpt"), buf, ["id", "x"], "id")
try: t.Insert((1, 2 ** 40))
except Exception as e: print("  excecao:", type(e).__name__, "| pins pendentes:", buf.pinned_count(), "| n_records:", t.n_records)

print("== S4: Read() via cursor - requisicoes por registro lido")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s4.bpt"), buf, ["id", "x"], "id")
t.bulk_load([(i, 0) for i in range(3968)])
buf.clear(); buf.reset_counters(); t.Reset(); n = 0
while t.Read() is not None: n += 1
s = buf.stats(); print("  %d registros, %d requisicoes, %d leituras fisicas (scan_pages faria 128/128)" % (n, s["requests"], s["physical_reads"]))

print("== S5: cursor apos Delete com fusao (cursor aponta para bloco liberado?)")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s5.bpt"), buf, ["id", "x"], "id", leaf_capacity=4, fanout=4)
for i in range(12): t.Insert((i, i))
t.Find(9)
for i in (8, 9, 10, 11, 7, 6): t.Delete(i)
try: print("  Read() devolveu:", t.FindNext(), "| proximo Read:", t.Read())
except Exception as e: print("  excecao:", type(e).__name__, e)

print("== S6: crescimento do arquivo (blocos FREE nao reaproveitados)")
random.seed(42); buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s6.bpt"), buf, ["id", "x"], "id")
t.bulk_load([(i, 0) for i in range(3968)])
ids = list(range(3968))
for _ in range(5):
    random.shuffle(ids)
    for i in ids[:2000]: t.Delete(i)
    for i in ids[:2000]: t.Insert((i, 0))
print("  ", t.stats())

print("== S7: bulk_load em arvore que ja teve registros (n_free / blocos velhos)")
buf = MockBuffer()
t = BPlusTree.create(os.path.join(D, "s7.bpt"), buf, ["id", "x"], "id", leaf_capacity=4, fanout=4)
for i in range(40): t.Insert((i, 0))
for i in range(40): t.Delete(i)
t.bulk_load([(i, 0) for i in range(8)])
print("  ", t.stats(), "| tamanho do arquivo apos flush:", (buf.flush_all(), os.path.getsize(t.path) // 4096)[1], "blocos")

print("== S8: custo de CPU da descida (desempacota o no interno inteiro)")
buf = MockBuffer(); t = BPlusTree.create(os.path.join(D, "s8.bpt"), buf, ["id", "x"], "id")
t.bulk_load([(i, 0) for i in range(3968)])
t0 = time.perf_counter()
for i in range(20000): t._find_leaf((i % 3968,))
print("  %.1f us por descida" % ((time.perf_counter() - t0) / 20000 * 1e6))

print("== S9: insercao crescente (aluno_id sequencial) - ocupacao das folhas")
buf = MockBuffer(); t = BPlusTree.create(os.path.join(D, "s9.bpt"), buf, ["id", "x"], "id")
for i in range(3968): t.Insert((i, 0))
print("  ", t.stats(), "-> ocupacao media %.0f%%" % (100 * 3968 / (t.n_leaves * t.leaf_cap)))

print("== S10: estresse com verificacao de invariantes a cada 50 passos")
random.seed(42)
for unique in (True, False):
    buf = MockBuffer()
    if unique: t = BPlusTree.create(os.path.join(D, "s10.bpt"), buf, ["id", "k"], "id", True, leaf_capacity=4, fanout=4)
    else: t = BPlusTree.create(os.path.join(D, "s10.bpt"), buf, ["id", "k"], "k", False, "id", leaf_capacity=4, fanout=4)
    ref, bad = {}, None
    for step in range(5000):
        if random.random() < 0.55 or not ref:
            i = random.randint(1, 800)
            if i in ref: continue
            r = (i, random.randint(0, 15)); t.Insert(r); ref[i] = r
        else:
            i = random.choice(list(ref)); r = ref.pop(i)
            t.Delete(i) if unique else t.Delete(r[1], i)
        if step % 50 == 0:
            e = invariantes(t)
            if e: bad = (step, e[:2]); break
    print("  ", "unique" if unique else "not_unique", "->", bad or "OK", "| pins:", buf.pinned_count())

print("== S11: tabela pequena cabe no buffer? buffer cheio de pins")
buf = MockBuffer(n_pages=2)
t = BPlusTree.create(os.path.join(D, "s11.bpt"), buf, ["id", "x"], "id", leaf_capacity=4, fanout=4)
try:
    for i in range(30): t.Insert((i, 0))
    for i in range(30): t.Delete(i)
    print("   OK com 2 paginas")
except Exception as e: print("  ", type(e).__name__, e)
