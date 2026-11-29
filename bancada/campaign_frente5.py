"""Campanha da Frente 5 (nested-loop em blocos e sort-merge) na bancada da frente 6.

Mesma matriz da campanha do PHJ (`bancada/campaign.py`): 11 layouts/acessos ×
3 tamanhos × LRU/FIFO × 3 repetições, por algoritmo. Reaproveita o executor
`run_configurations`, a medição `measure_join` e o oráculo SQLite da frente 6;
a única diferença é que a validação fora do cronômetro roda o próprio algoritmo
medido (o oráculo da frente 6 roda sempre o PHJ).

Arquivos gerados (não substituem os da frente 6):
- results/frente5_campanha.csv: uma linha por medição, colunas da bancada;
- results/frente5_campanha_metricas.csv: métricas próprias de cada medição
  (lotes, varreduras, corridas, merges parciais), pela mesma `experiment_id`;
- results/frente5_campanha_resumo.csv: um grupo por configuração, com CV;
- results/frente5_campanha_configs.json: configurações executadas.

Comando (raiz do repositório): python -m bancada.campaign_frente5
"""

from collections import Counter
from dataclasses import asdict
import argparse
import csv
import json
from pathlib import Path

from buffer_heap import registro
from .analysis import analyze_results, read_results, write_summary_csv
from .campaign import AVAILABLE, sqlite_multiset, summary_of_pairs
from .frente5 import BlockNestedLoopJoinAdapter, SortMergeJoinAdapter
from .phj import ExperimentConfig, run_configurations


ALGORITHMS = (BlockNestedLoopJoinAdapter.name, SortMergeJoinAdapter.name)
FACTORIES = {BlockNestedLoopJoinAdapter.name: BlockNestedLoopJoinAdapter,
             SortMergeJoinAdapter.name: SortMergeJoinAdapter}


class SQLiteOracleFrente5:
    """Compara o multiconjunto de seis colunas do algoritmo com o SQLite."""

    def __init__(self, algorithm):
        self.factory = FACTORIES[algorithm]
        self.references = {}
        self.validations = 0

    def __call__(self, request, data):
        key = (data.master_rows, data.detail_rows)
        if key not in self.references:
            self.references[key] = sqlite_multiset(data)
        expected = self.references[key]
        execution = self.factory().execute(request)
        try:
            actual = Counter((*registro.decode(left), *registro.decode(right))
                             for left, right in execution.pairs)
        finally:
            close = getattr(execution.pairs, 'close', None)
            if close is not None:
                close()
        if actual != expected:
            raise AssertionError('multiconjunto de seis colunas difere do SQLite')
        if request.buffer.pinned_count() or any(
                kind == 'temp' for kind in request.buffer.fm.kind.values()):
            raise AssertionError('validação deixou pins ou arquivos temporários')
        self.validations += 1
        return summary_of_pairs(expected)


def configurations(algorithm, repetitions=3):
    for scenario in ('small-small', 'small-large', 'large-large'):
        for organization, access, secondary_r, secondary_s in AVAILABLE:
            for policy in ('LRU', 'FIFO'):
                for repetition in range(1, repetitions + 1):
                    yield ExperimentConfig(
                        algorithm=algorithm, organization=organization,
                        scenario=scenario, access_scenario=access,
                        secondary_r=secondary_r, secondary_s=secondary_s,
                        seed=42, policy=policy,
                        buffer_pages=32, memory_pages=16, repetition=repetition)


def run_campaign(output, metrics_output, summary, config_path, *, repetitions=3):
    if repetitions < 3:
        raise ValueError('a campanha exige pelo menos três repetições')
    tmp = Path(output).with_suffix('.parcial.csv')
    all_results, metric_rows, all_configs, validations = [], [], [], 0
    for algorithm in ALGORITHMS:
        adapter = FACTORIES[algorithm]()      # instância única: guarda o log
        oracle = SQLiteOracleFrente5(algorithm)
        configs = list(configurations(algorithm, repetitions))
        results = run_configurations(tmp, configs, adapters={algorithm: adapter},
                                     oracle=oracle, verbose=False)
        if len(adapter.log) != len(results):
            raise RuntimeError('métricas próprias não alinham com as medições')
        for result, m in zip(results, adapter.log):
            metric_rows.append({'experiment_id': result.experiment_id,
                                'algorithm': algorithm, **m})
        all_results += results
        all_configs += configs
        validations += oracle.validations
    tmp.unlink(missing_ok=True)

    rows = [r.as_row() for r in all_results]
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    fields = ['experiment_id', 'algorithm']
    for m in metric_rows:
        fields += [k for k in m if k not in fields]
    with Path(metrics_output).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(metric_rows)

    summaries = analyze_results(read_results(output), threshold_percent=5.0)
    write_summary_csv(summary, summaries)
    Path(config_path).write_text(json.dumps([asdict(c) for c in all_configs], indent=2,
                                            ensure_ascii=False) + '\n', encoding='utf-8')
    bad = [r for r in all_results if r.validation_status != 'ok' or
           not r.pending_writes_flushed or not r.temporary_files_cleaned or
           r.pinned_pages_after]
    if bad or len(summaries) != len(ALGORITHMS) * 3 * 2 * len(AVAILABLE):
        raise RuntimeError(f'campanha incompleta ou com validação falha: {len(bad)} linhas')
    return all_results, summaries, validations


def main(argv=None):
    parser = argparse.ArgumentParser(description='Campanha da Frente 5')
    parser.add_argument('--output', default='results/frente5_campanha.csv')
    parser.add_argument('--metrics', default='results/frente5_campanha_metricas.csv')
    parser.add_argument('--summary', default='results/frente5_campanha_resumo.csv')
    parser.add_argument('--configs', default='results/frente5_campanha_configs.json')
    parser.add_argument('--repetitions', type=int, default=3)
    args = parser.parse_args(argv)
    results, summaries, validations = run_campaign(
        args.output, args.metrics, args.summary, args.configs,
        repetitions=args.repetitions)
    print(f'{len(results)} medições válidas; {len(summaries)} configurações; '
          f'{validations} comparações com SQLite; '
          f'{sum(not s.stable for s in summaries)} com CV de tempo > 5%; '
          f'CSV: {args.output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
