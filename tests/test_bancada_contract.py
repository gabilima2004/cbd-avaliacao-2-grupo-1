"""Contrato de medição compartilhado por adaptadores de join."""

import csv
from pathlib import Path
import tempfile
import unittest

from bancada import ExperimentSpec, JoinExecution, JoinRequest, measure_join, write_csv
from bancada.analysis import analyze_results, read_results
from bancada.phj import generate_master_detail
from buffer_heap import BufferPool, FileManager, HeapFile, registro


class SimpleAdapter:
    name = 'simple_join'

    def __init__(self, mode='complete'):
        self.mode = mode
        self.starts = []
        self.finished = 0
        self.closed = 0

    def execute(self, request):
        pool = request.buffer
        self.starts.append((len(pool.frames), pool.stats()['requests'],
                            pool.stats()['physical_reads'],
                            pool.stats()['physical_writes']))

        def pairs():
            try:
                for left_page in request.relation_r.scan_pages():
                    for left in left_page:
                        for right_page in request.relation_s.scan_pages():
                            for right in right_page:
                                if registro.field(left, 0) == registro.field(right, 1):
                                    if self.mode == 'mismatch':
                                        return
                                    yield left, right
                                    if self.mode == 'failure':
                                        # Uma escrita pendente deve ser descarregada
                                        # mesmo quando o iterador falha.
                                        page = pool.pin('audit.data', 0)
                                        page[0] = 1
                                        pool.unpin('audit.data', 0, dirty=True)
                                        raise RuntimeError('falha simulada')
                self.finished += 1
            finally:
                self.closed += 1

        return JoinExecution(pairs(), lambda: {})


class BenchContractTests(unittest.TestCase):
    def test_cold_full_consumption_invalid_and_failed_rows(self):
        data = generate_master_detail(8, 13, 42)
        with tempfile.TemporaryDirectory() as directory:
            pool = BufferPool(FileManager(directory), 4, 'LRU')
            left = HeapFile(pool, 'aluno.heap')
            right = HeapFile(pool, 'inscricao.heap')
            for row in data.master_rows:
                left.insert(registro.encode(*row))
            for row in data.detail_rows:
                right.insert(registro.encode(*row))
            pool.fm.open('audit.data', 'data')
            pool.allocate('audit.data')
            pool.flush()
            request = JoinRequest(left, right, 0, 1, pool, 3)
            results = []
            adapters = [SimpleAdapter(), SimpleAdapter('mismatch'),
                        SimpleAdapter('failure'), SimpleAdapter()]
            for repetition, adapter in enumerate(adapters, 1):
                spec = ExperimentSpec('contract', 8, 13, 4, 3, 'LRU', 42,
                                      repetition)
                results.append(measure_join(adapter, request, spec,
                                            data.expected_summary))
            self.assertEqual([r.validation_status for r in results],
                             ['ok', 'mismatch', 'error', 'ok'])
            self.assertEqual(adapters[0].finished, 1)
            self.assertEqual(adapters[-1].finished, 1)
            self.assertEqual([a.closed for a in adapters], [1, 1, 1, 1])
            self.assertEqual([a.starts[0] for a in adapters], [(0, 0, 0, 0)] * 4)
            self.assertTrue(all(r.pending_writes_flushed for r in results))
            self.assertTrue(all(r.temporary_files_cleaned and
                                r.pinned_pages_after == 0 for r in results))
            self.assertIn('falha simulada', results[2].error_message)
            self.assertGreater(results[2].physical_writes, 0)
            self.assertEqual(pool.fm.read_block('audit.data', 0)[0], 1)

            path = Path(directory) / 'measurements.csv'
            write_csv(path, results)
            with path.open(newline='', encoding='utf-8') as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([row['validation_status'] for row in rows],
                             ['ok', 'mismatch', 'error', 'ok'])
            self.assertEqual(analyze_results(read_results(path))[0].invalid_runs, 2)
            pool.close()

    def test_unremoved_temporary_is_reported(self):
        data = generate_master_detail(2, 2, 2)

        class LeakyAdapter(SimpleAdapter):
            def execute(self, request):
                HeapFile(request.buffer, 'forgotten.heap', kind='temp')
                return super().execute(request)

        with tempfile.TemporaryDirectory() as directory:
            pool = BufferPool(FileManager(directory), 4)
            left, right = HeapFile(pool, 'left'), HeapFile(pool, 'right')
            for row in data.master_rows:
                left.insert(registro.encode(*row))
            for row in data.detail_rows:
                right.insert(registro.encode(*row))
            request = JoinRequest(left, right, 0, 1, pool, 3)
            spec = ExperimentSpec('leak', 2, 2, 4, 3, 'LRU', 2, 1)
            result = measure_join(LeakyAdapter(), request, spec,
                                  data.expected_summary)
            self.assertEqual(result.validation_status, 'error')
            self.assertFalse(result.temporary_files_cleaned)
            self.assertIn('temporários não removidos', result.error_message)
            pool.remove_file('forgotten.heap')
            pool.close()


if __name__ == '__main__':
    unittest.main()
