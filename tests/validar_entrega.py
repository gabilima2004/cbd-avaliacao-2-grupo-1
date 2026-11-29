"""Executa suítes, estresses e campanhas sem sobrescrever resultados históricos.

python tests/validar_entrega.py --saida results/validacao_ultima_execucao
O tempo é informativo; a estabilidade exigida se refere aos contadores de E/S.
"""
import argparse
import csv
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def execute(folder, name, args):
    result = subprocess.run(
        [sys.executable, *map(str, args)], cwd=ROOT, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, encoding='utf-8',
        env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
    text = 'COMANDO: python ' + ' '.join(map(str, args)) + '\n\n'
    text += result.stdout + f'\nEXIT_CODE={result.returncode}\n'
    (folder / (name + '.txt')).write_text(text, encoding='utf-8')
    if result.returncode:
        print(text, end='', flush=True)
        raise SystemExit(result.returncode)
    marker = {'bplus_sondas': 'Resumo: 13/13 verificacoes OK',
              'joins_heap_lru': 'FALHAS 0', 'joins_heap_fifo': 'FALHAS 0',
              'ocupacao_manutencao': 'OCUPACAO_ANTES_DEPOIS=OK'}.get(name)
    if marker and marker not in result.stdout:
        raise SystemExit(f'{name}: saída não confirmou {marker}; confira o log')
    print(f'{name}: OK; EXIT_CODE=0', flush=True)


def run_internal(name, folder):
    """Os scripts antigos têm saídas fixas; redirecionamos só essas variáveis."""
    if name == 'estresse-bplus':
        from arvore_b.tests import estresse
        estresse.PASTA_SAIDA = str(folder)
        estresse.main()
        with (folder / 'estresse_fase4.csv').open(encoding='utf-8', newline='') as stream:
            rows = list(csv.DictReader(stream))
        checked = [r for r in rows if r['versao'] == 'novo']
        if not checked or any(
                r['resultado_correto'] != 'True' or any(int(r[k]) for k in (
                    'registros_fantasmas', 'violacoes_finais', 'checagens_com_violacao',
                    'falhas_inesperadas', 'pins_presos')) for r in checked):
            raise AssertionError('versão atual da B+ falhou no estresse comparativo')
        print(f'BPLUS_ATUAL=OK; CENARIOS={len(checked)}; BRUTO_HISTORICO_PRESERVADO')
    elif name == 'medicoes-bplus':
        from arvore_b import medicoes
        medicoes.SAIDA = str(folder / 'selecoes_frente2.csv')
        medicoes.main()
    else:
        raise ValueError('script interno desconhecido')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path, default=Path('results/validacao_ultima_execucao'))
    parser.add_argument('--parte', choices=('todos', 'core', 'auxiliares', 'legadas'), default='todos')
    parser.add_argument('--interno', choices=('estresse-bplus', 'medicoes-bplus'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    folder = args.saida.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if args.interno:
        run_internal(args.interno, folder)
        return
    tasks = []
    if args.parte in ('todos', 'core'):
        tasks.extend([
            ('testes_completos', ['-m', 'tests.todas_suites']),
            ('selecoes_execucao', ['tests/bench_frente4.py', '--saida', folder / 'selecoes.csv']),
            ('joins_execucao', ['tests/bench_integracao_frente4.py', '--saida', folder / 'joins.csv']),
        ])
    if args.parte in ('todos', 'auxiliares'):
        tasks.extend([
            ('heap_estresse', ['tests/bench_frente1.py']),
            ('lru_fifo', ['tests/bench_lru_fifo.py', folder / 'lru_fifo.csv']),
            ('joins_heap_lru', ['tests/bench_frente5.py', 'LRU']),
            ('joins_heap_fifo', ['tests/bench_frente5.py', 'FIFO']),
            ('bplus_estresse', ['tests/validar_entrega.py', '--interno', 'estresse-bplus',
                                '--saida', folder]),
            ('bplus_medicoes', ['tests/validar_entrega.py', '--interno', 'medicoes-bplus',
                                '--saida', folder]),
            ('bplus_sondas', ['verifica_fase3.py']),
            ('ocupacao_manutencao', ['tests/bench_manutencao.py',
                                    '--saida', folder / 'manutencao.csv']),
        ])
    if args.parte in ('todos', 'legadas'):
        tasks.extend([
            ('campanha_phj', ['-m', 'bancada.campaign', '--output', folder / 'phj.csv',
                             '--summary', folder / 'phj_resumo.csv',
                             '--report', folder / 'phj_relatorio.md',
                             '--configs', folder / 'phj_configs.json']),
            ('campanha_frente5', ['-m', 'bancada.campaign_frente5',
                                 '--output', folder / 'frente5.csv',
                                 '--metrics', folder / 'frente5_metricas.csv',
                                 '--summary', folder / 'frente5_resumo.csv',
                                 '--configs', folder / 'frente5_configs.json']),
        ])
    for name, command in tasks:
        execute(folder, name, command)
    print(f'VALIDACAO_CONCLUIDA=OK; GRUPO={args.parte}; COMANDOS={len(tasks)}; SAIDA={folder}')


if __name__ == '__main__':
    main()
