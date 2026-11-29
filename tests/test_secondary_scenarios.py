"""Hash secundário UNIQUE de Aluno e limites dos índices ainda ausentes."""

from collections import Counter
from pathlib import Path
import tempfile
import unittest

from bancada import JoinRequest, PartitionHashJoinAdapter, measure_join
from bancada.phj import (ExperimentConfig, generate_master_detail,
                         load_relation, run_configurations)
from buffer_heap import BufferPool, FileManager, registro
from tests.test_phj_primary_integration import sqlite_pairs


class SecondaryScenarioTests(unittest.TestCase):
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

    def test_nonunique_secondary_is_integrated_and_clustering_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'pending.csv'
            result, = run_configurations(output, [ExperimentConfig(
                    organization='bplus-heap',
                    access_scenario='primary_secondary',
                    secondary_s='bplus_nonunique', small_size=8)],
                    verbose=False)
            self.assertEqual(result.validation_status, 'ok')
            self.assertIn('bplus_secondary_nonunique', result.available_access_s)
            result, = run_configurations(output, [ExperimentConfig(
                    organization='heap-heap',
                    access_scenario='secondary_secondary',
                    secondary_r='hash_unique', secondary_s='bplus_nonunique',
                    small_size=8)], verbose=False)
            self.assertEqual(result.validation_status, 'ok')
            with self.assertRaisesRegex(NotImplementedError, 'frente 3'):
                run_configurations(output, [ExperimentConfig(
                    organization='bplus-hash',
                    access_scenario='primary_secondary',
                    secondary_s='bplus_clustering', small_size=8)],
                    verbose=False)
            with self.assertRaisesRegex(NotImplementedError, 'clustering'):
                run_configurations(output, [ExperimentConfig(
                    organization='hash-heap',
                    access_scenario='primary_secondary',
                    secondary_s='bplus_clustering', small_size=8)],
                    verbose=False)


if __name__ == '__main__':
    unittest.main()
