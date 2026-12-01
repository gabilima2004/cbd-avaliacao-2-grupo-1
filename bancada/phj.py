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
from hash_externo import HashPrimario, HashSecundario
from indice_bmais import BMaisSecundario
from indice_bmais.clustered import ClusteredSecondary
from selecoes import construir_indice_bmais
from .sources import (BPlusPrimarySource, HashPrimarySource,
                      SecondaryBPlusSource, SecondaryHeapSource)

from .core import (MASK128, ExperimentSpec, JoinRequest,
                   PartitionHashJoinAdapter, measure_join, pair_token, write_csv)
from .frente5 import BlockNestedLoopJoinAdapter, SortMergeJoinAdapter


SCENARIOS = ('small-small', 'small-large', 'large-large')
POLICIES = ('LRU', 'FIFO')
SECONDARY_PATH = {'none': '', 'hash_unique': '+hash_secondary_unique',
                  'bplus_nonunique': '+bplus_secondary_nonunique',
                  'bplus_clustering': '+bplus_secondary_clustering'}
ORGANIZATIONS = ('heap-heap', 'bplus-heap', 'bplus-bplus',
                 'heap-hash', 'bplus-hash', 'heap-bplus', 'hash-heap',
                 'hash-bplus', 'hash-hash')
ADAPTERS = {
    PartitionHashJoinAdapter.name: PartitionHashJoinAdapter,
    BlockNestedLoopJoinAdapter.name: BlockNestedLoopJoinAdapter,
    SortMergeJoinAdapter.name: SortMergeJoinAdapter,
}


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
    secondary_r: str = 'none'
    secondary_s: str = 'none'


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


def load_relation(pool, name, rows, organization, *, key, secondary='none'):
    """Persiste uma relação completa antes de iniciar qualquer medição."""
    clustering = secondary == 'bplus_clustering' and organization in ('bplus', 'hash') and key == 1
    nonunique = secondary == 'bplus_nonunique' and key == 1
    if secondary not in ('none', 'hash_unique', 'bplus_nonunique', 'bplus_clustering'):
        raise ValueError('índice secundário desconhecido')
    if (secondary == 'hash_unique' and (organization, key) != ('heap', 0)) or (
            secondary == 'bplus_clustering' and not clustering) or (
            secondary == 'bplus_nonunique' and not nonunique):
        raise NotImplementedError(
            'índice secundário para campo repetido ou clustering ainda indisponível')
    if organization == 'heap':
        source = HeapFile(pool, name + '.heap')
        index = None
        if secondary == 'hash_unique':
            filename = name + '.secondary.hash'
            pool.fm.open(filename, 'index')
            table = HashPrimario(pool, filename, pool.allocate,
                                 buckets=max(1, math.ceil(len(rows) / 31)),
                                 campo=0, unique=True)
            index = HashSecundario(table, source, campo=key)
        elif secondary == 'bplus_nonunique':
            index = BMaisSecundario(pool, name + '.secondary.bplus', source, campo=key)
        for row in rows:
            rid = source.insert(registro.encode(*row))
            if index is not None:
                index.insert(row[key], rid)
        return SecondaryHeapSource(source, index) if index is not None else source
    # No cenário clustering a FK é secundária e a primária usa a PK.
    primary_key = 0 if clustering else key
    if organization == 'bplus':
        fields = ('aluno_id', 'dre', 'faixa_cr') if key == 0 else (
            'inscricao_id', 'aluno_id', 'turma_id')
        tree = BPlusTree.create(name, pool, fields, fields[primary_key],
                                unique=primary_key == 0,
                                campo_desempate=None if primary_key == 0 else fields[0])
        tree.bulk_load(rows)
        tree.flush()
        source = BPlusPrimarySource(tree)
    elif organization == 'hash':
        filename = name + '.hash'
        pool.fm.open(filename, 'data')
        buckets = max(1, math.ceil(len(rows) / 31))
        table = HashPrimario(pool, filename, pool.allocate, buckets=buckets,
                             campo=primary_key, unique=primary_key == 0)
        for row in rows:
            table.insert(registro.encode(*row))
        source = HashPrimarySource(table)
    else:
        raise ValueError(f'organização desconhecida: {organization}')
    if clustering:
        clustered = ClusteredSecondary(pool, name + '.secondary', campo=key, rows=rows)
        clustered.primary = source
        return clustered
    if nonunique:
        index = construir_indice_bmais(source, name + '.secondary.bplus', key)
        return SecondaryBPlusSource(source, index, key)
    return source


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


