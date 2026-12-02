"""Revalida a integração em série, preservando todas as campanhas anteriores.

Uso: python tests/revalidar_pos_merge.py --saida results/pos_merge_2026_12_01
O destino deve ser novo para evitar a substituição de evidências.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path, required=True)
    folder = parser.parse_args().saida.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    tracked = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode().split('\0')
    manifest = {
        'base_git': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip(),
        'python': sys.version,
        'execucao': 'sequencial; buffer frio conforme cada bancada; tempo informativo',
        'codigo_sha256_lf': {p: hashlib.sha256((ROOT / p).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
                             for p in tracked if p.endswith('.py') and (ROOT / p).is_file()},
        'comandos': [],
    }
    tasks = [
        ('suite', ['-m', 'tests.todas_suites']),
        ('selecoes', ['tests/bench_frente4.py', '--saida', str(folder / 'selecoes.csv')]),
        ('juncoes', ['-m', 'bancada.auditoria_juncoes', '--saida', str(folder / 'juncoes.csv')]),
        ('ocupacao', ['-m', 'bancada.ocupacao', '--saida', str(folder / 'ocupacao.csv')]),
        ('manutencao', ['tests/bench_manutencao.py', '--saida', str(folder / 'manutencao.csv')]),
    ]
    for name, args in tasks:
        print('Executando ' + name, flush=True)
        result = subprocess.run([sys.executable, *args], cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding='utf-8',
                                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        (folder / (name + '_execucao.txt')).write_text(
            'COMANDO: python ' + ' '.join(args) + '\n\n' + result.stdout +
            f'\nEXIT_CODE={result.returncode}\n', encoding='utf-8')
        manifest['comandos'].append({'nome': name, 'argumentos': args, 'exit_code': result.returncode})
        (folder / 'manifesto.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'{name}: EXIT_CODE={result.returncode}', flush=True)
        if result.returncode:
            raise SystemExit(result.returncode)
    print('REVALIDACAO_COMPLETA=OK', flush=True)


if __name__ == '__main__':
    main()
