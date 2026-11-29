"""Registra ocupação antes/depois de manutenção (§6.1), sem medir desempenho."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import random
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bancada.phj import load_relation
from buffer_heap import BufferPool, FileManager, registro
from selecoes import construir_indice_bmais, HashComRID


ORGANIZATIONS = ('heap', 'bplus_unique', 'bplus_not_unique',
                 'hash_unique', 'hash_not_unique')


def run_case(n, policy, organization):
    rng = random.Random(42)
    rows = [(i, rng.randrange(17), i % 100) for i in range(n)]
    victims = {i for i in range(0, n, 2)}
    fresh = [(n + i, rng.randrange(17), i % 100) for i in range(len(victims))]
    key = 0 if organization.endswith('_unique') and not organization.endswith('not_unique') else 1
    kind = organization.split('_')[0]
    with tempfile.TemporaryDirectory() as directory, BufferPool(FileManager(directory), 32, policy) as pool:
        def discard(name):
            pool.evict_file(name, flush=False)
            pool.fm.remove(name)

        def create(name, data):
            source = load_relation(pool, name, data, kind, key=key)
            return source, construir_indice_bmais(source, name + '.secondary.bplus', 1)

        source, index = create('carga', rows)
        result = []
        for phase in ('carga', 'exclusao_metade', 'reinsercao_metade'):
            if phase != 'carga':
                live = ([row for row in rows if row[0] not in victims]
                        if phase == 'exclusao_metade' else
                        [row for row in rows if row[0] not in victims] + fresh)
                old_index = index.arquivo
                if phase == 'exclusao_metade':
                    for rid, raw in list(source.scan_rids()):
                        row = registro.decode(raw)
                        if row[0] in victims:
                            removed = (source.tree.Delete(row[key], None if key == 0 else row[0])
                                       if hasattr(source, 'tree') else
                                       source.tabela.delete(row[key], raw)
                                       if isinstance(source, HashComRID) else source.delete(rid))
                            if removed is False:
                                raise AssertionError('registro não foi excluído')
                else:
                    for row in fresh:
                        if hasattr(source, 'tree'):
                            source.tree.Insert(row)
                        else:
                            source.insert(registro.encode(*row))
                index = construir_indice_bmais(source, phase + '.secondary.bplus', 1)
                discard(old_index)
            else:
                live = rows
            if hasattr(source, 'tree'):
                source.tree.flush()
                if source.tree.verificar_invariantes():
                    raise AssertionError('invariantes da B+ primária')
            pool.flush()
            with sqlite3.connect(':memory:') as db:
                db.execute('create table t(a,b,c)')
                db.executemany('insert into t values(?,?,?)', live)
                actual = Counter(registro.decode(raw) for page in source.scan_pages() for raw in page)
                if actual != Counter(db.execute('select * from t')):
                    raise AssertionError('manutenção difere do SQLite')
            audit = index.validate(check_records=True)
            if audit['records'] != len(live) or pool.pinned_count():
                raise AssertionError('índice ou pins após manutenção')
            names = (*getattr(source, 'arquivos_base', (source.arquivo,)), index.arquivo)
            blocks = {name: pool.fm.nblocks(name) for name in names}
            result.append(dict(n_inicial=n, politica=policy, organizacao=organization,
                               fase=phase, registros=len(live), blocos_totais=sum(blocks.values()),
                               blocos_por_arquivo=json.dumps(blocks, separators=(',', ':')),
                               secundario_blocos=audit['total_blocks'],
                               secundario_livres=audit['free_pages'], sqlite='ok', pins=0,
                               estrategia='mutacao_primario_e_reconstrucao_secundario'))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path,
                        default=Path('results/validacao_ultima_execucao/manutencao.csv'))
    args = parser.parse_args()
    rows = [row for n in (248, 3968) for policy in ('LRU', 'FIFO')
            for organization in ORGANIZATIONS for row in run_case(n, policy, organization)]
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    with args.saida.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print('MANUTENCAO=20; ESTADOS=60; OCUPACAO_ANTES_DEPOIS=OK; SQLITE=OK; PINS=0')


if __name__ == '__main__':
    main()
