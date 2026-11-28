"""
test_bplustree.py -- Fase 4: testes unitarios da Arvore B+ primaria (versao refatorada).

Rodar na raiz do repositorio:
    python -m unittest arvore_b.tests.test_bplustree -v

Cada teste termina verificando que nenhuma pagina ficou fixada (pins = 0).
As ordens reduzidas (leaf_capacity/fanout pequenos) forcam divisoes, fusoes e
crescimento da raiz com poucos registros.
"""
import operator
import random
import sqlite3
import tempfile
import unittest

from buffer_heap.files import FileManager
from buffer_heap.buffer import BufferPool
from arvore_b.bplustree import (BPlusTree, DuplicateKeyError, NIL)

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
SQL_OPS = {"<": "<", "<=": "<=", ">": ">", ">=": ">="}


def gerar_alunos(n, seed=42):
    """Aluno(aluno_id, dre, faixa_cr) como no plano do grupo (semente 42)."""
    rnd = random.Random(seed)
    dres = rnd.sample(range(100000, 999999), n)
    return [(i, dres[i - 1], rnd.randint(0, 99)) for i in range(1, n + 1)]


def gerar_inscricoes(n, alunos, seed=42):
    """Inscricao(inscricao_id, aluno_id, turma_id): aluno_id sorteado com repeticao."""
    rnd = random.Random(seed + 1)
    ids = [a[0] for a in alunos]
    return [(i, rnd.choice(ids), rnd.randint(1, 200)) for i in range(1, n + 1)]


class BaseBPlus(unittest.TestCase):
    capacidade = 32
    politica = "LRU"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.fm = FileManager(self.dir)
        self.buf = BufferPool(self.fm, capacity=self.capacidade, policy=self.politica)
        self._n = 0

    def tearDown(self):
        self.assertEqual(self.buf.pinned_count(), 0, "pagina fixada ao fim do teste")
        self.buf.close()

    def nome(self):
        self._n += 1
        return "t%d" % self._n

    def arvore_unique(self, cap=None, fan=None):
        return BPlusTree.create(self.nome(), self.buf, ["id", "x"], "id", unique=True,
                                leaf_capacity=cap, fanout=fan)

    def arvore_not_unique(self, cap=None, fan=None):
        return BPlusTree.create(self.nome(), self.buf, ["id", "k"], "k", unique=False,
                                campo_desempate="id", leaf_capacity=cap, fanout=fan)

    def assertValida(self, t, msg=""):
        self.assertEqual(t.verificar_invariantes(), [], msg)
        self.assertEqual(self.buf.pinned_count(), 0, msg)

    def folhas(self, t):
        return [recs for _b, recs in t._leaf_chain(t.first_leaf)]


