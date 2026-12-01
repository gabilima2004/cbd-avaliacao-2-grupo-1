"""PHJ com as organizações físicas reais, comparado a INNER JOIN SQLite."""

from collections import Counter
import os
import sqlite3
import tempfile
import unittest

from bancada import JoinRequest, PartitionHashJoinAdapter
from bancada.phj import generate_master_detail, load_relation
from buffer_heap import BufferPool, FileManager, registro
from partition_hash_join import RelationInput


ORGANIZATIONS = ('heap-heap', 'bplus-heap', 'bplus-bplus', 'bplus-hash')


def sqlite_pairs(data):
    db = sqlite3.connect(':memory:')
    try:
        db.execute('create table aluno(id integer, dre integer, cr integer)')
        db.execute('create table inscricao(id integer, aluno_id integer, turma integer)')
        db.executemany('insert into aluno values (?, ?, ?)', data.master_rows)
        db.executemany('insert into inscricao values (?, ?, ?)', data.detail_rows)
        return Counter(db.execute(
            'select a.id, a.dre, a.cr, i.id, i.aluno_id, i.turma '
            'from aluno a join inscricao i on a.id = i.aluno_id'))
    finally:
        db.close()


class PrimarySourceIntegrationTests(unittest.TestCase):
    def test_all_organizations_against_sqlite_both_policies(self):
        for r_size, s_size in ((35, 100), (248, 3968)):
            data = generate_master_detail(r_size, s_size, 42)
            expected = sqlite_pairs(data)
            self.assertEqual(sum(expected.values()), s_size)
            self.assertTrue(any(sum(1 for row in data.detail_rows
                                    if row[1] == alumno) > 1
                                for alumno in range(r_size)))
            for organization in ORGANIZATIONS:
                for policy in ('LRU', 'FIFO'):
                    with self.subTest(size=(r_size, s_size),
                                      organization=organization, policy=policy):
                        with tempfile.TemporaryDirectory() as directory:
                            pool = BufferPool(FileManager(directory), 32, policy)
                            org_r, org_s = organization.split('-')
                            left = load_relation(pool, 'aluno', data.master_rows,
                                                 org_r, key=0)
                            right = load_relation(pool, 'inscricao', data.detail_rows,
                                                  org_s, key=1)
                            if org_r == 'bplus':
                                self.assertEqual(left.data_blocks,
                                                 left.tree.n_leaves)
                            if org_s == 'bplus':
                                self.assertEqual(right.data_blocks,
                                                 right.tree.n_leaves)
                            if org_s == 'hash':
                                self.assertEqual(right.data_blocks,
                                                 right.table.buckets +
                                                 right.table.stats()['overflow_blocks'])
                            self.assertEqual(RelationInput.from_source(left, 0).page_count,
                                             left.data_blocks)
                            self.assertEqual(RelationInput.from_source(right, 1).page_count,
                                             right.data_blocks)

                            # Toda a carga e a inspeção do catálogo precedem a execução.
                            pool.drop_all()
                            pool.reset_stats()
                            request = JoinRequest(left, right, 0, 1, pool, 16)
                            execution = PartitionHashJoinAdapter().execute(request)
                            actual = Counter(
                                (*registro.decode(lraw), *registro.decode(rraw))
                                for lraw, rraw in execution.pairs)
                            self.assertEqual(actual, expected)
                            self.assertEqual(execution.specific_metrics()['operator_output_pairs'],
                                             sum(actual.values()))
                            self.assertEqual(pool.pinned_count(), 0)
                            self.assertEqual([name for name in pool.fm.kind
                                              if pool.fm.kind[name] == 'temp'], [])
                            self.assertEqual([name for name in os.listdir(directory)
                                              if name.startswith('phj_')], [])
                            self.assertGreater(pool.stats()['physical_reads'], 0)
                            pool.close()


if __name__ == '__main__':
    unittest.main()
