"""Verifica os hashes da integração preservada, sem reexecutar ou alterar testes."""
import hashlib
import json
import argparse
from pathlib import Path


def sha256(path, normalizar=False):
    data = path.read_bytes()
    if normalizar:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifesto', type=Path)
    args = parser.parse_args()
    manifest_path = args.manifesto or root / 'docs/ia/frente4/manifesto.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    evidence = root if manifest.get('evidencias_base') == 'repositorio' else manifest_path.parent
    checked = 0
    for section in ('codigo_sha256_lf', 'documentacao_sha256_lf'):
        for relative, expected in manifest[section].items():
            if sha256(root / relative, True) != expected:
                raise SystemExit(f'CONTEUDO_DIFERENTE: {relative}')
            checked += 1
    for relative, expected in manifest['evidencias_sha256_bytes'].items():
        if sha256(evidence / relative) != expected:
            raise SystemExit(f'EVIDENCIA_DIFERENTE: {relative}')
        checked += 1
    initial = root / 'docs/ia/frente4/codigo_bruto_v1'
    for line in (initial / 'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
        expected, relative = line.split('  ', 1)
        if sha256(initial / relative) != expected:
            raise SystemExit(f'CODIGO_BRUTO_ALTERADO: {relative}')
        checked += 1
    print(f'HASHES=OK; ARQUIVOS_VERIFICADOS={checked}; CODIGO_BRUTO_ORIGINAL=OK')


if __name__ == '__main__':
    main()
