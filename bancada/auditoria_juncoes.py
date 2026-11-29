"""Executa a matriz de junções com referência SQLite e gera somente dados."""

import argparse
from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
from statistics import mean

from buffer_heap import SLOTS
from .campaign import configurations, sqlite_multiset, summary_of_pairs
from .phj import ADAPTERS, run_configurations


@lru_cache(maxsize=3)
def reference(data):
    return summary_of_pairs(sqlite_multiset(data))


def variation(values):
    average = mean(values)
    return 100 * (max(values) - min(values)) / average if average else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', required=True)
    parser.add_argument('--somente-clustering', action='store_true')
    args = parser.parse_args()
    configs = [replace(config, algorithm=algorithm)
               for algorithm in ADAPTERS for config in configurations()
               if not args.somente_clustering or config.secondary_s == 'bplus_clustering']
    results = run_configurations(args.saida, configs, verbose=False,
                                 oracle=lambda _, data: reference(data))
    groups = defaultdict(list)
    valid = 0
    for r in results:
        groups[r.experiment_id.rsplit('-rep', 1)[0]].append(r)
        valid += (r.validation_status == 'ok' and r.pending_writes_flushed
                  and r.temporary_files_cleaned and r.pinned_pages_after == 0
                  and r.cache_hits + r.cache_misses == r.buffer_requests
                  and r.measured_io == r.physical_reads + r.physical_writes
                  and r.theoretical_base_io is not None
                  and r.max_build_records <= (r.memory_pages - 2) * SLOTS)
    unstable_io = sum(max(variation([r.physical_reads for r in group]),
                          variation([r.physical_writes for r in group])) >= 5
                      for group in groups.values())
    unstable_time = sum(variation([r.elapsed_seconds for r in group]) >= 5
                        for group in groups.values())
    print(f'Execucoes validas: {valid}/{len(configs)}')
    print(f'Configuracoes: {len(groups)}')
    print(f'Configuracoes com variacao de E/S >= 5%: {unstable_io}')
    print(f'Configuracoes com variacao de tempo >= 5%: {unstable_time}')
    return int(valid != len(configs) or any(len(group) != 3 for group in groups.values())
               or unstable_io > 0)


if __name__ == '__main__':
    raise SystemExit(main())
