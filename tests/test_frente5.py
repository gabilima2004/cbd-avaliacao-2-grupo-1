"""Testes da Frente 5: nested-loop em blocos e sort-merge.

Tudo roda com o buffer pool e o heap reais da Frente 1 (main). Só dois casos
usam tabelas simuladas: a tabela já ordenada (a B+ primária da Frente 2 ainda
não existe) e páginas incompletas.

Rodar na raiz:  python -m unittest tests.test_frente5 -v
"""
import os
import random
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from buffer_heap import BufferPool, FileManager, HeapFile, registro  # noqa: E402
from juncoes import MemoriaInsuficiente, NestedLoopBlocos, SortMerge  # noqa: E402

ALGORITMOS = (NestedLoopBlocos, SortMerge)


def sqlite_join(esq, dir_, c_esq, c_dir):
    db = sqlite3.connect(':memory:')
    db.execute('create table e(a, b, c)')
    db.execute('create table d(a, b, c)')
    db.executemany('insert into e values (?,?,?)', esq)
    db.executemany('insert into d values (?,?,?)', dir_)
    cols = 'abc'
    rows = db.execute(f'select e.a, e.b, e.c, d.a, d.b, d.c from e join d '
                      f'on e.{cols[c_esq]} = d.{cols[c_dir]}').fetchall()
    db.close()
    return sorted(rows)


def mestre_detalhe(n_a, n_i, seed=42):
    rnd = random.Random(seed)
    alunos = [(i, 100000 + i, rnd.randrange(100)) for i in range(n_a)]
    insc = [(i, rnd.randrange(n_a), rnd.randrange(1, 65)) for i in range(n_i)]
    return alunos, insc


class TabelaOrdenada:
    """Simula a B+ primária: scan_pages() em ordem do campo `ordem`."""

    def __init__(self, heap, ordem):
        self.heap, self.ordem = heap, ordem
        self.data_blocks = heap.data_blocks

    def scan_pages(self):
        return self.heap.scan_pages()


class TabelaEsparsa:
    def __init__(self, registros):
        self.regs, self.data_blocks = registros, len(registros)

    def scan_pages(self):
        for r in self.regs:
            yield [r]


