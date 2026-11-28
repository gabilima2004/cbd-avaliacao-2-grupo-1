"""Campanha reproduzível do PHJ com oráculo SQLite fora do cronômetro."""

from collections import Counter
from dataclasses import asdict
import argparse
import json
from pathlib import Path
import sqlite3

from buffer_heap import registro
from .analysis import analyze_results, read_results, write_summary_csv
from .core import MASK128, PartitionHashJoinAdapter, pair_token
from .phj import (ExperimentConfig, ORGANIZATIONS, generate_master_detail,
                  run_configurations)


AVAILABLE = tuple((organization, 'full_scan', 'none')
                  for organization in ORGANIZATIONS) + (
    ('heap-bplus', 'primary_secondary', 'hash_unique'),
    ('heap-hash', 'primary_secondary', 'hash_unique'),
)

PENDING = (
    ('bplus-heap + B+ secundária em Inscrição',
     'B+ secundária NOT UNIQUE com uma chave por folha e lista de RIDs'),
    ('hash-heap + B+ secundária em Inscrição',
     'B+ secundária NOT UNIQUE e confirmação de clustering'),
    ('heap-heap com secundários em ambos',
     'B+ secundária NOT UNIQUE de Inscrição; Hash UNIQUE de Aluno já disponível'),
    ('B+/Hash com índice secundário clustering',
     'índice B+ secundário e confirmação da semântica de clustering'),
    ('Block Nested Loop e Sort-Merge',
     'entrega dos algoritmos e adaptadores pelo outro integrante'),
)


def sqlite_multiset(data):
    db = sqlite3.connect(':memory:')
    try:
        db.execute('create table aluno(id integer, dre integer, cr integer)')
        db.execute('create table inscricao(id integer, aluno_id integer, turma integer)')
        db.executemany('insert into aluno values(?,?,?)', data.master_rows)
        db.executemany('insert into inscricao values(?,?,?)', data.detail_rows)
        return Counter(db.execute(
            'select a.id,a.dre,a.cr,i.id,i.aluno_id,i.turma '
            'from aluno a join inscricao i on a.id=i.aluno_id'))
    finally:
        db.close()


def summary_of_pairs(pairs):
    checksum = sum(pair_token(registro.encode(*row[:3]),
                              registro.encode(*row[3:])) * multiplicity
                   for row, multiplicity in pairs.items()) & MASK128
    return sum(pairs.values()), f'{checksum:032x}'


class SQLiteOracle:
    def __init__(self):
        self.references = {}
        self.validations = 0

    def __call__(self, request, data):
        key = (data.master_rows, data.detail_rows)
        if key not in self.references:
            self.references[key] = sqlite_multiset(data)
        expected = self.references[key]
        execution = PartitionHashJoinAdapter().execute(request)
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


def configurations(repetitions=3):
    for scenario in ('small-small', 'small-large', 'large-large'):
        for organization, access, secondary in AVAILABLE:
            for policy in ('LRU', 'FIFO'):
                for repetition in range(1, repetitions + 1):
                    yield ExperimentConfig(
                        organization=organization, scenario=scenario,
                        access_scenario=access, secondary_r=secondary,
                        seed=42, policy=policy, buffer_pages=32,
                        memory_pages=16, repetition=repetition)


def run_campaign(output, summary, report, config_path, *, repetitions=3):
    if repetitions < 3:
        raise ValueError('a campanha exige pelo menos três repetições')
    configs = list(configurations(repetitions))
    oracle = SQLiteOracle()
    results = run_configurations(output, configs, oracle=oracle, verbose=False)
    summaries = analyze_results(read_results(output), threshold_percent=5.0)
    write_summary_csv(summary, summaries)
    config_path = Path(config_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps([asdict(c) for c in configs], indent=2,
                                      ensure_ascii=False) + '\n', encoding='utf-8')
    unstable = [s for s in summaries if not s.stable]
    lines = [
        '# Campanha PHJ: organizações e acessos disponíveis', '',
        'Comando: `python -m bancada.campaign` (raiz do repositório).',
        f'Arquivos: `{output}`, `{summary}`, `{config_path}`.', '',
        'Parâmetros: 248 × 248, 248 × 3.968 e 3.968 × 3.968; seed 42; '
        'Buffer Pool 32; memória de trabalho 16; LRU e FIFO.',
        f'Cobertura: {len(AVAILABLE)} layouts/acessos × 3 tamanhos × 2 políticas '
        f'= {len(summaries)} configurações; {len(results)} execuções; '
        f'{oracle.validations} comparações de multiconjuntos com SQLite, '
        'fora do cronômetro.',
        f'Validação: {sum(r.validation_status == "ok" for r in results)} execuções válidas; '
        f'{len(unstable)} configurações com CV acima de 5% ou menos de três válidas.', '',
        'A carga e o oráculo SQLite ocorrem fora da medição. Cada medição '
        'reinicia o Buffer Pool e os contadores, consome o gerador e faz flush. '
        'O PHJ varre as fontes mesmo quando há acesso primário ou secundário. '
        'O custo estimado 3 × (páginas de dados R + S) é uma referência base; '
        'a E/S medida inclui temporários e overhead.', '',
        '## Cobertura executada', '',
        '| R | S | Índice secundário de R | Acesso |',
        '|---|---|---|---|',
    ]
    for organization, access, secondary in AVAILABLE:
        r, s = organization.split('-')
        lines.append(f'| {r} | {s} | {secondary} | {access} |')
    lines += ['', '## Configurações acima de 5% de CV', '',
              '| R | S | Índices disponíveis | Tamanho | Política | CV % | Válidas |',
              '|---|---|---|---|---|---:|---:|']
    for s in unstable:
        lines.append(f'| {s.physical_organization_r} | {s.physical_organization_s} '
                     f'| {s.available_access_r}; {s.available_access_s} | '
                     f'{s.r_size} × {s.s_size} | {s.replacement_policy} | '
                     f'{s.cv_percent:.2f} | {s.valid_runs}/{s.repetitions} |')
    if not unstable:
        lines.append('| — | — | — | — | — | — | — |')
    lines += ['', '## Pendências de integração', '',
              '| Combinação | Componente necessário |', '|---|---|']
    for case, component in PENDING:
        lines.append(f'| {case} | {component} |')
    lines += ['', 'Resultados brutos e CV de todas as configurações estão nos CSVs.']
    report = Path(report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    if len(results) != len(configs) or len(summaries) != 3 * 2 * len(AVAILABLE) or any(
            r.validation_status != 'ok' or not r.pending_writes_flushed or
            not r.temporary_files_cleaned or r.pinned_pages_after
            for r in results):
        raise RuntimeError('campanha incompleta ou com validação falha; confira o CSV')
    return results, summaries


def main(argv=None):
    parser = argparse.ArgumentParser(description='Campanha completa disponível do PHJ')
    parser.add_argument('--output', default='results/phj_campanha_integrada.csv')
    parser.add_argument('--summary', default='results/phj_campanha_integrada_resumo.csv')
    parser.add_argument('--report', default='docs/RELATORIO_CAMPANHA_PHJ.md')
    parser.add_argument('--configs', default='results/phj_campanha_integrada_configs.json')
    parser.add_argument('--repetitions', type=int, default=3)
    args = parser.parse_args(argv)
    results, summaries = run_campaign(args.output, args.summary, args.report,
                                      args.configs, repetitions=args.repetitions)
    print(f'{len(results)} medições válidas; {len(summaries)} configurações; '
          f'{sum(not s.stable for s in summaries)} com CV > 5%; '
          f'CSV: {args.output}; resumo: {args.summary}; relatório: {args.report}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
