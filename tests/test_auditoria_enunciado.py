"""Cobertura explícita do enunciado e semântica NATURAL JOIN com módulos reais."""
from collections import Counter
from itertools import product
import tempfile
import unittest

from bancada.auditoria import access_case, natural_multiset, NaturalJoinOracle
from bancada.core import JoinRequest
from bancada.phj import MasterDetailData, load_relation
from buffer_heap import BufferPool, FileManager
from tests.bench_frente4 import OPS, RANGES
from tests.bench_integracao_frente4 import configurations


class TestAuditoriaEnunciado(unittest.TestCase):
    def test_cinco_acessos_tres_algoritmos_tamanhos_politicas_e_repeticoes(self):
        configs = list(configurations())
        actual = {(c.algorithm, access_case(c.organization, c.access_scenario),
                   c.scenario, c.policy, c.repetition) for c in configs}
        expected = set(product(
            ('partition_hash_join', 'block_nested_loop_join', 'sort_merge_join'),
            'abcde', ('small-small', 'small-large', 'large-large'),
            ('LRU', 'FIFO'), (1, 2, 3)))
        self.assertEqual(actual, expected)
        self.assertEqual(len(configs), 810)
        self.assertTrue(all(c.small_size == 248 and c.large_size == 3968 for c in configs))

    def test_quatro_desigualdades_com_1_e_50_porcento(self):
        self.assertEqual({op for op, _, _ in RANGES}, {'<', '<=', '>', '>='})
        self.assertEqual(len(RANGES), 8)
        for op, limit, selectivity in RANGES:
            n = sum(OPS[op](key, limit) for key in range(100))
            self.assertEqual(n, 1 if selectivity == 'baixa' else 50)

    def test_natural_join_coluna_comum_duplicatas_e_fk_sem_correspondencia(self):
        data = MasterDetailData(
            ((1, 100, 20), (2, 200, 40)),
            ((7, 1, 50), (7, 1, 50), (8, 2, 60), (9, 9, 70)), (0, ''))
        expected = Counter({(1, 100, 20, 7, 1, 50): 2,
                            (2, 200, 40, 8, 2, 60): 1})
        self.assertEqual(natural_multiset(data), expected)
        for algorithm in ('partition_hash_join', 'block_nested_loop_join', 'sort_merge_join'):
            with self.subTest(algorithm=algorithm), tempfile.TemporaryDirectory() as d:
                with BufferPool(FileManager(d), 8, 'LRU') as pool:
                    left = load_relation(pool, 'aluno', data.master_rows, 'heap', key=0)
                    right = load_relation(pool, 'inscricao', data.detail_rows, 'heap', key=1)
                    request = JoinRequest(left, right, 0, 1, pool, 3)
                    oracle = NaturalJoinOracle(algorithm)
                    self.assertEqual(oracle(request, data)[0], 3)
                    self.assertEqual(oracle.validations, 1)
                    self.assertEqual(pool.pinned_count(), 0)
