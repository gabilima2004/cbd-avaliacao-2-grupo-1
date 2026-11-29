"""Regenera as figuras do relatório a partir dos CSVs auditados (Matplotlib)."""

import csv
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'docs' / 'figuras'


def read(name):
    with (ROOT / 'results' / name).open(encoding='utf-8', newline='') as file:
        return list(csv.DictReader(file))


def save(fig, name):
    OUTPUT.mkdir(exist_ok=True)
    fig.savefig(OUTPUT / name, dpi=180, bbox_inches='tight')
    plt.close(fig)


def main():
    plt.style.use('seaborn-v0_8-whitegrid')
    selections = read('auditoria_selecoes_completa.csv')
    configurations = [('Heap: varredura', 'heap', 'scan'),
                      ('Heap: B+ secundária', 'heap', 'secondary'),
                      ('B+: caminho primário', 'bplus_not_unique', 'primary'),
                      ('Hash + B+ agrupada', 'hash_unique_clustered', 'secondary')]
    fig, ax = plt.subplots(figsize=(8, 4))
    for i, (label, org, path) in enumerate(configurations):
        values = [mean(int(r['leituras_fisicas']) for r in selections
                       if (r['n'], r['politica'], r['organizacao'], r['consulta'],
                           r['acesso_solicitado']) == ('3968', 'LRU', org, query, path))
                  for query in ('faixa_cr_lt_1', 'faixa_cr_lt_50')]
        bars = ax.bar([i - .18, i + .18], values, width=.34, color=['#126782', '#e07a33'])
        ax.bar_label(bars, padding=3, fmt='%.0f')
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color='#126782', label='CR < 1'), Patch(color='#e07a33', label='CR < 50')])
    ax.set_xticks(range(4), [c[0] for c in configurations], rotation=10)
    ax.set(ylabel='Leituras físicas (blocos)', title='Faixas em 3.968 registros • LRU, buffer frio',
           ylim=(0, 1780))
    save(fig, 'selecoes_faixa.png')

    joins = read('auditoria_juncoes.csv')
    operators = [('block_nested_loop_join', 'Nested-loop'), ('sort_merge_join', 'Sort-merge'),
                 ('partition_hash_join', 'Partition hash')]
    fig, axs = plt.subplots(1, 2, figsize=(9, 4), sharey=True, layout='constrained')
    for ax, org in zip(axs, ('heap', 'bplus')):
        for i, (algorithm, _) in enumerate(operators):
            rows = [r for r in joins if
                    (r['algorithm'], r['r_size'], r['s_size'], r['replacement_policy'],
                     r['physical_organization_r'], r['physical_organization_s'], r['access_scenario'])
                    == (algorithm, '3968', '3968', 'LRU', org, org, 'full_scan')]
            bars = ax.bar([i - .18, i + .18],
                          [mean(int(r[k]) for r in rows) for k in ('theoretical_base_io', 'measured_io')],
                          width=.34, color=['#677a8a', '#126782'])
            ax.bar_label(bars, padding=3, fmt='%.0f', fontsize=8)
        ax.set_xticks(range(3), [name for _, name in operators], rotation=12)
        ax.set_title(f'{org.upper()} × {org.upper()}')
        ax.set_ylim(bottom=0)
        ax.margins(y=.12)
    axs[0].set_ylabel('Transferências (leituras + gravações)')
    axs[1].legend(handles=[Patch(color='#677a8a', label='Estimado'), Patch(color='#126782', label='Medido')])
    fig.suptitle('Junção 3.968 × 3.968 • LRU, 16 páginas de trabalho')
    save(fig, 'juncoes_custo.png')

    occupancy = read('auditoria_ocupacao.csv')
    configs = [('heap', 'Heap + índices'), ('hash_unique', 'Hash UNIQUE'),
               ('hash_not_unique', 'Hash NOT UNIQUE'), ('bplus_unique', 'B+ UNIQUE'),
               ('bplus_not_unique', 'B+ NOT UNIQUE'), ('hash_unique_clustered', 'Hash + cópia'),
               ('bplus_unique_clustered', 'B+ + cópia')]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    for i, (org, _) in enumerate(configs):
        values = [sum(int(r['blocos']) for r in occupancy if
                      (r['n_inicial'], r['politica'], r['organizacao'], r['fase'])
                      == ('3968', 'LRU', org, phase)) for phase in ('antes', 'depois')]
        bars = ax.barh([i - .17, i + .17], values, height=.32, color=['#677a8a', '#126782'])
        ax.bar_label(bars, padding=3, fontsize=8)
    ax.set_yticks(range(len(configs)), [label for _, label in configs])
    ax.invert_yaxis()
    ax.set(xlabel='Blocos alocados (4 KiB)', title='Ocupação total • 3.968 → 4.960 registros',
           xlim=(0, 565))
    ax.legend(handles=[Patch(color='#677a8a', label='Antes'), Patch(color='#126782', label='Depois')])
    save(fig, 'ocupacao_manutencao.png')


if __name__ == '__main__':
    main()
