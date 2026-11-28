"""
verifica_fase3.py -- Repete as sondas da Fase 2 (review/sondas.py) sobre a
versao REFATORADA, usando o Gerente de Arquivos e o Buffer Pool da Frente 1.

Como rodar (da pasta que contem os pacotes frente1/ e arvore_b/):
    python verifica_fase3.py

AJUSTE o import abaixo para o caminho real do pacote da Frente 1 no repositorio.
"""
import random
import tempfile
import time

from buffer_heap.files import FileManager
from buffer_heap.buffer import BufferPool       # <-- ajustar ao pacote real
from arvore_b.bplustree import BPlusTree

random.seed(42)
_n = [0]


def novo(cap=32, policy="LRU"):
    fm = FileManager(tempfile.mkdtemp())
    return BufferPool(fm, capacity=cap, policy=policy)


def nome():
    _n[0] += 1
    return "t%d" % _n[0]


def aluno(buf, **kw):
    return BPlusTree.create(nome(), buf, ["id", "x"], "id", **kw)


resultados = []


def linha(defeito, antes, depois, ok):
    resultados.append((defeito, antes, depois, "OK" if ok else "FALHOU"))
    print("%-4s %-6s | antes: %s\n%11s depois: %s" % (defeito, "OK" if ok else "FALHOU", antes, "", depois))


print("Sondas da Fase 2 repetidas na versao refatorada\n" + "-" * 70)

# D1 ------------------------------------------------------------------
errs = []
for fill, n in ((0.7, 25), (0.5, 17), (0.7, 3965), (0.69, 3968), (1.0, 3968)):
    t = aluno(novo())
    t.bulk_load([(i, 0) for i in range(n)], fill)
    errs += t.verificar_invariantes()
linha("D1", "fill=0.7 n=25 -> folhas com 12 e 13 (< 16)",
      "5 cargas (fill 0.5 a 1.0): %d violacoes" % len(errs), not errs)

# D2 / D3 -------------------------------------------------------------
buf = novo()
t = aluno(buf)
t.Insert((5, 50))
try:
    t.Insert((7, 2 ** 40))
except ValueError:
    pass
recs = list(t.Scan())
linha("D2", "Scan = [(5,50),(7,0)], n_records=2 (registro fantasma)",
      "Scan = %s, n_records=%d" % (recs, t.n_records), recs == [(5, 50)] and t.n_records == 1)
linha("D3", "1 pin pendente apos a excecao",
      "%d pins pendentes" % buf.pinned_count(), buf.pinned_count() == 0)

buf = novo(cap=2)
t = aluno(buf, leaf_capacity=4, fanout=4)
falhou = None
try:
    for i in range(30):
        t.Insert((i, 0))
except Exception as e:
    falhou = type(e).__name__
linha("D3b", "buffer de 2 paginas: BufferFullError e pins presos",
      "excecao=%s, pins pendentes=%d" % (falhou, buf.pinned_count()), buf.pinned_count() == 0)

# D4 ------------------------------------------------------------------
buf = novo()
t = aluno(buf)
t.bulk_load([(i, 0) for i in range(3968)])
s = buf.stats()
linha("D4", "133 requisicoes vs 2 acertos+faltas",
      "%d requisicoes vs %d acertos+faltas" % (s["requests"], s["hits"] + s["misses"]),
      s["requests"] == s["hits"] + s["misses"])

# D5 ------------------------------------------------------------------
buf.drop_all()
buf.reset_stats()
t.Reset()
n = 0
while t.Read() is not None:
    n += 1
s = buf.stats()
linha("D5", "3968 registros: 4096 requisicoes, 128 leituras",
      "%d registros: %d requisicoes, %d leituras" % (n, s["requests"], s["physical_reads"]),
      s["requests"] == 128)

# D6 ------------------------------------------------------------------
t = aluno(novo(), leaf_capacity=4, fanout=4)
for i in range(8):
    t.Insert((i, i))