# ======================================================================== estrutura
class TestEstrutura(BaseBPlus):
    def test_arvore_vazia(self):
        t = self.arvore_unique()
        self.assertEqual(list(t.Scan()), [])
        self.assertEqual(list(t.find_equal("id", 1)), [])
        self.assertEqual(list(t.find_range("id", 10, "<")), [])
        self.assertIsNone(t.Read())
        self.assertEqual((t.height, t.n_leaves, t.n_internal), (1, 1, 0))
        self.assertValida(t)

    def test_divisao_de_folha(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(4):
            t.Insert((i, 0))
        self.assertEqual((t.height, t.n_leaves), (1, 1))
        t.Insert((4, 0))                       # 5 > 4: divide
        self.assertEqual((t.height, t.n_leaves, t.n_internal), (2, 2, 1))
        self.assertEqual([len(f) for f in self.folhas(t)], [2, 3])
        self.assertValida(t)

    def test_divisao_de_no_interno_e_crescimento_da_raiz(self):
        t = self.arvore_unique(cap=4, fan=4)
        alturas = set()
        for i in range(40):
            t.Insert((i, 0))
            alturas.add(t.height)
            self.assertValida(t, "insercao %d" % i)
        self.assertEqual(alturas, {1, 2, 3, 4})
        self.assertGreater(t.n_internal, 1)
        self.assertEqual([r[0] for r in t.Scan()], list(range(40)))

    def test_insercao_em_ordem_decrescente_e_aleatoria(self):
        for ordem in ("decrescente", "aleatoria"):
            t = self.arvore_unique(cap=4, fan=4)
            ids = list(range(200))
            if ordem == "decrescente":
                ids.reverse()
            else:
                random.Random(42).shuffle(ids)
            for i in ids:
                t.Insert((i, i))
            self.assertValida(t, ordem)
            self.assertEqual([r[0] for r in t.Scan()], list(range(200)))

    def test_fan_out_e_capacidade_reais(self):
        u, n = self.arvore_unique(), self.arvore_not_unique()
        self.assertEqual((u.leaf_cap, u.fanout, u.leaf_min, u.int_min), (31, 510, 16, 255))
        self.assertEqual((n.leaf_cap, n.fanout, n.leaf_min, n.int_min), (31, 340, 16, 170))


# ======================================================================== duplicatas
class TestDuplicatas(BaseBPlus):
    def test_valor_repetido_atravessa_varias_folhas(self):
        t = self.arvore_not_unique(cap=4, fan=4)
        recs = [(i, 7) for i in range(1, 16)] + [(100 + i, 3) for i in range(5)] \
            + [(200 + i, 9) for i in range(5)]
        random.Random(1).shuffle(recs)
        for r in recs:
            t.Insert(r)
            self.assertValida(t)
        folhas_com_7 = sum(1 for f in self.folhas(t) if any(r[1] == 7 for r in f))
        self.assertGreaterEqual(folhas_com_7, 4, "o valor 7 deveria ocupar varias folhas")
        esperado = sorted([r for r in recs if r[1] == 7])
        self.assertEqual(list(t.find_equal("k", 7)), esperado)
        self.assertEqual(t.FindAll(7), esperado)
        # cursor Find/FindNext percorre todas as duplicatas
        got, r = [], t.Find(7)
        while r is not None:
            got.append(r)
            r = t.FindNext()
        self.assertEqual(got, esperado)

    def test_primeira_duplicata_na_folha_anterior(self):
        """A 1a ocorrencia fica no fim de uma folha; a busca nao pode perde-la."""
        t = self.arvore_not_unique(cap=4, fan=4)
        t.bulk_load([(1, 1), (2, 1), (3, 1), (4, 5), (5, 5), (6, 5), (7, 5), (8, 9)])
        self.assertEqual([[r[1] for r in f] for f in self.folhas(t)][0][-1], 5)
        self.assertEqual([r[0] for r in t.find_equal("k", 5)], [4, 5, 6, 7])

    def test_remocao_de_uma_duplicata_especifica(self):
        t = self.arvore_not_unique(cap=4, fan=4)
        for i in range(10):
            t.Insert((i, 5))
        self.assertTrue(t.Delete(5, 3))
        self.assertFalse(t.Delete(5, 3))
        self.assertEqual([r[0] for r in t.find_equal("k", 5)], [0, 1, 2, 4, 5, 6, 7, 8, 9])
        self.assertValida(t)

    def test_chave_composta_repetida_e_recusada(self):
        t = self.arvore_not_unique()
        t.Insert((1, 5))
        with self.assertRaises(DuplicateKeyError):
            t.Insert((1, 5))
        t.Insert((2, 5))                                   # mesmo k, PK diferente: ok
        self.assertEqual(t.n_records, 2)


# ======================================================================== remocao
class TestRemocao(BaseBPlus):
    def _duas_folhas_cheias(self):
        t = self.arvore_unique(cap=4, fan=4)
        t.bulk_load([(i, 0) for i in range(8)])            # [0..3] [4..7]
        self.assertEqual([len(f) for f in self.folhas(t)], [4, 4])
        return t

    def test_remocao_com_redistribuicao(self):
        t = self._duas_folhas_cheias()
        for i in (0, 1, 2):                                 # folha 1 fica com 1 < min 2
            t.Delete(i)
            self.assertValida(t)
        self.assertEqual(t.n_leaves, 2, "redistribuicao nao muda o numero de folhas")
        self.assertEqual([[r[0] for r in f] for f in self.folhas(t)], [[3, 4], [5, 6, 7]])

    def test_remocao_com_fusao_e_queda_da_raiz(self):
        t = self._duas_folhas_cheias()
        for i in (4, 5, 0, 1):                              # as duas folhas ficam com 2 (= min)
            t.Delete(i)
        t.Delete(2)                                         # 1 < min e o irmao tem so o minimo
        self.assertValida(t)
        self.assertEqual((t.n_leaves, t.height, t.n_internal), (1, 1, 0))
        self.assertEqual([r[0] for r in t.Scan()], [3, 6, 7])
        self.assertEqual(t.n_free_dat, 1)
        self.assertEqual(t.n_free_idx, 1)

    def test_fusao_de_nos_internos_ate_esvaziar(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(80):
            t.Insert((i, 0))
        alturas = [t.height]
        ids = list(range(80))
        random.Random(42).shuffle(ids)
        for i in ids:
            self.assertTrue(t.Delete(i))
            self.assertValida(t, "remocao de %d" % i)
            alturas.append(t.height)
        self.assertEqual(alturas[-1], 1)
        self.assertEqual(alturas, sorted(alturas, reverse=True), "altura so pode diminuir")
        self.assertEqual((t.n_records, list(t.Scan())), (0, []))

    def test_remover_inexistente(self):
        t = self._duas_folhas_cheias()
        self.assertFalse(t.Delete(99))
        self.assertEqual(t.n_records, 8)
        self.assertValida(t)

    def test_lista_livre_reaproveita_blocos(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(100):
            t.Insert((i, 0))
        pico = t.stats()["blocos_total"]
        for rodada in range(5):
            for i in range(100):
                t.Delete(i)
            for i in range(100):
                t.Insert((i, 0))
            self.assertValida(t, "rodada %d" % rodada)
        self.assertLessEqual(t.stats()["blocos_total"], pico + 2,
                             "blocos liberados deveriam ser reaproveitados")


# ======================================================================== invariantes sob carga
class TestInvariantes(BaseBPlus):
    def _carga_aleatoria(self, t, unique, n_ops, seed):
        rnd = random.Random(seed)
        ref = {}
        for passo in range(n_ops):
            if rnd.random() < 0.55 or not ref:
                i = rnd.randint(1, n_ops)
                if i in ref:
                    continue
                r = (i, rnd.randint(0, 20))
                t.Insert(r)
                ref[i] = r
            else:
                i = rnd.choice(list(ref))
                r = ref.pop(i)
                self.assertTrue(t.Delete(i) if unique else t.Delete(r[1], i))
            self.assertValida(t, "passo %d" % passo)
        self.assertEqual(list(t.Scan()), sorted(ref.values(), key=t._key))

    def test_invariantes_a_cada_operacao_unique(self):
        self._carga_aleatoria(self.arvore_unique(cap=4, fan=4), True, 1500, 42)

    def test_invariantes_a_cada_operacao_not_unique(self):
        self._carga_aleatoria(self.arvore_not_unique(cap=4, fan=4), False, 1500, 42)


class TestBufferPequenoFIFO(TestInvariantes):
    """Repete a carga com 4 paginas e FIFO: a arvore precisa de no maximo 3 pins."""
    capacidade = 4
    politica = "FIFO"


# ======================================================================== robustez
class TestRobustez(BaseBPlus):
    def test_insert_invalido_nao_altera_nada(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(10):
            t.Insert((i, i))
        antes = list(t.Scan())
        for ruim in [(20, 2 ** 40), (21, -2 ** 40), (22,), (23, 1, 2), (24, "a"), (25, 1.5)]:
            with self.assertRaises(ValueError):
                t.Insert(ruim)
        self.assertEqual(list(t.Scan()), antes)
        self.assertEqual(t.n_records, 10)
        self.assertValida(t)

    def test_cursor_apos_fusao(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(8):
            t.Insert((i, i))
        t.Reset()
        lidos = [t.Read(), t.Read()]
        t.Delete(3)                                   # funde e libera a folha do cursor
        while True:
            r = t.Read()
            lidos.append(r)
            if r is None:
                break
        self.assertEqual([r[0] for r in lidos[:-1]], [0, 1, 2, 4, 5, 6, 7])

    def test_cursor_apos_insercao(self):
        t = self.arvore_unique(cap=4, fan=4)
        for i in range(0, 20, 2):
            t.Insert((i, 0))
        t.Reset()
        primeiros = [t.Read()[0] for _ in range(3)]   # 0 2 4
        t.Insert((5, 0))
        t.Insert((1, 0))                              # antes do cursor: nao deve aparecer
        resto = []
        while (r := t.Read()) is not None:
            resto.append(r[0])
        self.assertEqual(primeiros, [0, 2, 4])
        self.assertEqual(resto, [5, 6, 8, 10, 12, 14, 16, 18])

    def test_bulk_load_exige_arvore_nova(self):
        t = self.arvore_unique()
        t.Insert((1, 1))
        with self.assertRaises(RuntimeError):
            t.bulk_load([(2, 2)])

    def test_bulk_load_rejeita_duplicata_e_fora_de_ordem(self):
        with self.assertRaises(DuplicateKeyError):
            self.arvore_unique().bulk_load([(1, 0), (2, 0), (1, 5)])
        with self.assertRaises(ValueError):
            self.arvore_unique().bulk_load([(1, 0), (3, 0), (2, 0)], ordenado=True)

    def test_bulk_load_respeita_minimo_para_qualquer_fill(self):
        for fill in (0.5, 0.6, 0.69, 0.75, 0.9, 1.0):
            for n in (1, 15, 16, 17, 25, 31, 32, 47, 248, 3965, 3968):
                t = self.arvore_unique()
                t.bulk_load([(i, 0) for i in range(n)], fill)
                self.assertEqual(t.verificar_invariantes(), [], "fill=%s n=%d" % (fill, n))

    def test_fechar_e_reabrir(self):
        alunos = gerar_alunos(500)
        t = BPlusTree.create("aluno", self.buf, ["aluno_id", "dre", "faixa_cr"], "faixa_cr",
                             unique=False, campo_desempate="aluno_id", campos_unicos=["dre"])
        t.bulk_load(alunos)
        for a in alunos[:100]:
            t.Delete(a[2], a[0])
        esperado = list(t.Scan())
        t.Close()
        self.buf.close()
        self.fm = FileManager(self.dir)
        self.buf = BufferPool(self.fm)
        t2 = BPlusTree.open("aluno", self.buf)
        self.assertEqual(list(t2.Scan()), esperado)
        self.assertEqual((t2.fields, t2.unique, t2.n_records), (["aluno_id", "dre", "faixa_cr"], False, 400))
        self.assertEqual(t2.unique_fields, {1})
        self.assertValida(t2)

    def test_reorganize_compacta(self):
        t = self.arvore_unique()
        for i in range(3968):                         # insercao crescente: ~52% de ocupacao
            t.Insert((i, 0))
        antes = t.stats()["blocos_total"]
        novo = t.Reorganize("reorg")
        self.assertEqual(list(novo.Scan()), [(i, 0) for i in range(3968)])
        self.assertEqual(novo.stats()["blocos_total"], 130)
        self.assertLess(novo.stats()["blocos_total"], antes)
        self.assertValida(novo)


# ======================================================================== SQLite
class TestContraSQLite(BaseBPlus):
    """Mesmos dados no SQLite e na B+; todas as consultas devem coincidir."""

    @classmethod
    def setUpClass(cls):
        cls.alunos = gerar_alunos(3968)
        cls.inscricoes = gerar_inscricoes(6000, cls.alunos)
        cls.db = sqlite3.connect(":memory:")
        cls.db.execute("CREATE TABLE aluno (aluno_id INTEGER PRIMARY KEY, dre INTEGER UNIQUE, faixa_cr INTEGER)")
        cls.db.execute("CREATE TABLE inscricao (inscricao_id INTEGER PRIMARY KEY, aluno_id INTEGER, turma_id INTEGER)")
        cls.db.executemany("INSERT INTO aluno VALUES (?,?,?)", cls.alunos)
        cls.db.executemany("INSERT INTO inscricao VALUES (?,?,?)", cls.inscricoes)
        cls.db.commit()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def sql(self, q, *a):
        return [tuple(r) for r in self.db.execute(q, a)]

    def setUp(self):
        super().setUp()
        campos = ["aluno_id", "dre", "faixa_cr"]
        self.por_id = BPlusTree.create("a_id", self.buf, campos, "aluno_id", True, campos_unicos=["dre"])
        self.por_id.bulk_load(self.alunos)
        self.por_dre = BPlusTree.create("a_dre", self.buf, campos, "dre", True, campos_unicos=["aluno_id"])
        self.por_dre.bulk_load(self.alunos)
        self.por_cr = BPlusTree.create("a_cr", self.buf, campos, "faixa_cr", False, "aluno_id")
        self.por_cr.bulk_load(self.alunos)
        self.insc = BPlusTree.create("insc", self.buf, ["inscricao_id", "aluno_id", "turma_id"],
                                     "aluno_id", False, "inscricao_id")
        self.insc.bulk_load(self.inscricoes)

    def test_leitura_em_ordem(self):
        self.assertEqual(list(self.por_id.Scan()), self.sql("SELECT * FROM aluno ORDER BY aluno_id"))
        self.assertEqual(list(self.por_dre.Scan()), self.sql("SELECT * FROM aluno ORDER BY dre"))
        self.assertEqual(list(self.por_cr.Scan()),
                         self.sql("SELECT * FROM aluno ORDER BY faixa_cr, aluno_id"))
        self.assertEqual(list(self.insc.Scan()),
                         self.sql("SELECT * FROM inscricao ORDER BY aluno_id, inscricao_id"))

    def test_igualdade_dre(self):
        for a in random.Random(3).sample(self.alunos, 50):
            q = self.sql("SELECT * FROM aluno WHERE dre = ?", a[1])
            self.assertEqual(list(self.por_dre.find_equal("dre", a[1], "primary")), q)
            self.assertEqual(list(self.por_id.find_equal("dre", a[1], "scan")), q)
        self.assertEqual(list(self.por_dre.find_equal("dre", 1, "primary")), [])

    def test_igualdade_aluno_id(self):
        for v in [1, 2, 1234, 3967, 3968, 0, 5000]:
            self.assertEqual(list(self.por_id.find_equal("aluno_id", v)),
                             self.sql("SELECT * FROM aluno WHERE aluno_id = ?", v))

    def test_igualdade_not_unique(self):
        for v in [0, 1, 42, 50, 99, 100]:
            self.assertEqual(list(self.por_cr.find_equal("faixa_cr", v)),
                             self.sql("SELECT * FROM aluno WHERE faixa_cr = ? ORDER BY aluno_id", v))
        for v in random.Random(4).sample(range(1, 3969), 50):
            self.assertEqual(list(self.insc.find_equal("aluno_id", v)),
                             self.sql("SELECT * FROM inscricao WHERE aluno_id = ? ORDER BY inscricao_id", v))

    def test_faixas_do_plano(self):
        for lim in (1, 50):
            esperado = self.sql("SELECT * FROM aluno WHERE faixa_cr < ? ORDER BY faixa_cr, aluno_id", lim)
            self.assertEqual(list(self.por_cr.find_range("faixa_cr", lim, "<", "primary")), esperado)
            self.assertEqual(sorted(self.por_id.find_range("faixa_cr", lim, "<", "scan")), sorted(esperado))

    def test_todos_os_operadores(self):
        for op in OPS:
            for v in (-1, 0, 1, 37, 50, 98, 99, 100):
                self.assertEqual(
                    list(self.por_cr.find_range("faixa_cr", v, op)),
                    self.sql("SELECT * FROM aluno WHERE faixa_cr %s ? ORDER BY faixa_cr, aluno_id" % SQL_OPS[op], v),
                    "faixa_cr %s %d" % (op, v))
            for v in (0, 1, 2000, 3968, 4000):
                self.assertEqual(
                    list(self.por_id.find_range("aluno_id", v, op)),
                    self.sql("SELECT * FROM aluno WHERE aluno_id %s ? ORDER BY aluno_id" % SQL_OPS[op], v))

    def test_apos_manutencao(self):
        """Remove e insere nas duas variantes e repete a comparacao."""
        rnd = random.Random(42)
        for a in rnd.sample(self.alunos, 1500):
            self.por_cr.Delete(a[2], a[0])
            self.db.execute("DELETE FROM aluno WHERE aluno_id = ?", (a[0],))
        novos = [(5000 + i, 2000000 + i, rnd.randint(0, 99)) for i in range(800)]
        for r in novos:
            self.por_cr.Insert(r)
        self.db.executemany("INSERT INTO aluno VALUES (?,?,?)", novos)
        try:
            self.assertValida(self.por_cr)
            self.assertEqual(list(self.por_cr.Scan()),
                             self.sql("SELECT * FROM aluno ORDER BY faixa_cr, aluno_id"))
            for op in OPS:
                self.assertEqual(list(self.por_cr.find_range("faixa_cr", 50, op)),
                                 self.sql("SELECT * FROM aluno WHERE faixa_cr %s 50 ORDER BY faixa_cr, aluno_id" % op))
        finally:
            self.db.rollback()          # devolve o SQLite ao estado inicial para os outros testes


# ======================================================================== custos (Fase 0)
class TestCustos(BaseBPlus):
    """Com buffer frio, os acessos medidos devem bater com as formulas da Fase 0."""

    def medir(self, gen):
        self.buf.drop_all()
        self.buf.reset_stats()
        n = sum(1 for _ in gen)
        s = self.buf.stats()
        return n, s["reads_by_kind"].get("data", 0), s["reads_by_kind"].get("index", 0)

    def test_ocupacao_das_tabelas_do_plano(self):
        for n, total in ((248, 10), (3968, 130)):
            for t in (self.arvore_unique(), self.arvore_not_unique()):
                t.bulk_load([(i, i % 100) for i in range(n)])
                self.assertEqual((t.height, t.stats()["blocos_total"]), (2, total))

    def test_custo_igualdade_unique(self):
        t = self.arvore_unique()
        t.bulk_load([(i, 0) for i in range(3968)])
        self.assertEqual(self.medir(t.find_equal("id", 1234)), (1, 1, 1))   # h = 2

    def test_custo_faixa_e_scan(self):
        t = BPlusTree.create("cr", self.buf, ["aluno_id", "dre", "faixa_cr"], "faixa_cr", False, "aluno_id")
        alunos = gerar_alunos(3968)
        t.bulk_load(alunos)
        for lim in (1, 50):
            n, dados, indice = self.medir(t.find_range("faixa_cr", lim, "<"))
            self.assertEqual(indice, 0, "'<' comeca na primeira folha, sem descida")
            self.assertIn(dados, (-(-n // 31), -(-n // 31) + 1), "ceil(s/bfr) (+1 folha de parada)")
        self.assertEqual(self.medir(t.scan_pages()), (128, 128, 0))

    def test_cursor_um_pin_por_folha(self):
        t = self.arvore_unique()
        t.bulk_load([(i, 0) for i in range(3968)])
        self.buf.drop_all()
        self.buf.reset_stats()
        t.Reset()
        while t.Read() is not None:
            pass
        self.assertEqual(self.buf.stats()["requests"], 128)


if __name__ == "__main__":
    unittest.main()
