"""Integração da frente 4 com a B+ primária e com a bancada reais."""
from pathlib import Path
from collections import Counter
import random
import sqlite3
import tempfile
import unittest

from arvore_b.bplustree import BPlusTree
from buffer_heap import BufferPool, FileManager, RID, registro
from indice_bmais import BMaisSecundario, StaleIndexError
from selecoes import TabelaSelecao
from selecoes import BMaisComRID, construir_indice_bmais, HashComRID
from bancada.phj import load_relation, generate_master_detail, ExperimentConfig, run_configurations
from bancada.core import JoinRequest
from bancada.phj import ADAPTERS
from buffer_heap import HeapFile
from hash_externo import HashPrimario


FIELDS = ('aluno_id', 'dre', 'faixa_cr')


class TestRegressoesBMaisReal(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.pool = BufferPool(FileManager(self.temp.name), 4, 'LRU')
        self.addCleanup(self.pool.close)

    def test_codec_e_campos_da_bplus_real(self):
        tree = BPlusTree.create('alunos', self.pool, FIELDS, 'dre')
        tree.bulk_load([(1, 100001, 9), (2, 100002, 0)])
        source = TabelaSelecao(tree)
        self.assertEqual(list(source.find_equal(1, 100001, 'primary')),
                         [registro.encode(1, 100001, 9)])
        self.assertEqual(self.pool.pinned_count(), 0)

    def test_indice_recusa_rids_movidos_antes_do_primeiro_resultado(self):
        tree = BPlusTree.create('alunos', self.pool, FIELDS, 'aluno_id',
                                leaf_capacity=4, fanout=4)
        tree.bulk_load([(i, 100000 + i, 9) for i in (0, 2, 4, 6)])

        class PhysicalSource:
            arquivo = tree.dat
            @property
            def rid_generation(self):
                return tree._version
            def get(self, rid):
                row = tree.get_by_rid(rid.bloco, rid.slot)
                return registro.encode(*row) if row is not None else None

        index = BMaisSecundario(self.pool, 'secundario', PhysicalSource(), campo=2)
        for block, rows in tree._leaf_chain(tree.first_leaf):
            for slot, _ in enumerate(rows):
                index.insert(9, RID(block, slot))
        tree.Insert((-1, 99999, 9))  # desloca slots e divide a folha
        with self.assertRaises(StaleIndexError):
            next(index.find(9))
        self.assertEqual(self.pool.pinned_count(), 0)

    def test_reorganize_nao_permite_reabrir_indice_da_outra_origem(self):
        tree = BPlusTree.create('alunos', self.pool, FIELDS, 'aluno_id',
                                leaf_capacity=4, fanout=4)
        tree.bulk_load([(i, i, 9) for i in range(24)])
        index = construir_indice_bmais(BMaisComRID(tree), 'secundario', 2)
        compacted = tree.Reorganize('compactado', fill=0.7)
        self.assertEqual(compacted.rid_generation, index.rid_generation)
        with self.assertRaises(StaleIndexError):
            BMaisSecundario(self.pool, 'secundario', BMaisComRID(compacted))
        self.assertEqual(self.pool.pinned_count(), 0)


class TestIntegracaoBMaisReal(unittest.TestCase):
    def make_tree(self, pool, name, rows, campo=0, reduzida=False):
        tree = BPlusTree.create(name, pool, FIELDS, FIELDS[campo], unique=campo != 2,
                                campo_desempate=FIELDS[0] if campo == 2 else None,
                                campos_unicos=FIELDS[:2],
                                leaf_capacity=4 if reduzida else None,
                                fanout=4 if reduzida else None)
        tree.bulk_load(rows)
        return tree

    def assert_query(self, table, db, limit, op, access):
        expected = sorted(db.execute(f'select * from aluno where faixa_cr {op} ?', (limit,)))
        actual = sorted(registro.decode(r) for r in table.find_range(2, limit, op, access))
        self.assertEqual(actual, expected)

    def database(self, rows):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table aluno(aluno_id integer, dre integer, faixa_cr integer)')
        db.executemany('insert into aluno values(?,?,?)', rows)
        return db

    def test_01_matriz_sqlite_unique_notunique_tamanhos_e_politicas(self):
        for n in (248, 3968):
            for policy in ('LRU', 'FIFO'):
                for campo in (0, 1, 2):
                    with self.subTest(n=n, policy=policy, campo=campo):
                        rng = random.Random(42)
                        rows = [(i, 100000 + i, rng.randrange(100)) for i in range(n)]
                        rng.shuffle(rows)
                        db = self.database(rows)
                        with tempfile.TemporaryDirectory() as directory:
                            with BufferPool(FileManager(directory), 32, policy) as pool:
                                tree = self.make_tree(pool, 'alunos', rows, campo)
                                base = BMaisComRID(tree)
                                index = construir_indice_bmais(base, 'secundario', 2)
                                table = TabelaSelecao(tree, {2: index})
                                for op in ('<', '<=', '>', '>='):
                                    for limit in (-(1 << 63), -1, 0, 1, 31, 50, 99, 100, (1 << 63)-1):
                                        for access in ('scan', 'primary', 'secondary'):
                                            self.assert_query(table, db, limit, op, access)
                                            self.assertEqual(table.last_access,
                                                             'secondary' if access == 'secondary' else
                                                             'primary' if access == 'primary' and campo == 2 else 'scan')
                                for field in (0, 1):
                                    for value in (-1, 0, n // 2, n - 1):
                                        key = value if field == 0 else 100000 + value
                                        column = FIELDS[field]
                                        expected = sorted(db.execute(f'select * from aluno where {column}=?', (key,)))
                                        for access in ('scan', 'primary'):
                                            self.assertEqual(sorted(registro.decode(r) for r in
                                                                    table.find_equal(field, key, access)), expected)
                                self.assertEqual(tree.verificar_invariantes(), [])
                                self.assertEqual(index.validate(check_records=True)['records'], n)
                                self.assertEqual(pool.pinned_count(), 0)
        print('MATRIZ B+ REAL: 248/3968, LRU/FIFO, 3 ordenacoes, 4 operadores e extremos int64; SQLite OK')

    def test_02_vazias_negativos_e_limites_do_codec(self):
        for rows in ([], [(-(1 << 31), -(1 << 31), -(1 << 31)),
                          (0, -1, 0), ((1 << 31)-1, (1 << 31)-1, (1 << 31)-1)]):
            for campo in (0, 2):
                with tempfile.TemporaryDirectory() as directory:
                    with BufferPool(FileManager(directory), 4, 'FIFO') as pool:
                        tree = self.make_tree(pool, 'alunos', rows, campo)
                        index = construir_indice_bmais(BMaisComRID(tree), 'secundario', 2)
                        table = TabelaSelecao(tree, {2: index})
                        db = self.database(rows)
                        for op in ('<', '<=', '>', '>='):
                            for limit in (-(1 << 63), -(1 << 31), 0, (1 << 31)-1, (1 << 63)-1):
                                for access in ('scan', 'primary', 'secondary'):
                                    self.assert_query(table, db, limit, op, access)
                        self.assertEqual(tree.verificar_invariantes(), [])
                        self.assertEqual(index.validate(check_records=True)['records'], len(rows))
                        self.assertEqual(pool.pinned_count(), 0)

    def test_03_manutencao_invalida_todas_apis_e_reconstrucao(self):
        with tempfile.TemporaryDirectory() as directory:
            with BufferPool(FileManager(directory), 4, 'LRU') as pool:
                rows = [(i, 100000 + i, 9) for i in range(24)]
                tree = self.make_tree(pool, 'alunos', rows, reduzida=True)
                base = BMaisComRID(tree)
                index = construir_indice_bmais(base, 'secundario', 2)
                iterator = index.find(9)
                next(iterator)
                tree.Insert((-1, 99999, 9))
                with self.assertRaises(StaleIndexError):
                    next(iterator)
                for operation in (lambda: list(index.find(9)), lambda: list(index.find_rid(9)),
                                  lambda: list(index.find_range(10, '<')),
                                  lambda: list(index.find_range_rid(10, '<')),
                                  lambda: index.insert(9, RID(1, 0)),
                                  lambda: index.delete(9), lambda: index.validate()):
                    with self.assertRaises(StaleIndexError):
                        operation()
                rebuilt = construir_indice_bmais(base, 'reconstruido', 2)
                self.assertEqual(len(list(rebuilt.find(9))), 25)
                self.assertTrue(tree.Delete(0))
                with self.assertRaises(StaleIndexError):
                    list(rebuilt.find(9))
                rebuilt2 = construir_indice_bmais(base, 'reconstruido2', 2)
                self.assertEqual(rebuilt2.validate(check_records=True)['records'], 24)
                compact = tree.Reorganize('compacto')
                new_index = construir_indice_bmais(BMaisComRID(compact), 'apos_reorganize', 2)
                self.assertEqual(new_index.validate(check_records=True)['records'], 24)
                self.assertEqual(compact.verificar_invariantes(), [])
                self.assertEqual(pool.pinned_count(), 0)

    def test_04_geracao_persiste_e_indice_obsoleto_falha_na_reabertura(self):
        for policy in ('LRU', 'FIFO'):
            with tempfile.TemporaryDirectory() as directory:
                with BufferPool(FileManager(directory), 4, policy) as pool:
                    tree = self.make_tree(pool, 'alunos', [(i, i, i % 3) for i in range(64)], reduzida=True)
                    base = BMaisComRID(tree)
                    index = construir_indice_bmais(base, 'secundario', 2)
                    generation = tree.rid_generation
                    tree.flush()
                with BufferPool(FileManager(directory), 4, policy) as pool:
                    reopened = BPlusTree.open('alunos', pool)
                    self.assertEqual(reopened.rid_generation, generation)
                    source = BMaisComRID(reopened)
                    index = BMaisSecundario(pool, 'secundario', source)
                    self.assertEqual(index.validate(check_records=True)['records'], 64)
                    reopened.Delete(0)
                    reopened.Insert((100, 100, 0))
                    reopened.flush()  # mesma contagem de registros, geração diferente
                with BufferPool(FileManager(directory), 4, policy) as pool:
                    reopened = BPlusTree.open('alunos', pool)
                    self.assertEqual(reopened.n_records, 64)
                    with self.assertRaises(StaleIndexError):
                        BMaisSecundario(pool, 'secundario', BMaisComRID(reopened))
                    fresh = construir_indice_bmais(BMaisComRID(reopened), 'indice_novo', 2)
                    self.assertEqual(fresh.validate(check_records=True)['records'], 64)
                    self.assertEqual(pool.pinned_count(), 0)

    def test_05_scans_de_rids_pins_codec_e_colisao_de_arquivos(self):
        with tempfile.TemporaryDirectory() as directory:
            with BufferPool(FileManager(directory), 4, 'FIFO') as pool:
                rows = [(i, 100000+i, i % 7) for i in range(248)]
                tree = self.make_tree(pool, 'alunos', rows)
                source = BMaisComRID(tree)
                with self.assertRaises(ValueError):
                    BMaisSecundario(pool, tree.idx, source, campo=2)
                for invalid in (RID(0, 0), RID(1, 31)):
                    with self.assertRaises(ValueError):
                        source.get(invalid)
                heap = HeapFile(pool, 'heap')
                pool.fm.open('hash', 'data')
                hashed = HashPrimario(pool, 'hash', pool.allocate, buckets=4, campo=0)
                for row in rows:
                    heap.insert(registro.encode(*row))
                    hashed.insert(registro.encode(*row))
                for physical in (source, heap, HashComRID(hashed)):
                    actual = []
                    for rid, raw in physical.scan_rids():
                        self.assertEqual(pool.pinned_count(), 0)
                        self.assertEqual(physical.get(rid), raw)
                        actual.append(registro.decode(raw))
                    self.assertEqual(sorted(actual), rows)
                    iterator = physical.scan_rids()
                    next(iterator)
                    self.assertEqual(pool.pinned_count(), 0)
                    iterator.close()
                index = construir_indice_bmais(source, 'secundario', 2)
                pool.drop_all()
                pool.reset_stats()
                iterator = index.find_range(2, '<')
                next(iterator)
                self.assertEqual(pool.pinned_count(), 0)
                iterator.close()
                self.assertEqual(pool.stats()['physical_writes'], 0)
                self.assertGreater(pool.stats()['reads_by_kind']['data'], 0)
                self.assertGreater(pool.stats()['reads_by_kind']['index'], 0)

    def test_06_fuzz_deterministico_com_reconstrucao_apos_manutencao(self):
        operations = 0
        for seed in range(8):
            for policy in ('LRU', 'FIFO'):
                for campo in (0, 2):
                    with self.subTest(seed=seed, policy=policy, campo=campo):
                        rng = random.Random(seed)
                        model = {i: (i, 100000+i, rng.randrange(8)) for i in range(64)}
                        with tempfile.TemporaryDirectory() as directory:
                            with BufferPool(FileManager(directory), 4, policy) as pool:
                                tree = self.make_tree(pool, 'alunos', list(model.values()), campo, True)
                                base, next_id = BMaisComRID(tree), 64
                                for step in range(80):
                                    if not model or rng.random() < 0.55:
                                        row = (next_id, 100000+next_id, rng.randrange(8))
                                        tree.Insert(row)
                                        model[next_id] = row
                                        next_id += 1
                                    else:
                                        row = model.pop(rng.choice(list(model)))
                                        self.assertTrue(tree.Delete(row[campo], row[0] if campo == 2 else None))
                                    operations += 1
                                    if step % 20 == 19:
                                        index = construir_indice_bmais(base, f'indice_{step}', 2)
                                        self.assertEqual(tree.verificar_invariantes(), [])
                                        self.assertEqual(index.validate(check_records=True)['records'], len(model))
                                        for op, predicate in (('<', lambda x: x < 3), ('<=', lambda x: x <= 3),
                                                               ('>', lambda x: x > 3), ('>=', lambda x: x >= 3)):
                                            self.assertEqual(sorted(registro.decode(r) for r in index.find_range(3, op)),
                                                             sorted(row for row in model.values() if predicate(row[2])))
                                        self.assertEqual(pool.pinned_count(), 0)
        print(f'FUZZ INTEGRADO: 8 sementes, LRU/FIFO, UNIQUE/NOT UNIQUE; {operations} manutencoes; invariantes e resultados OK')

    def test_07_tres_joins_com_bplus_secundaria_e_sqlite(self):
        from tests.test_phj_primary_integration import sqlite_pairs
        data = generate_master_detail(35, 100, 42)
        expected = sqlite_pairs(data)
        configs = []
        for policy in ('LRU', 'FIFO'):
            for org_r, org_s, left_index, right_index, scenario in (
                    ('bplus', 'heap', 'none', 'bplus_nonunique', 'primary_secondary'),
                    ('bplus', 'hash', 'none', 'bplus_nonunique', 'primary_secondary'),
                    ('heap', 'heap', 'hash_unique', 'bplus_nonunique', 'secondary_secondary'),
                    ('heap', 'bplus', 'hash_unique', 'bplus_clustering', 'secondary_secondary')):
                for name, factory in ADAPTERS.items():
                    with tempfile.TemporaryDirectory() as directory:
                        with BufferPool(FileManager(directory), 8, policy) as pool:
                            left = load_relation(pool, 'aluno', data.master_rows, org_r,
                                                 key=0, secondary=left_index)
                            right = load_relation(pool, 'inscricao', data.detail_rows, org_s,
                                                  key=1, secondary=right_index)
                            for key in (-1, 0, 17, 34, 999):
                                self.assertEqual(sorted(registro.decode(r) for r in right.find(key)),
                                                 sorted(row for row in data.detail_rows if row[1] == key))
                            pool.drop_all()
                            pool.reset_stats()
                            request = JoinRequest(left, right, 0, 1, pool, 3)
                            execution = factory().execute(request)
                            actual = Counter((*registro.decode(l), *registro.decode(r))
                                             for l, r in execution.pairs)
                            self.assertEqual(actual, expected)
                            self.assertEqual(pool.pinned_count(), 0)
                            self.assertFalse(any(kind == 'temp' for kind in pool.fm.kind.values()))
                            self.assertEqual(pool.fm.reads['inscricao.secondary.bplus'], 0)
                    configs.append(ExperimentConfig(
                        algorithm=name, organization=f'{org_r}-{org_s}',
                        access_scenario=scenario, secondary_r=left_index, secondary_s=right_index,
                        small_size=35, large_size=100, scenario='small-large',
                        buffer_pages=8, memory_pages=3, policy=policy))
        with tempfile.TemporaryDirectory() as directory:
            results = run_configurations(Path(directory) / 'integracao.csv', configs, verbose=False)
            self.assertEqual(len(results), 24)
            self.assertTrue(all(r.validation_status == 'ok' and r.result_count == 100 for r in results))
            self.assertTrue(all('bplus_secondary' in r.available_access_s for r in results))
        print('TRES JOINS: 24 configuracoes com B+ secundaria real, multiconjuntos iguais ao SQLite e temporarios limpos')


if __name__ == '__main__':
    unittest.main(verbosity=2)
