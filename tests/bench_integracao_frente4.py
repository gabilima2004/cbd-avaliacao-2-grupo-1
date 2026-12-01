"""Campanha dos três joins com a B+ secundária agora integrada.

python tests/bench_integracao_frente4.py [--saida arquivo.csv]
810 medições: 15 layouts x 3 tamanhos x 2 políticas x 3 joins x 3 repetições.
As consultas são validadas por multiconjunto completo no SQLite, fora do tempo.
Pequena=248, grande=3968. A ocupação física é conferida em cada layout.
O clustering físico em hash pertence à frente 3 e não faz parte desta campanha.
"""
import argparse
from itertools import groupby
import csv
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bancada.campaign import AVAILABLE
from bancada.auditoria import NaturalJoinOracle, access_case
from bancada.core import write_csv
from bancada.phj import ADAPTERS, ExperimentConfig, run_configurations


# Mantém a matriz histórica de 15 layouts desta auditoria. A campanha geral em
# bancada.campaign cobre os 20 layouts disponíveis após a consolidação.
LAYOUTS = tuple(layout for layout in AVAILABLE if
                layout[1] == 'full_scan' or layout in (
                    ('heap-bplus', 'primary_secondary', 'hash_unique', 'none'),
                    ('heap-hash', 'primary_secondary', 'hash_unique', 'none'))) + (
    ('bplus-heap', 'primary_secondary', 'none', 'bplus_nonunique'),
    ('bplus-hash', 'primary_secondary', 'none', 'bplus_nonunique'),
    ('heap-heap', 'secondary_secondary', 'hash_unique', 'bplus_nonunique'),
    ('heap-bplus', 'secondary_secondary', 'hash_unique', 'bplus_clustering'),
)
SMALL_SIZE = 248


def configurations():
    for algorithm in ADAPTERS:
        for scenario in ('small-small', 'small-large', 'large-large'):
            for organization, access, left_index, right_index in LAYOUTS:
                for policy in ('LRU', 'FIFO'):
                    for repetition in range(1, 4):
                        yield ExperimentConfig(
                            algorithm=algorithm, scenario=scenario, organization=organization,
                            access_scenario=access, secondary_r=left_index, secondary_s=right_index,
                            policy=policy, repetition=repetition,
                            small_size=SMALL_SIZE, large_size=3968)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path,
                        default=Path('docs/ia/frente4/auditoria_final/joins_ultima_execucao.csv'))
    args = parser.parse_args()
    configs = list(configurations())
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    all_results = []
    validations = 0
    for algorithm in ADAPTERS:
        selected = [c for c in configs if c.algorithm == algorithm]
        oracle = NaturalJoinOracle(algorithm)
        results = run_configurations(args.saida, selected, oracle=oracle, verbose=False)
        all_results.extend(results)
        validations += oracle.validations
        print(f'{algorithm}: {len(results)} medicoes; SQLite NATURAL JOIN multiconjunto=OK', flush=True)
    write_csv(args.saida, all_results)
    for result in all_results:
        for size, pages in ((result.r_size, result.r_data_pages),
                            (result.s_size, result.s_data_pages)):
            if (size == SMALL_SIZE) != (pages <= result.memory_pages):
                raise AssertionError('classificação pequena/grande não corresponde à ocupação física')
    coverage = {(c.algorithm, access_case(c.organization, c.access_scenario),
                 c.scenario, c.policy) for c in configs}
    if len(coverage) != 3 * 5 * 3 * 2:
        raise AssertionError('faltam cenários obrigatórios a..e dos três joins')
    with args.saida.with_suffix('.cobertura.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('algoritmo', 'acesso_enunciado', 'tamanho', 'politica'))
        writer.writerows(sorted(coverage))
    def key(row):
        return (row.algorithm, row.physical_organization_r, row.physical_organization_s,
                row.r_size, row.s_size, row.replacement_policy,
                row.available_access_r, row.available_access_s)
    groups = []
    for group_key, items in groupby(sorted(all_results, key=key), key=key):
        rows = list(items)
        if len(rows) != 3 or any(r.validation_status != 'ok' or r.pinned_pages_after or
                                  not r.temporary_files_cleaned for r in rows):
            raise AssertionError('falha de validacao, repeticao, pin ou temporario')
        io = [r.physical_reads + r.physical_writes for r in rows]
        mean = statistics.mean(io)
        variation = 100 * (max(io) - min(io)) / mean if mean else 0
        if variation >= 5:
            raise AssertionError(f'variacao de E/S >=5%: {group_key}')
        groups.append(dict(algoritmo=group_key[0], organizacao_r=group_key[1],
                           organizacao_s=group_key[2], registros_r=group_key[3],
                           registros_s=group_key[4], politica=group_key[5],
                           acesso_r=group_key[6], acesso_s=group_key[7],
                           repeticoes=3, leituras=rows[0].physical_reads,
                           gravacoes=rows[0].physical_writes, variacao_io_pct=variation))
    with args.saida.with_suffix('.resumo.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(groups[0]))
        writer.writeheader()
        writer.writerows(groups)
    text = (f'CENARIOS={len(groups)}; MEDICOES={len(all_results)}; SQLITE_EXATO={validations}; '
            f'PEQUENA={SMALL_SIZE}; GRANDE=3968; CLASSIFICACAO_FISICA=OK; '
            'ACESSOS_A_B_C_D_E=OK; NATURAL_JOIN=OK; '
            'PINS=0; TEMPORARIOS_LIMPOS=OK; VARIACAO_IO<5%=OK\nEXIT_CODE=0\n')
    args.saida.with_suffix('.txt').write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
