"""Frente 5 na bancada da frente 6: adaptadores, B+ primária real e SQLite."""

import unittest
import json
from pathlib import Path
import tempfile

from bancada.campaign_frente5 import SQLiteOracleFrente5
from bancada.campaign import AVAILABLE
from bancada.frente5 import (BlockNestedLoopJoinAdapter, FonteOrdenada,
                             SortMergeJoinAdapter, ordenada_por)
from bancada.phj import ExperimentConfig, main, run_configurations

NL, SM = BlockNestedLoopJoinAdapter.name, SortMergeJoinAdapter.name


def roda(algorithm, organization, scenario, policy='LRU', small=35, large=100,
         access='full_scan', secondary_r='none', memory=16, buffer=32,
         secondary_s='none'):
    adapter = {NL: BlockNestedLoopJoinAdapter, SM: SortMergeJoinAdapter}[algorithm]()
    cfg = ExperimentConfig(algorithm=algorithm, organization=organization,
                           scenario=scenario, access_scenario=access,
                           secondary_r=secondary_r, secondary_s=secondary_s, policy=policy,
                           small_size=small, large_size=large,
                           memory_pages=memory, buffer_pages=buffer)
    oracle = SQLiteOracleFrente5(algorithm)
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        [r] = run_configurations(os.path.join(d, 'x.csv'), [cfg],
                                 adapters={algorithm: adapter}, oracle=oracle,
                                 verbose=False)
    return r, adapter.log[0], oracle


class SQLiteNasOrganizacoes(unittest.TestCase):
    """Cada algoritmo, cada organização disponível, LRU e FIFO: igual ao SQLite."""

    def test_multiconjunto_igual_ao_sqlite(self):
        layouts = AVAILABLE
        for algorithm in (NL, SM):
            for org, access, secondary_r, secondary_s in layouts:
                for policy in ('LRU', 'FIFO'):
                    with self.subTest(algorithm=algorithm, org=org, policy=policy):
                        r, _, oracle = roda(algorithm, org, 'small-large', policy,
                                            access=access, secondary_r=secondary_r,
                                            secondary_s=secondary_s)
                        self.assertEqual(oracle.validations, 1)
                        self.assertEqual(r.validation_status, 'ok', r.error_message)
                        self.assertTrue(r.temporary_files_cleaned)
                        self.assertEqual(r.pinned_pages_after, 0)

    def test_cli_geral_aceita_os_tres_adaptadores(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'configs.json'
            output = Path(directory) / 'joins.csv'
            config.write_text(json.dumps([
                {'algorithm': algorithm, 'organization': 'heap-heap',
                 'scenario': 'small-small', 'small_size': 12,
                 'buffer_pages': 5, 'memory_pages': 3}
                for algorithm in ('partition_hash_join', NL, SM)]),
                encoding='utf-8')
            self.assertEqual(main(['--configurations', str(config),
                                   '--output', str(output)]), 0)
            from bancada.analysis import read_results
            rows = read_results(output)
            self.assertEqual([r['validation_status'] for r in rows], ['ok'] * 3)
            self.assertEqual(len({(r['result_count'], r['result_checksum'])
                                  for r in rows}), 1)
            self.assertEqual({r['algorithm'] for r in rows},
                             {'partition_hash_join', NL, SM})


class BPlusRealOrdenada(unittest.TestCase):
    """O sort-merge pula a ordenação do lado em B+ primária pelo campo da junção."""

    def test_bplus_bplus_nao_grava_corrida(self):
        r, m, _ = roda(SM, 'bplus-bplus', 'large-large', small=248, large=3968)
        self.assertEqual(r.validation_status, 'ok', r.error_message)
        self.assertEqual((m['acesso_r'], m['acesso_s']), ('ordered', 'ordered'))
        self.assertEqual(m['paginas_temp_gravadas'], 0)
        self.assertEqual(r.physical_writes, 0)
        self.assertEqual(r.measured_io, r.r_data_pages + r.s_data_pages)
        self.assertEqual(r.effective_access_r, 'bplus_ordered_scan')

    def test_um_lado_ordenado(self):
        r, m, _ = roda(SM, 'bplus-heap', 'large-large', small=248, large=3968)
        self.assertEqual(r.validation_status, 'ok', r.error_message)
        self.assertEqual((m['acesso_r'], m['acesso_s']), ('ordered', 'scan'))
        self.assertEqual(m['corridas_iniciais_r'], 0)
        self.assertEqual(m['corridas_iniciais_s'], 9)
        # Aluno lido uma vez (128) + Inscrição pelo livro (3 × 128 = 384).
        self.assertEqual(r.theoretical_base_io, 128 + 384)

    def test_hash_nao_conta_como_ordenado(self):
        _, m, _ = roda(SM, 'hash-hash', 'small-large')
        self.assertEqual((m['acesso_r'], m['acesso_s']), ('scan', 'scan'))

    def test_bplus_por_outro_campo_nao_e_ordenada(self):
        class Arvore:
            key_idx = 0

        class Fonte:
            tree = Arvore()
        self.assertTrue(ordenada_por(Fonte(), 0))
        self.assertFalse(ordenada_por(Fonte(), 1))
        self.assertEqual(FonteOrdenada(Fonte(), 0).ordem, 0)


class CustoNaBancada(unittest.TestCase):
    """Os números de referência da frente 5 se repetem dentro da bancada."""

    def test_heap_heap_base_do_plano(self):
        esperado = {(NL, 'small-small'): (16, 16), (NL, 'small-large'): (136, 136),
                    (NL, 'large-large'): (1408, 1408), (SM, 'small-small'): (16, 16),
                    (SM, 'small-large'): (392, 405), (SM, 'large-large'): (768, 874)}
        for (algorithm, scenario), (livro, medido) in esperado.items():
            with self.subTest(algorithm=algorithm, scenario=scenario):
                r, _, _ = roda(algorithm, 'heap-heap', scenario, small=248, large=3968)
                self.assertEqual(r.validation_status, 'ok', r.error_message)
                self.assertEqual(r.theoretical_base_io, livro)
                self.assertEqual(r.measured_io, medido)

    def test_nested_loop_externa_menor_e_lotes(self):
        _, m, _ = roda(NL, 'heap-heap', 'large-large', small=248, large=3968)
        self.assertEqual(m['lotes_externos'], 10)          # ceil(128 / 14)
        self.assertEqual(m['varreduras_internas'], 10)
        self.assertLessEqual(m['max_paginas_lote'], 14)

    def test_opcao_desconhecida_vira_erro(self):
        adapter = BlockNestedLoopJoinAdapter()
        from bancada.core import JoinRequest
        req = JoinRequest(None, None, 0, 1, None, 16, {'x': 1})
        with self.assertRaises(ValueError):
            adapter.execute(req)


if __name__ == '__main__':
    unittest.main()
