"""Frente 5: nested-loop em blocos e sort-merge com o buffer e o heap reais.

Base do plano: Aluno(aluno_id, dre, faixa_cr) e Inscricao(inscricao_id, aluno_id,
turma_id), semente 42, 248 (8 blocos) e 3.968 registros (128 blocos).
Junção Aluno.aluno_id (campo 0) = Inscricao.aluno_id (campo 1).
Buffer de 32 páginas, 16 de trabalho, buffer frio e contadores zerados.

Uso: python tests/bench_frente5.py [LRU|FIFO]
"""
import os
import random
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from buffer_heap import BufferPool, FileManager, HeapFile, registro  # noqa: E402
from juncoes import NestedLoopBlocos, SortMerge  # noqa: E402

PEQ, GRA = 248, 3968
PARES = {'pequena-pequena': (PEQ, PEQ), 'pequena-grande': (PEQ, GRA),
         'grande-grande': (GRA, GRA)}


def gera(n_aluno, n_insc, seed=42):
    rnd = random.Random(seed)
    alunos = [(i, 100000 + i, rnd.randrange(100)) for i in range(n_aluno)]
    insc = [(i, rnd.randrange(n_aluno), rnd.randrange(1, 65)) for i in range(n_insc)]
    return alunos, insc


def referencia(alunos, insc):
    db = sqlite3.connect(':memory:')
    db.execute('create table a(x, y, z)')
    db.execute('create table i(x, y, z)')
    db.executemany('insert into a values (?,?,?)', alunos)
    db.executemany('insert into i values (?,?,?)', insc)
    rows = db.execute('select a.x, a.y, a.z, i.x, i.y, i.z from a join i on a.x = i.y').fetchall()
    db.close()
    return sorted(rows)


def roda(algoritmo, par, politica='LRU'):
    alunos, insc = gera(*PARES[par])
    esperado = referencia(alunos, insc)
    with tempfile.TemporaryDirectory() as d:
        pool = BufferPool(FileManager(d), 32, politica)
        try:
            a, i = HeapFile(pool, 'aluno'), HeapFile(pool, 'inscricao')
            for r in alunos:
                a.insert(registro.encode(*r))
            for r in insc:
                i.insert(registro.encode(*r))
            pool.drop_all()
            pool.reset_stats()
            op = algoritmo(pool, 16)
            obtido = sorted(registro.decode(e) + registro.decode(r)
                            for e, r in op.join(a, i, (0, 1)))
            pool.flush()
            s = pool.stats()
            return {'par': par, 'algoritmo': op.nome, 'politica': politica,
                    'ok': obtido == esperado, 'pares': len(obtido),
                    'leituras': s['physical_reads'], 'gravacoes': s['physical_writes'],
                    'requisicoes': s['requests'], 'teorico': op.stats['custo_teorico'],
                    'fixadas': pool.pinned_count(), 'extra': op.stats,
                    'acesso': op.last_access}
        finally:
            pool.close()


def main():
    politica = sys.argv[1] if len(sys.argv) > 1 else 'LRU'
    falhas = 0
    for alg in (NestedLoopBlocos, SortMerge):
        for par in PARES:
            r = roda(alg, par, politica)
            falhas += not r['ok']
            print(f"{r['algoritmo']:<20} {r['par']:<16} {politica} ok={r['ok']} "
                  f"pares={r['pares']} L={r['leituras']} G={r['gravacoes']} "
                  f"req={r['requisicoes']} teorico={r['teorico']} fixadas={r['fixadas']}")
            print(f"    {r['extra']} acesso={r['acesso']}")
    print('FALHAS', falhas)
    return 1 if falhas else 0


if __name__ == '__main__':
    raise SystemExit(main())
