"""Índices secundários reais e caminhos efetivos das junções."""

from collections import Counter
from pathlib import Path
import tempfile
import unittest

from bancada import JoinRequest, PartitionHashJoinAdapter
from bancada.phj import (ADAPTERS, ExperimentConfig, generate_master_detail,
                         load_relation, run_configurations)
from bancada.campaign import sqlite_multiset, summary_of_pairs
from buffer_heap import BufferPool, FileManager, HeapFile, registro
from hash_externo.core import HashPrimario, HashSecundario
from indice_bmais.core import BMaisSecundario
from indice_bmais.clustered import ClusteredSecondary
from tests.test_phj_primary_integration import sqlite_pairs


class SecondaryScenarioTests(unittest.TestCase):
    def test_bplus_secondary_rejects_distinct_pool(self):
        with tempfile.TemporaryDirectory() as directory:
            with (BufferPool(FileManager(Path(directory) / 'a')) as index_pool,
                  BufferPool(FileManager(Path(directory) / 'b')) as data_pool):
                heap = HeapFile(data_pool, 'heap')
                with self.assertRaisesRegex(ValueError, 'mesmo buffer'):
                    BMaisSecundario(index_pool, 'idx', heap, campo=2)
                self.assertNotIn('idx', index_pool.fm.kind)

    def test_hash_secondary_rejects_distinct_pool(self):
        with tempfile.TemporaryDirectory() as directory:
            with (BufferPool(FileManager(Path(directory) / 'a')) as index_pool,
                  BufferPool(FileManager(Path(directory) / 'b')) as data_pool):
                index_pool.fm.open('idx', 'index')
                index = HashPrimario(index_pool, 'idx', index_pool.allocate,
                                     buckets=3, unique=True)
                heap = HeapFile(data_pool, 'heap')
                with self.assertRaisesRegex(ValueError, 'mesmo buffer'):
                    HashSecundario(index, heap, campo=2)

    def test_unique_secondary_rid_and_primary_secondary_phj(self):
        data = generate_master_detail(35, 100, 42)
        expected = sqlite_pairs(data)
        with tempfile.TemporaryDirectory() as directory:
            pool = BufferPool(FileManager(directory), 5, 'FIFO')
            aluno = load_relation(pool, 'aluno', data.master_rows, 'heap',
                                  key=0, secondary='hash_unique')
            inscricao = load_relation(pool, 'inscricao', data.detail_rows,
                                      'bplus', key=1)
            pool.drop_all()
            pool.reset_stats()
            for key in (0, 17, 34):
                rid, = aluno.find_rid(key)
                self.assertEqual(registro.decode(aluno.heap.get(rid)),
                                 data.master_rows[key])
                self.assertEqual([registro.decode(raw) for raw in aluno.find(key)],
                                 [data.master_rows[key]])
            self.assertEqual(list(aluno.find(999)), [])
            lookup_stats = pool.stats()
            self.assertGreater(lookup_stats['reads_by_kind'].get('index', 0), 0)
            self.assertGreater(lookup_stats['reads_by_kind'].get('data', 0), 0)
            pool.drop_all()
            pool.reset_stats()
            request = JoinRequest(aluno, inscricao, 0, 1, pool, 3)
            execution = PartitionHashJoinAdapter().execute(request)
            actual = Counter((*registro.decode(left), *registro.decode(right))
                             for left, right in execution.pairs)
            self.assertEqual(actual, expected)
            self.assertEqual(sum(actual.values()), 100)
            self.assertGreater(sum(count > 1 for count in
                                   Counter(row[1] for row in data.detail_rows).values()), 0)
            # O PHJ varre o heap; o índice disponível não entra na E/S do join.
            self.assertEqual(pool.stats()['reads_by_kind'].get('index', 0), 0)
            self.assertGreater(pool.stats()['reads_by_kind'].get('data', 0), 0)
            self.assertEqual(pool.pinned_count(), 0)
            self.assertFalse(any(kind == 'temp' for kind in pool.fm.kind.values()))
            pool.close()

    def test_configuration_records_available_and_effective_access(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'secondary.csv'
            config = ExperimentConfig(organization='heap-bplus',
                                      access_scenario='primary_secondary',
                                      secondary_r='hash_unique',
                                      small_size=35, large_size=100,
                                      scenario='small-large', buffer_pages=5,
                                      memory_pages=3)
            result, = run_configurations(output, [config], verbose=False)
            self.assertEqual(result.validation_status, 'ok')
            self.assertEqual(result.physical_organization_r, 'heap')
            self.assertEqual(result.physical_organization_s, 'bplus')
            self.assertEqual(result.available_access_r,
                             'heap_scan+hash_secondary_unique')
            self.assertEqual(result.effective_access_r, 'scan')
            self.assertEqual(result.effective_access_s, 'bplus_leaf_scan')
            self.assertEqual(result.result_count, 100)
            self.assertEqual(result.pinned_pages_after, 0)
            self.assertTrue(result.temporary_files_cleaned)

    def test_real_nonunique_and_two_secondary_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            data = generate_master_detail(8, 35, 42)
            with BufferPool(FileManager(directory), 5, 'FIFO') as pool:
                detail = load_relation(pool, 'inscricao', data.detail_rows, 'heap',
                                       key=1, secondary='bplus_nonunique')
                for key in (0, 4, 7):
                    rows = [registro.decode(raw) for raw in detail.find(key)]
                    self.assertCountEqual(rows, [row for row in data.detail_rows if row[1] == key])
                self.assertEqual(pool.pinned_count(), 0)

            configs = [ExperimentConfig(organization=organization, access_scenario=scenario,
                                        algorithm=algorithm, secondary_r=secondary_r,
                                        secondary_s='bplus_nonunique',
                                        small_size=8, buffer_pages=5, memory_pages=3)
                       for organization, scenario, secondary_r in (
                           ('bplus-heap', 'primary_secondary', 'none'),
                           ('hash-heap', 'primary_secondary', 'none'),
                           ('heap-heap', 'secondary_secondary', 'hash_unique'))
                       for algorithm in ADAPTERS]
            results = run_configurations(Path(directory) / 'secondary.csv', configs,
                                         verbose=False,
                                         oracle=lambda _, data: summary_of_pairs(sqlite_multiset(data)))
            for result in results:
                self.assertEqual(result.validation_status, 'ok')
                self.assertEqual(result.available_access_s, 'heap_scan+bplus_secondary_nonunique')
                expected_access = 'scan+sort' if result.algorithm == 'sort_merge_join' else 'scan'
                self.assertEqual(result.effective_access_s, expected_access)
                self.assertEqual(result.pinned_pages_after, 0)

    def test_clustered_rows_are_physically_grouped_and_persist(self):
        rows = [(i, i % 3, 64 - i % 64) for i in range(150)]
        for organization in ('bplus', 'hash'):
            for policy in ('LRU', 'FIFO'):
                with self.subTest(organization=organization, policy=policy), tempfile.TemporaryDirectory() as directory:
                    with BufferPool(FileManager(directory), 3, policy) as pool:
                        source = load_relation(pool, 'inscricao', rows, organization,
                                               key=1, secondary='bplus_clustering')
                        original = [registro.decode(raw) for page in source.primary.scan_pages()
                                    for raw in page]
                        self.assertCountEqual(original, rows)
                    with BufferPool(FileManager(directory), 3, policy) as pool:
                        index = ClusteredSecondary(pool, 'inscricao.secondary')
                        ordered = [registro.decode(raw) for page in index.scan_pages() for raw in page]
                        self.assertEqual(ordered, sorted(rows, key=lambda row: row[1]))
                        rids = list(index.find_rid(1))
                        self.assertEqual(len(rids), 50)
                        self.assertEqual(len({rid.bloco for rid in rids}), 3)
                        self.assertEqual(index.validate(check_records=True)['distinct_keys'], 3)
                        pool.drop_all()
                        pool.reset_stats()
                        self.assertCountEqual([registro.decode(raw) for raw in index.find(1)],
                                              [row for row in rows if row[1] == 1])
                        self.assertEqual(pool.stats()['reads_by_kind']['data'], 3)
                        self.assertEqual(pool.pinned_count(), 0)

    def test_clustering_option_is_for_primary_bplus_or_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'pending.csv'
            with self.assertRaisesRegex(NotImplementedError, 'clustering'):
                run_configurations(output, [ExperimentConfig(
                    organization='hash-heap',
                    access_scenario='primary_secondary',
                    secondary_s='bplus_clustering', small_size=8)],
                    verbose=False)


if __name__ == '__main__':
    unittest.main()