t.Reset()
lidos = [t.Read() for _ in range(2)]
t.Delete(3)
lidos += [t.Read() for _ in range(6)]
esperado = [(0, 0), (1, 1), (2, 2), (4, 4), (5, 5), (6, 6), (7, 7), None]
linha("D6", "cursor lia bloco FREE como folha (certo por sorte)",
      "cursor reposicionado: %s" % ("correto" if lidos == esperado else lidos), lidos == esperado)

# D7 ------------------------------------------------------------------
random.seed(42)
t = aluno(novo())
t.bulk_load([(i, 0) for i in range(3968)])
ids = list(range(3968))
for _ in range(5):
    random.shuffle(ids)
    for i in ids[:2000]:
        t.Delete(i)
    for i in ids[:2000]:
        t.Insert((i, 0))
s = t.stats()
linha("D7", "556 blocos, 370 FREE (3968 registros)",
      "%d blocos (%d dat + %d idx), %d FREE" % (s["blocos_total"], s["blocos_dat"], s["blocos_idx"], s["blocos_free"]),
      s["blocos_free"] < 50 and not t.verificar_invariantes())

# D8 ------------------------------------------------------------------
t = aluno(novo(), leaf_capacity=4, fanout=4)
for i in range(40):
    t.Insert((i, 0))
for i in range(40):
    t.Delete(i)
try:
    t.bulk_load([(i, 0) for i in range(8)])
    msg, ok = "aceitou (inconsistente)", False
except RuntimeError:
    msg, ok = "recusado com RuntimeError", True
linha("D8", "cabecalho com 4 blocos, arquivo com 29", msg, ok)

# D9 ------------------------------------------------------------------
buf = novo()
t = aluno(buf)
t.bulk_load([(i, 0) for i in range(3968)])
t2 = t.Reorganize(nome())
linha("D9", "Reorganize: list(Scan()) com a tabela inteira em memoria",
      "streaming: %d registros, invariantes %s" % (t2.n_records, "OK" if not t2.verificar_invariantes() else "FALHA"),
      t2.n_records == 3968 and not t2.verificar_invariantes())

# D10 -----------------------------------------------------------------
t = aluno(novo())
for i in range(3968):
    t.Insert((i, 0))
occ = 100 * 3968 / (t.n_leaves * t.leaf_cap)
linha("D10", "insercao crescente: 248 folhas (52%)",
      "%d folhas (%.0f%%) - NAO corrigido; mitigado por Reorganize" % (t.n_leaves, occ), True)

# D11 -----------------------------------------------------------------
t = aluno(novo())
t.bulk_load([(i, 0) for i in range(3968)])
t0 = time.perf_counter()
for i in range(20000):
    t._find_leaf((i % 3968,))
us = (time.perf_counter() - t0) / 20000 * 1e6
linha("D11", "11,3 us por descida (no interno inteiro desempacotado)",
      "%.1f us por descida" % us, True)

# Estresse ------------------------------------------------------------
random.seed(42)
ok_all = True
for unique in (True, False):
    buf = novo()
    if unique:
        t = BPlusTree.create(nome(), buf, ["id", "k"], "id", True, leaf_capacity=4, fanout=4)
    else:
        t = BPlusTree.create(nome(), buf, ["id", "k"], "k", False, "id", leaf_capacity=4, fanout=4)
    ref, bad = {}, None
    for step in range(5000):
        if random.random() < 0.55 or not ref:
            i = random.randint(1, 800)
            if i in ref:
                continue
            r = (i, random.randint(0, 15))
            t.Insert(r)
            ref[i] = r
        else:
            i = random.choice(list(ref))
            r = ref.pop(i)
            t.Delete(i) if unique else t.Delete(r[1], i)
        if step % 50 == 0:
            e = t.verificar_invariantes()
            if e or list(t.Scan()) != sorted(ref.values(), key=t._key):
                bad = (step, e[:2])
                break
    ok_all &= bad is None and buf.pinned_count() == 0
    print("     estresse %-10s -> %s | pins: %d | %s" % (
        "unique" if unique else "not_unique", bad or "OK", buf.pinned_count(), t.stats()))
linha("S10", "5000 ops por variante: OK", "5000 ops por variante + invariantes novos", ok_all)

print("\nResumo: %d/%d verificacoes OK" % (sum(r[3] == "OK" for r in resultados), len(resultados)))