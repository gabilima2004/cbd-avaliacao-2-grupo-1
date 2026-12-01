import csv
import json
import tempfile
import unittest
from pathlib import Path

from buffer_heap import BufferPool, FileManager, HeapFile, registro
from bancada import (ExperimentSpec, JoinExecution, JoinRequest, PartitionHashJoinAdapter,
                     measure_join)
from bancada.phj import (ExperimentConfig, generate_master_detail, load_relation,
                         main, run_configurations, run_initial_experiments)
from partition_hash_join import RelationInput
from bancada.analysis import (analyze_results, read_results, write_charts,
                              write_markdown_report, write_summary_csv)


class PartitionHashJoinBenchTests(unittest.TestCase):
    def test_json_configuration_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'configs.json'
            output = Path(directory) / 'result.csv'
            path.write_text(json.dumps([{'organization': 'bplus-hash',
                                         'scenario': 'small-small',
                                         'small_size': 12, 'seed': 17,
                                         'policy': 'FIFO', 'buffer_pages': 5,
                                         'memory_pages': 3}]), encoding='utf-8')
            self.assertEqual(main(['--configurations', str(path),
                                   '--output', str(output)]), 0)
            row, = read_results(output)
            self.assertEqual(row['physical_organization_s'], 'hash')
            self.assertEqual(row['effective_access_s'], 'hash_full_scan')

    def test_configured_adapter_and_unavailable_estimate_and_old_csv(self):
        class SimpleAdapter:
            name = 'simple_join'

            def access_paths(self, request, scenario):
                if scenario != 'full_scan':
                    raise ValueError(scenario)
                return 'heap_scan', 'bplus_leaf_scan'

            def execute(self, request):
                def pairs():
                    for left_page in request.relation_r.scan_pages():
                        for left in left_page:
                            for right_page in request.relation_s.scan_pages():
                                for right in right_page:
                                    if registro.field(left, 0) == registro.field(right, 1):
                                        yield left, right
                return JoinExecution(pairs(), lambda: {})

        class EstimatedAdapter(SimpleAdapter):
            name = 'estimated_join'

            def estimate_io(self, request, spec):
                return spec.r_data_pages + 2 * spec.s_data_pages

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'configured.csv'
            configs = [ExperimentConfig(algorithm='simple_join',
                                        organization='heap-bplus',
                                        scenario='small-small', seed=7,
                                        policy='FIFO', buffer_pages=5,
                                        memory_pages=3, small_size=8),
                       ExperimentConfig(algorithm='estimated_join',
                                        organization='heap-bplus',
                                        scenario='small-small', seed=8,
                                        policy='LRU', buffer_pages=5,
                                        memory_pages=4, small_size=9)]
            results = run_configurations(
                output, configs, adapters={'simple_join': SimpleAdapter,
                                           'estimated_join': EstimatedAdapter},
                verbose=False)
            self.assertEqual([r.validation_status for r in results], ['ok', 'ok'])
            self.assertIsNone(results[0].theoretical_base_io)
            self.assertIsNone(results[0].io_difference)
            self.assertEqual(results[0].physical_organization_s, 'bplus')
            self.assertEqual(results[0].effective_access_s, 'bplus_leaf_scan')
            self.assertEqual(results[1].theoretical_base_io,
                             results[1].r_data_pages + 2 * results[1].s_data_pages)
            rows = read_results(output)
            self.assertEqual(rows[0]['theoretical_base_io'], '')
            summaries = analyze_results(rows)
            self.assertEqual(len(summaries), 2)
            report = Path(directory) / 'report.md'
            write_markdown_report(report, summaries, output, 5.0)
            write_charts(Path(directory) / 'charts', summaries)
            self.assertIn('indisponível', report.read_text(encoding='utf-8'))
            legacy = read_results(Path('results/partition_hash_join_initial.csv'))
            self.assertEqual(legacy[0]['physical_organization_r'], 'heap')
            self.assertEqual(legacy[0]['access_scenario'], 'full_scan')
            self.assertTrue(analyze_results(legacy))

    def test_primary_sources_count_leaves_and_overflow_and_preserve_rows(self):
        data = generate_master_detail(95, 100, 42)
        with tempfile.TemporaryDirectory() as directory:
            pool = BufferPool(FileManager(directory), 5, 'LRU')
            left = load_relation(pool, 'aluno', data.master_rows, 'bplus', key=0)
            # Uma única posição de bucket força overflow mesmo com chaves distintas.
            right = load_relation(pool, 'inscricao', data.detail_rows,
                                  'hash', key=1)
            self.assertEqual(left.data_blocks, left.tree.n_leaves)
            self.assertEqual(sum(map(len, left.scan_pages())), 95)
            self.assertEqual(right.data_blocks,
                             right.table.buckets + right.table.stats()['overflow_blocks'])
            self.assertGreater(right.table.stats()['overflow_blocks'], 0)
            self.assertEqual(sum(map(len, right.scan_pages())), 100)
            self.assertEqual(RelationInput.from_source(left, 0).page_count,
                             left.tree.n_leaves)
            self.assertEqual(RelationInput.from_source(right, 1).page_count,
                             right.data_blocks)
            pool.close()

    def test_primary_matrix_same_logical_pairs_and_effective_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            results = run_initial_experiments(
                Path(directory) / 'primary.csv', small_size=35,
                large_size=100, buffer_pages=5, memory_pages=3,
                repetitions=1, policies=('FIFO',), scenarios=('small-large',),
                organizations=('heap-heap', 'bplus-heap', 'bplus-bplus',
                               'heap-hash', 'bplus-hash'), verbose=False)
            self.assertEqual([r.validation_status for r in results], ['ok'] * 5)
            self.assertEqual(len({(r.result_count, r.result_checksum)
                                  for r in results}), 1)
            self.assertEqual(results[1].effective_access_r, 'bplus_leaf_scan')
            self.assertEqual(results[2].effective_access_s, 'bplus_leaf_scan')
            self.assertEqual(results[3].effective_access_s, 'hash_full_scan')
            self.assertEqual(results[4].available_access_s, 'hash_primary')
            self.assertEqual(results[4].physical_organization_r, 'bplus')
            self.assertEqual(results[4].physical_organization_s, 'hash')
            self.assertGreater(results[2].s_data_pages, 0)

    def test_standard_adapter_and_general_specific_metrics(self):
        data = generate_master_detail(20, 35, 42)
        with tempfile.TemporaryDirectory() as directory:
            pool = BufferPool(FileManager(directory), 4, 'FIFO')
            left, right = HeapFile(pool, 'left'), HeapFile(pool, 'right')
            for row in data.master_rows:
                left.insert(registro.encode(*row))
            for row in data.detail_rows:
                right.insert(registro.encode(*row))
            request = JoinRequest(left, right, 0, 1, pool, 3,
                                  {'max_depth': 4})
            spec = ExperimentSpec('unit-phj', 20, 35, 4, 3, 'FIFO', 42, 1)
            result = measure_join(
                PartitionHashJoinAdapter(), request, spec, data.expected_summary)
            self.assertEqual(result.validation_status, 'ok')
            self.assertEqual(result.result_count, 35)
            self.assertEqual(result.algorithm, 'partition_hash_join')
            self.assertGreater(result.physical_reads, 0)
            self.assertGreater(result.physical_writes, 0)
            self.assertGreater(result.partitions_created, 0)
            self.assertEqual(result.theoretical_base_io, 9)
            self.assertEqual(result.measured_io,
                             result.physical_reads + result.physical_writes)
            self.assertEqual(result.effective_access_r, 'scan')
            self.assertEqual(result.effective_access_s, 'scan')
            self.assertEqual(pool.pinned_count(), 0)
            pool.close()

    def test_generation_is_reproducible_and_seed_changes_data(self):
        first = generate_master_detail(25, 40, 42)
        second = generate_master_detail(25, 40, 42)
        other = generate_master_detail(25, 40, 43)
        self.assertEqual(first, second)
        self.assertNotEqual(first.detail_rows, other.detail_rows)

    def test_initial_matrix_writes_csv_compatible_records(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'matrix.csv'
            results = run_initial_experiments(
                output,
                small_size=8,
                large_size=40,
                buffer_pages=4,
                memory_pages=3,
                seed=7,
                repetitions=2,
                policies=('LRU', 'FIFO'),
                scenarios=('small-small', 'small-large', 'large-large'),
                max_depth=4,
                verbose=False,
            )
            self.assertEqual(len(results), 12)
            self.assertTrue(all(r.validation_status == 'ok' for r in results))
            with output.open(encoding='utf-8', newline='') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 12)
            required = {
                'experiment_id', 'algorithm', 'r_size', 's_size',
                'buffer_pages', 'memory_pages', 'replacement_policy', 'seed',
                'repetition', 'elapsed_seconds', 'physical_reads',
                'physical_writes', 'cache_hits', 'cache_misses', 'result_count',
                'validation_status', 'partitions_created',
                'repartition_passes', 'fallback_partitions',
                'theoretical_base_io', 'measured_io', 'io_difference',
                'available_access_r', 'available_access_s',
                'effective_access_r', 'effective_access_s',
            }
            self.assertTrue(required.issubset(rows[0]))

            summaries = analyze_results(rows, threshold_percent=100.0)
            self.assertEqual(len(summaries), 6)
            self.assertTrue(all(item.valid_runs == 2 for item in summaries))
            self.assertTrue(all(item.io_consistent for item in summaries))
            self.assertTrue(all(not item.stable for item in summaries),
                            'menos de três repetições não prova estabilidade')
            summary_path = Path(directory) / 'summary.csv'
            report_path = Path(directory) / 'report.md'
            charts = Path(directory) / 'charts'
            write_summary_csv(summary_path, summaries)
            write_markdown_report(report_path, summaries, output, 100.0)
            write_charts(charts, summaries)
            self.assertEqual(len(read_results(summary_path)), 6)
            self.assertTrue(report_path.exists())
            self.assertTrue((charts / 'phj_mean_time.svg').exists())
            self.assertTrue((charts / 'phj_io_comparison.svg').exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