def run_configurations(output, configurations, *, adapters=None, verbose=True,
                       oracle=None):
    """Uma configuração por execução; carrega relações fora de measure_join."""
    registry = ADAPTERS if adapters is None else adapters
    results = []
    datasets = {}
    for config in configurations:
        if config.organization not in ORGANIZATIONS or config.policy not in POLICIES:
            raise ValueError('organização ou política desconhecida')
        if config.repetition < 1 or config.algorithm not in registry:
            raise ValueError('repetição ou algoritmo inválido')
        org_r, org_s = config.organization.split('-')
        if config.access_scenario == 'primary_secondary':
            if not ((org_r != 'heap' and config.secondary_s != 'none') or
                    (org_s != 'heap' and config.secondary_s != 'bplus_clustering'
                     and config.secondary_r != 'none')):
                raise ValueError('primary_secondary exige primário de um lado e secundário do outro')
        if config.access_scenario == 'secondary_secondary' and (
                config.secondary_r == 'none' or config.secondary_s == 'none'):
            raise ValueError('secondary_secondary exige dois índices secundários')
        r_size, s_size = scenario_sizes(config.scenario, config.small_size,
                                        config.large_size)
        dataset_key = (r_size, s_size, config.seed)
        if dataset_key not in datasets:
            datasets[dataset_key] = generate_master_detail(*dataset_key)
        data = datasets[dataset_key]
        factory = registry[config.algorithm]
        adapter = factory() if isinstance(factory, type) else factory
        with tempfile.TemporaryDirectory(prefix='cbd_join_') as directory:
            pool = BufferPool(FileManager(directory), config.buffer_pages,
                              config.policy)
            try:
                relation_r = load_relation(pool, 'aluno', data.master_rows,
                                           org_r, key=0, secondary=config.secondary_r)
                relation_s = load_relation(pool, 'inscricao', data.detail_rows,
                                           org_s, key=1, secondary=config.secondary_s)
                pool.flush()
                request = JoinRequest(relation_r, relation_s, 0, 1, pool,
                                      config.memory_pages, config.options or {})
                effective_r, effective_s = _access_paths(
                    adapter, request, config.access_scenario, org_r, org_s)
                prefix = 'phj' if config.algorithm == 'partition_hash_join' else config.algorithm
                old_id = (config.algorithm == 'partition_hash_join'
                          and config.organization == 'heap-heap'
                          and config.secondary_r == config.secondary_s == 'none'
                          and config.access_scenario == 'full_scan')
                experiment_id = (
                    f'{prefix}-{config.scenario}-{config.policy.lower()}-seed{config.seed}-rep{config.repetition}'
                    if old_id else
                    f'{prefix}-{config.scenario}-{config.organization}-{config.access_scenario}-'
                    f'idx{config.secondary_r}-{config.secondary_s}-'
                    f'{config.policy.lower()}-seed{config.seed}-mem{config.memory_pages}-rep{config.repetition}')
                spec = ExperimentSpec(
                    experiment_id, r_size, s_size, config.buffer_pages,
                    config.memory_pages, config.policy, config.seed,
                    config.repetition, relation_r.data_blocks, relation_s.data_blocks,
                    (f'{org_r}_primary' if org_r != 'heap' else 'heap_scan') +
                    SECONDARY_PATH[config.secondary_r],
                    ('primary_other_field' if config.secondary_s == 'bplus_clustering' else
                     f'{org_s}_primary' if org_s != 'heap' else 'heap_scan') +
                    SECONDARY_PATH[config.secondary_s],
                    effective_r, effective_s, org_r, org_s,
                    config.access_scenario)
                # Uma validação externa opcional roda antes da medição; a
                # própria measure_join sempre reinicia buffer e contadores.
                expected = oracle(request, data) if oracle else data.expected_summary
                result = measure_join(adapter, request, spec, expected)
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