class Base(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.politica = 'LRU'

    def pool(self, politica='LRU', capacidade=32):
        p = BufferPool(FileManager(self._dir.name), capacidade, politica)
        self.addCleanup(p.close)
        return p

    def heap(self, pool, nome, linhas):
        h = HeapFile(pool, nome)
        for r in linhas:
            h.insert(registro.encode(*r))
        return h

    def frio(self, pool):
        pool.drop_all()
        pool.reset_stats()

    def roda(self, op, esq, dir_, campo):
        return sorted(registro.decode(e) + registro.decode(d)
                      for e, d in op.join(esq, dir_, campo))

    def sem_sobras(self, pool):
        self.assertEqual(pool.pinned_count(), 0)
        self.assertFalse([k for k in pool.frames if k[0].endswith('.run')],
                         'sobraram páginas de corrida no pool')


class TestCorrecao(Base):
    def test_mestre_detalhe_igual_sqlite(self):
        for n_a, n_i in ((248, 248), (248, 3968), (3968, 3968)):
            alunos, insc = mestre_detalhe(n_a, n_i)
            esperado = sqlite_join(alunos, insc, 0, 1)
            for politica in ('LRU', 'FIFO'):
                for alg in ALGORITMOS:
                    with self.subTest(n=(n_a, n_i), politica=politica, alg=alg.nome):
                        d = tempfile.mkdtemp(dir=self._dir.name)
                        p = BufferPool(FileManager(d), 32, politica)
                        try:
                            a = self.heap(p, 'aluno', alunos)
                            i = self.heap(p, 'inscricao', insc)
                            self.frio(p)
                            self.assertEqual(self.roda(alg(p, 16), a, i, (0, 1)), esperado)
                            self.sem_sobras(p)
                        finally:
                            p.close()

    def test_inverter_lados_mantem_ordem_dos_pares(self):
        alunos, insc = mestre_detalhe(248, 3968)
        p = self.pool()
        a, i = self.heap(p, 'aluno', alunos), self.heap(p, 'inscricao', insc)
        esperado = sqlite_join(insc, alunos, 1, 0)
        for alg in ALGORITMOS:
            with self.subTest(alg=alg.nome):
                self.assertEqual(self.roda(alg(p, 16), i, a, (1, 0)), esperado)

    def test_vazias_e_sem_correspondencia(self):
        p = self.pool()
        vazia = self.heap(p, 'vazia', [])
        a = self.heap(p, 'a', [(k, 0, 0) for k in range(100)])
        b = self.heap(p, 'b', [(0, k + 1000, 0) for k in range(100)])
        for alg in ALGORITMOS:
            with self.subTest(alg=alg.nome):
                self.assertEqual(self.roda(alg(p, 16), vazia, a, 0), [])
                self.assertEqual(self.roda(alg(p, 16), a, vazia, 0), [])
                self.assertEqual(self.roda(alg(p, 16), a, b, (0, 1)), [])
                self.sem_sobras(p)

    def test_chaves_repetidas_dos_dois_lados_e_negativas(self):
        rnd = random.Random(7)
        esq = [(rnd.randrange(-20, 20), k, 0) for k in range(600)]
        dir_ = [(k, rnd.randrange(-20, 20), 1) for k in range(700)]
        esperado = sqlite_join(esq, dir_, 0, 1)
        p = self.pool()
        e, d = self.heap(p, 'e', esq), self.heap(p, 'd', dir_)
        for alg in ALGORITMOS:
            for m in (4, 16):
                with self.subTest(alg=alg.nome, M=m):
                    self.assertEqual(self.roda(alg(p, m), e, d, (0, 1)), esperado)
                    self.sem_sobras(p)

    def test_mesmo_campo_inteiro(self):
        rows = [(k % 50, k, 0) for k in range(300)]
        p = self.pool()
        e, d = self.heap(p, 'e', rows), self.heap(p, 'd', rows)
        for alg in ALGORITMOS:
            with self.subTest(alg=alg.nome):
                self.assertEqual(self.roda(alg(p, 16), e, d, 0), sqlite_join(rows, rows, 0, 0))


class TestCusto(Base):
    """Buffer frio, 32 páginas, 16 de trabalho, base do plano (semente 42)."""

    def medir(self, alg, n_a, n_i, politica='LRU', m=16):
        alunos, insc = mestre_detalhe(n_a, n_i)
        # Pasta nova a cada medição: reabrir 'aluno' somaria registros ao heap.
        p = BufferPool(FileManager(tempfile.mkdtemp(dir=self._dir.name)), 32, politica)
        self.addCleanup(p.close)
        a, i = self.heap(p, 'aluno', alunos), self.heap(p, 'inscricao', insc)
        self.frio(p)
        op = alg(p, m)
        n = sum(1 for _ in op.join(a, i, (0, 1)))
        p.flush()
        return op, n, p.stats()

    def test_nested_loop_bate_com_a_formula(self):
        # 8 + 1*128 = 136; 128 + ceil(128/14)*128 = 1408
        for n_a, n_i, teorico in ((248, 3968, 136), (3968, 3968, 1408)):
            for politica in ('LRU', 'FIFO'):
                with self.subTest(n=(n_a, n_i), politica=politica):
                    op, _, s = self.medir(NestedLoopBlocos, n_a, n_i, politica)
                    self.assertEqual(op.stats['custo_teorico'], teorico)
                    self.assertEqual(s['physical_reads'], teorico)
                    self.assertEqual(s['physical_writes'], 0)

    def test_nested_loop_externa_e_a_menor(self):
        op, _, _ = self.medir(NestedLoopBlocos, 3968, 248)
        self.assertEqual(op.stats['externa'], 'direita')
        self.assertEqual(op.stats['varreduras_internas'], 1)

    def test_sort_merge_grande_grande(self):
        # Livro: 128*(2*1+1) por lado = 768. Medido: 8+8 corridas + 1 saída = 17 > 16
        # páginas, então junta 2 corridas de 16 páginas (+64) => 832.
        op, n, s = self.medir(SortMerge, 3968, 3968)
        self.assertEqual(n, 3968)
        self.assertEqual(op.stats['custo_teorico'], 768)
        self.assertEqual(op.stats['corridas_iniciais'], {'esquerda': 8, 'direita': 8})
        self.assertEqual(op.stats['merges_parciais'], 1)
        self.assertEqual((s['physical_reads'], s['physical_writes']), (544, 288))
        self.assertLessEqual(op.stats['max_paginas_memoria'], 16)

    def test_sort_merge_pequena_pequena_fica_no_pool(self):
        # Um lado fica em memória; a corrida de 8 páginas do outro nunca sai do
        # pool de 32 páginas e é descartada sem gravar: medido = livro = 16.
        op, _, s = self.medir(SortMerge, 248, 248)
        self.assertEqual(op.stats['lado_em_memoria'], 'direita')
        self.assertEqual(s['physical_reads'] + s['physical_writes'], 16)
        self.assertEqual(op.stats['custo_teorico'], 16)

    def test_caminho_ordenado_pula_a_ordenacao(self):
        alunos, insc = mestre_detalhe(3968, 3968)
        p = self.pool()
        a = TabelaOrdenada(self.heap(p, 'aluno', alunos), ordem=0)  # aluno_id em ordem
        i = self.heap(p, 'inscricao', insc)
        self.frio(p)
        op = SortMerge(p, 16)
        obtido = self.roda(op, a, i, (0, 1))
        self.assertEqual(obtido, sqlite_join(alunos, insc, 0, 1))
        self.assertEqual(op.last_access, {'esquerda': 'ordered', 'direita': 'scan'})
        self.assertEqual(op.stats['corridas_iniciais']['esquerda'], 0)
        self.assertEqual(op.stats['custo_teorico'], 128 + 384)
        bnl = NestedLoopBlocos(p, 16)
        list(bnl.join(a, i, (0, 1)))
        self.assertEqual(bnl.last_access, {'esquerda': 'scan', 'direita': 'scan'})


class TestRobustez(Base):
    def test_parar_no_meio_libera_tudo(self):
        alunos, insc = mestre_detalhe(3968, 3968)
        p = self.pool()
        a, i = self.heap(p, 'aluno', alunos), self.heap(p, 'inscricao', insc)
        for alg in ALGORITMOS:
            with self.subTest(alg=alg.nome):
                it = alg(p, 16).join(a, i, (0, 1))
                for _ in range(10):
                    next(it)
                it.close()
                self.sem_sobras(p)

    def test_lote_por_paginas_com_paginas_incompletas(self):
        ext = TabelaEsparsa([registro.encode(k, 0, 0) for k in range(40)])
        inn = TabelaEsparsa([registro.encode(0, k, 0) for k in range(60)])
        op = NestedLoopBlocos(None, 4)
        self.assertEqual(sum(1 for _ in op.join(ext, inn, (0, 1))), 40)
        self.assertEqual(op.stats['varreduras_internas'], 20)
        self.assertLessEqual(op.stats['max_paginas_lote'], 2)

    def test_grupo_grande_dos_dois_lados_falha_explicitamente(self):
        p = self.pool()
        e = self.heap(p, 'e', [(1, k, 0) for k in range(400)])   # 13 páginas, mesma chave
        d = self.heap(p, 'd', [(k, 1, 0) for k in range(400)])
        with self.assertRaises(MemoriaInsuficiente):
            list(SortMerge(p, 3).join(e, d, (0, 1)))
        self.sem_sobras(p)

    def test_argumentos_invalidos(self):
        for alg in ALGORITMOS:
            with self.assertRaises(ValueError):
                alg(None, 2)


class TestEstresse(Base):
    def test_memoria_minima_e_fifo(self):
        """3.968 x 3.968 com 3, 4 e 5 páginas de trabalho e FIFO: muitos lotes,
        muitas corridas e vários merges parciais."""
        alunos, insc = mestre_detalhe(3968, 3968, seed=99)
        esperado = sqlite_join(alunos, insc, 0, 1)
        for m in (3, 4, 5):
            for alg in ALGORITMOS:
                with self.subTest(M=m, alg=alg.nome):
                    d = tempfile.mkdtemp(dir=self._dir.name)
                    p = BufferPool(FileManager(d), 32, 'FIFO')
                    try:
                        a = self.heap(p, 'aluno', alunos)
                        i = self.heap(p, 'inscricao', insc)
                        self.frio(p)
                        op = alg(p, m)
                        self.assertEqual(self.roda(op, a, i, (0, 1)), esperado)
                        self.sem_sobras(p)
                        if alg is SortMerge:
                            self.assertLessEqual(op.stats['max_paginas_memoria'], m)
                            self.assertGreater(op.stats['merges_parciais'], 0)
                        else:
                            self.assertLessEqual(op.stats['max_paginas_lote'], m - 2)
                    finally:
                        p.close()

    def test_pool_pequeno(self):
        """Pool de 6 páginas com 4 de trabalho: corridas expulsas e relidas."""
        rnd = random.Random(3)
        esq = [(rnd.randrange(300), k, 0) for k in range(1500)]
        dir_ = [(k, rnd.randrange(300), 0) for k in range(1500)]
        p = self.pool('LRU', 6)
        e, d = self.heap(p, 'e', esq), self.heap(p, 'd', dir_)
        self.frio(p)
        for alg in ALGORITMOS:
            with self.subTest(alg=alg.nome):
                self.assertEqual(self.roda(alg(p, 4), e, d, (0, 1)),
                                 sqlite_join(esq, dir_, 0, 1))
                self.sem_sobras(p)


if __name__ == '__main__':
    unittest.main()
