"""Confere a cobertura e o resultado das campanhas PHJ e Frente 5.

Uso: python -m bancada.comparar_campanhas
"""

from collections import Counter, defaultdict
import csv
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FILES = (ROOT / 'results/phj_campanha_integrada.csv',
         ROOT / 'results/frente5_campanha.csv')
ALGORITHMS = {'partition_hash_join', 'block_nested_loop_join', 'sort_merge_join'}


def configuration(row):
    return tuple(row[field] for field in (
        'r_size', 's_size', 'replacement_policy', 'seed', 'buffer_pages',
        'memory_pages', 'physical_organization_r', 'physical_organization_s',
        'available_access_r', 'available_access_s', 'access_scenario'))


def check(files=FILES):
    groups = defaultdict(list)
    for path in files:
        with Path(path).open(encoding='utf-8', newline='') as stream:
            for row in csv.DictReader(stream):
                groups[configuration(row)].append(row)
    if len(groups) != 66:
        raise AssertionError(f'esperadas 66 configurações; obtidas {len(groups)}')
    for key, rows in groups.items():
        counts = Counter(row['algorithm'] for row in rows)
        if set(counts) != ALGORITHMS or any(n != 3 for n in counts.values()):
            raise AssertionError(f'cobertura incompleta: {key}: {counts}')
        if len({(r['result_count'], r['result_checksum']) for r in rows}) != 1:
            raise AssertionError(f'multiconjunto divergente: {key}')
        for row in rows:
            if row['validation_status'] != 'ok':
                raise AssertionError(f'execução inválida: {row["experiment_id"]}')
            if (row['pinned_pages_after'] != '0' or
                    row['temporary_files_cleaned'].lower() != 'true' or
                    row['pending_writes_flushed'].lower() != 'true'):
                raise AssertionError(f'recurso pendente: {row["experiment_id"]}')
    return len(groups), sum(map(len, groups.values()))


def main():
    groups, runs = check()
    print(f'{groups} configurações comuns; {runs} execuções válidas; '
          'contagem e checksum iguais nos três joins; sem pins ou temporários')


if __name__ == '__main__':
    main()
