"""Matriz inicial Heap File + Partition Hash Join."""

import argparse
from dataclasses import dataclass
import math
import json
import random
import tempfile
from pathlib import Path

from buffer_heap import BufferPool, FileManager, HeapFile, registro
from arvore_b.bplustree import BPlusTree
from hash_externo import HashPrimario
from .sources import BPlusPrimarySource, HashPrimarySource

from .core import (MASK128, ExperimentSpec, JoinRequest,
                   PartitionHashJoinAdapter, measure_join, pair_token, write_csv)


SCENARIOS = ('small-small', 'small-large', 'large-large')
POLICIES = ('LRU', 'FIFO')
ORGANIZATIONS = ('heap-heap', 'bplus-heap', 'bplus-bplus',
                 'heap-hash', 'bplus-hash', 'heap-bplus', 'hash-heap',
                 'hash-bplus', 'hash-hash')
ADAPTERS = {'partition_hash_join': PartitionHashJoinAdapter}


@dataclass(frozen=True)
class MasterDetailData:
    master_rows: tuple[tuple[int, int, int], ...]
    detail_rows: tuple[tuple[int, int, int], ...]
    expected_summary: tuple[int, str]


@dataclass(frozen=True)
class ExperimentConfig:
    algorithm: str = 'partition_hash_join'
    organization: str = 'heap-heap'
    scenario: str = 'small-small'
    access_scenario: str = 'full_scan'
    seed: int = 42
    policy: str = 'LRU'
    buffer_pages: int = 32
    memory_pages: int = 16
    repetition: int = 1
    small_size: int = 248
    large_size: int = 3968
    options: dict | None = None


def generate_master_detail(r_size, s_size, seed):
    """Gera Aluno e Inscrição; toda FK referencia exatamente um aluno."""
    if r_size < 1 or s_size < 0:
        raise ValueError('r_size deve ser positivo e s_size não negativo')
    rng = random.Random(seed)
    masters = tuple((i, 100_000_000 + i, rng.randrange(100))
                    for i in range(r_size))
    details = tuple((i, rng.randrange(r_size), rng.randrange(1, 65))
                    for i in range(s_size))
    encoded_master = {row[0]: registro.encode(*row) for row in masters}
    checksum = 0
    for row in details:
        checksum = (checksum + pair_token(
            encoded_master[row[1]], registro.encode(*row))) & MASK128
    return MasterDetailData(
        masters, details, (len(details), f'{checksum:032x}'))


def scenario_sizes(scenario, small_size, large_size):
    if scenario == 'small-small':
        return small_size, small_size
    if scenario == 'small-large':
        return small_size, large_size
    if scenario == 'large-large':
        return large_size, large_size
    raise ValueError(f'cenário desconhecido: {scenario}')


def load_relation(pool, name, rows, organization, *, key):
    """Persiste uma relação completa antes de iniciar qualquer medição."""
    if organization == 'heap':
        source = HeapFile(pool, name + '.heap')
        for row in rows:
            source.insert(registro.encode(*row))
        return source
    if organization == 'bplus':
        fields = ('aluno_id', 'dre', 'faixa_cr') if key == 0 else (
            'inscricao_id', 'aluno_id', 'turma_id')
        tree = BPlusTree.create(name, pool, fields, fields[key],
                                unique=key == 0,
                                campo_desempate=None if key == 0 else fields[0])
        tree.bulk_load(rows)
        tree.flush()
        return BPlusPrimarySource(tree)
    if organization == 'hash':
        filename = name + '.hash'
        pool.fm.open(filename, 'data')
        buckets = max(1, math.ceil(len(rows) / 31))
        table = HashPrimario(pool, filename, pool.allocate, buckets=buckets,
                             campo=key, unique=key == 0)
        for row in rows:
            table.insert(registro.encode(*row))
        return HashPrimarySource(table)
    raise ValueError(f'organização desconhecida: {organization}')


def _access_paths(adapter, request, scenario, org_r, org_s):
    path = getattr(adapter, 'access_paths', None)
    if path is not None:
        return path(request, scenario)
    if scenario != 'full_scan':
        raise ValueError(f'{adapter.name} não declara caminho para {scenario}')
    def scan(org):
        return {'heap': 'scan', 'bplus': 'bplus_leaf_scan',
                'hash': 'hash_full_scan'}[org]
    return scan(org_r), scan(org_s)


