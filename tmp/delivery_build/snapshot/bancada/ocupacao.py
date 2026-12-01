"""Inventário físico antes e depois de remoções e inserções determinísticas."""

import argparse
import csv
from contextlib import closing
import math
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory

from arvore_b.bplustree import BPlusTree
from buffer_heap import BufferPool, FileManager, HeapFile, SLOTS, registro
from hash_externo import HashPrimario, HashSecundario
from indice_bmais import BMaisSecundario
from indice_bmais.clustered import ClusteredSecondary
from selecoes import TabelaSelecao


ORGANIZATIONS = ('heap', 'hash_unique', 'hash_not_unique', 'bplus_unique',
                 'bplus_not_unique', 'hash_unique_clustered', 'bplus_unique_clustered')
CATEGORIES = ('cabecalho', 'dados', 'diretorio', 'overflow', 'folhas_indice',
              'internos_indice', 'buckets_indice', 'listas_rid', 'livres')


def inventory(pool, base, secondary, unique_index):
    def file(role, filename, **parts):
        total = pool.fm.nblocks(filename)
        assert sum(parts.values()) == total, (filename, parts, total)
        return dict(arquivo=filename, papel=role, blocos=total,
                    **{name: parts.get(name, 0) for name in CATEGORIES})

    def hash_file(table, role):
        stats = table.stats()
        buckets = stats['bucket_blocks']
        # O endereço 1 + chave % B dispensa páginas de diretório.
        return file(role, table.arquivo, cabecalho=1,
                    dados=buckets if role == 'primario' else 0,
                    buckets_indice=buckets if role != 'primario' else 0,
                    overflow=stats['overflow_blocks'])

    if isinstance(base, BPlusTree):
        yield file('primario', base.dat, cabecalho=1, dados=base.n_leaves,
                   livres=base.n_free_dat)
        yield file('indice_primario', base.idx, internos_indice=base.n_internal,
                   livres=base.n_free_idx)
    elif isinstance(base, HashPrimario):
        yield hash_file(base, 'primario')
    else:
        yield file('primario', base.arquivo, cabecalho=1, dados=base.data_blocks)
    if unique_index:
        yield hash_file(unique_index.indice, 'indice_secundario_hash')
    if secondary:
        stats = secondary.validate(check_records=True)
        yield file('indice_secundario_bplus', secondary.arquivo, cabecalho=1,
                   folhas_indice=stats['leaf_pages'], internos_indice=stats['internal_pages'],
                   listas_rid=stats['posting_pages'], livres=stats['free_pages'])
        if isinstance(secondary, ClusteredSecondary):
            yield file('copia_agrupada', secondary.tabela.arquivo,
                       cabecalho=1, dados=secondary.data_blocks)


def run_config(size, policy, organization):
    rng = random.Random(42)
    rows = [(i, 100000 + i, rng.randrange(100)) for i in range(size + size // 2)]
    original, additions = rows[:size], rows[size:]
    removed = original[:size // 4]
    final = original[size // 4:] + additions
    key = 2 if 'not_unique' in organization else 1
    unique = key == 1
    with TemporaryDirectory() as folder, BufferPool(FileManager(folder), 32, policy) as pool:
        secondary = unique_index = None
        if organization == 'heap':
            base = HeapFile(pool, 'aluno.heap')
            secondary = BMaisSecundario(pool, 'cr.bplus', base, campo=2)
            pool.fm.open('dre.hash', 'index')
            unique_index = HashSecundario(
                HashPrimario(pool, 'dre.hash', pool.allocate, buckets=math.ceil(size / SLOTS)),
                base, campo=1)
        elif organization.startswith('hash'):
            pool.fm.open('aluno.hash')
            base = HashPrimario(pool, 'aluno.hash', pool.allocate,
                                buckets=math.ceil(size / SLOTS), campo=key, unique=unique)
        else:
            columns = ('id', 'dre', 'cr')
            base = BPlusTree.create('aluno', pool, columns, columns[key], unique=unique,
                                    campo_desempate=None if unique else 'id')

        def add(row):
            if isinstance(base, BPlusTree):
                base.Insert(row)
                return None
            rid = base.insert(registro.encode(*row))
            if unique_index:
                unique_index.insert(row[1], rid)
                secondary.insert(row[2], rid)
            return rid

        if isinstance(base, BPlusTree):
            base.bulk_load(original)
            rids = []
        else:
            rids = [add(row) for row in original]

        for phase, expected in (('antes', original), ('depois', final)):
            if phase == 'depois':
                for i, row in enumerate(removed):
                    if isinstance(base, BPlusTree):
                        deleted = base.Delete(row[key], None if unique else row[0])
                    elif isinstance(base, HashPrimario):
                        deleted = base.delete(row[key], registro.encode(*row))
                    else:
                        deleted = unique_index.delete(row[1]) and secondary.delete(row[2], rids[i])
                        base.delete(rids[i])
                    if not deleted:
                        raise AssertionError(f'remoção não confirmada: {row}')
                for row in additions:
                    add(row)
            if isinstance(base, BPlusTree):
                base.flush()
                assert not base.verificar_invariantes()
            actual = (row if isinstance(base, BPlusTree) else registro.decode(row)
                      for page in base.scan_pages() for row in page)
            actual = sorted(actual)
            if organization.endswith('_clustered'):
                secondary = ClusteredSecondary(pool, f'cr-{phase}', campo=2, rows=actual)
            pool.flush()
            with closing(sqlite3.connect(':memory:')) as db:
                db.execute('create table aluno(id, dre, cr)')
                db.executemany('insert into aluno values (?,?,?)', expected)
                assert actual == list(db.execute('select * from aluno order by id'))
                if secondary:
                    table = TabelaSelecao(base, {2: secondary})
                    for op, limit in (('<', 1), ('<=', 50), ('>', 50), ('>=', 99)):
                        actual = sorted(registro.decode(raw) for raw in
                                        table.find_range(2, limit, op, 'secondary'))
                        assert actual == list(db.execute(
                            f'select * from aluno where cr {op} ? order by id', (limit,)))
                if unique_index:
                    for dre in (100000, expected[-1][1]):
                        assert [registro.decode(raw) for raw in unique_index.find(dre)] == list(
                            db.execute('select * from aluno where dre = ?', (dre,)))
            for counts in inventory(pool, base, secondary, unique_index):
                yield dict(n_inicial=size, politica=policy, organizacao=organization,
                           fase=phase, registros=len(expected), **counts)
            assert pool.pinned_count() == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path, required=True)
    args = parser.parse_args()
    rows = [row for size in (248, 3968) for policy in ('LRU', 'FIFO')
            for org in ORGANIZATIONS for row in run_config(size, policy, org)]
    with args.saida.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'{len(rows)} linhas por arquivo e fase. SQLite e reconciliacao de blocos OK.')


if __name__ == '__main__':
    main()