def run_configurations(output, configurations, *, adapters=None, verbose=True):
    """Uma configuração por execução; carrega relações fora de measure_join."""
    registry = ADAPTERS if adapters is None else adapters
    results = []
    datasets = {}
    for config in configurations:
        if config.organization not in ORGANIZATIONS or config.policy not in POLICIES:
            raise ValueError('organização ou política desconhecida')
        if config.repetition < 1 or config.algorithm not in registry:
            raise ValueError('repetição ou algoritmo inválido')
        r_size, s_size = scenario_sizes(config.scenario, config.small_size,
                                        config.large_size)
        dataset_key = (r_size, s_size, config.seed)
        if dataset_key not in datasets:
            datasets[dataset_key] = generate_master_detail(*dataset_key)
        data = datasets[dataset_key]
        org_r, org_s = config.organization.split('-')
        factory = registry[config.algorithm]
        adapter = factory() if isinstance(factory, type) else factory
        with tempfile.TemporaryDirectory(prefix='cbd_join_') as directory:
            pool = BufferPool(FileManager(directory), config.buffer_pages,
                              config.policy)
            try:
                relation_r = load_relation(pool, 'aluno', data.master_rows,
                                           org_r, key=0)
                relation_s = load_relation(pool, 'inscricao', data.detail_rows,
                                           org_s, key=1)
                pool.flush()
                request = JoinRequest(relation_r, relation_s, 0, 1, pool,
                                      config.memory_pages, config.options or {})
                effective_r, effective_s = _access_paths(
                    adapter, request, config.access_scenario, org_r, org_s)
                prefix = 'phj' if config.algorithm == 'partition_hash_join' else config.algorithm
                old_id = (config.algorithm == 'partition_hash_join'
                          and config.organization == 'heap-heap'
                          and config.access_scenario == 'full_scan')
                experiment_id = (
                    f'{prefix}-{config.scenario}-{config.policy.lower()}-seed{config.seed}-rep{config.repetition}'
                    if old_id else
                    f'{prefix}-{config.scenario}-{config.organization}-{config.access_scenario}-'
                    f'{config.policy.lower()}-seed{config.seed}-mem{config.memory_pages}-rep{config.repetition}')
                spec = ExperimentSpec(
                    experiment_id, r_size, s_size, config.buffer_pages,
                    config.memory_pages, config.policy, config.seed,
                    config.repetition, relation_r.data_blocks, relation_s.data_blocks,
                    f'{org_r}_primary' if org_r != 'heap' else 'heap_scan',
                    f'{org_s}_primary' if org_s != 'heap' else 'heap_scan',
                    effective_r, effective_s, org_r, org_s,
                    config.access_scenario)
                result = measure_join(adapter, request, spec, data.expected_summary)
                results.append(result)
                if verbose:
                    print(f'{experiment_id}: {result.validation_status}; '
                          f'{result.elapsed_seconds:.6f}s; '
                          f'R={result.physical_reads}; W={result.physical_writes}; '
                          f'pares={result.result_count}')
            finally:
                pool.close()
    write_csv(output, results)
    return results


def run_initial_experiments(output, *, small_size=248, large_size=3968,
                            buffer_pages=32, memory_pages=16, seed=42,
                            repetitions=3, policies=POLICIES,
                            scenarios=SCENARIOS, max_depth=3, verbose=True,
                            organizations=('heap-heap',)):
    """API histórica da matriz PHJ; mantém o comando antigo."""
    if repetitions < 1:
        raise ValueError('repetitions deve ser positivo')
    configs = (ExperimentConfig(
        organization=organization, scenario=scenario, seed=seed,
        policy=policy, buffer_pages=buffer_pages, memory_pages=memory_pages,
        repetition=repetition, small_size=small_size, large_size=large_size,
        options={'max_depth': max_depth})
        for scenario in scenarios for organization in organizations
        for policy in policies for repetition in range(1, repetitions + 1))
    return run_configurations(output, configs, verbose=verbose)


def build_parser():
    parser = argparse.ArgumentParser(
        description='Executa a matriz inicial Heap File + Partition Hash Join.')
    parser.add_argument('--output', default='results/partition_hash_join_initial.csv')
    parser.add_argument('--small-size', type=int, default=248)
    parser.add_argument('--large-size', type=int, default=3968)
    parser.add_argument('--buffer-pages', type=int, default=32)
    parser.add_argument('--memory-pages', type=int, default=16)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--repetitions', type=int, default=3)
    parser.add_argument('--max-depth', type=int, default=3)
    parser.add_argument('--policies', nargs='+', choices=POLICIES, default=list(POLICIES))
    parser.add_argument('--scenarios', nargs='+', choices=SCENARIOS,
                        default=list(SCENARIOS))
    parser.add_argument('--organizations', nargs='+', choices=ORGANIZATIONS,
                        default=['heap-heap'],
                        help='organizações físicas de R e S (padrão: heap-heap)')
    parser.add_argument('--configurations', type=Path,
                        help='JSON com lista de configurações ExperimentConfig')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.configurations is not None:
        entries = json.loads(args.configurations.read_text(encoding='utf-8'))
        if not isinstance(entries, list):
            raise ValueError('configurations deve ser uma lista JSON')
        results = run_configurations(args.output,
                                     (ExperimentConfig(**item) for item in entries))
    else:
        results = run_initial_experiments(
            args.output,
            small_size=args.small_size,
            large_size=args.large_size,
            buffer_pages=args.buffer_pages,
            memory_pages=args.memory_pages,
            seed=args.seed,
            repetitions=args.repetitions,
            policies=tuple(args.policies),
            scenarios=tuple(args.scenarios),
            organizations=tuple(args.organizations),
            max_depth=args.max_depth,
        )
    failures = [r for r in results if r.validation_status != 'ok']
    print(f'CSV: {args.output}; execuções={len(results)}; falhas={len(failures)}')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
