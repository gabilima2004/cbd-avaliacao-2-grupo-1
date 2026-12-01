"""Estresse: código bruto da IA (v1) x código revisado (v2), mesmos dados.

Uso (na raiz):  python docs/ia/frente5/compara_v1_v2.py
Base do plano (semente 42), buffer de 32 páginas LRU, buffer frio, 16 e 4 páginas
de trabalho. Conta E/S depois do flush final (inclui páginas sujas pendentes).
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from casos_falhos.casos import RAIZ, base, carrega  # noqa: E402

from buffer_heap import BufferPool, FileManager, HeapFile, registro  # noqa: E402

V1 = carrega(os.path.join(RAIZ, 'docs', 'ia', 'frente5', 'codigo_bruto_v1'), 'juncoes_v1')
V1_SM, V1_BNL = V1.SortMerge, V1.NestedLoopBlocos
V2 = carrega(RAIZ, 'juncoes_v2')
PARES = (('pequena-pequena', 248, 248), ('pequena-grande', 248, 3968),
         ('grande-grande', 3968, 3968))


def mede(cls, n_a, n_i, m):
    alunos, insc = base(n_a, n_i)
    with tempfile.TemporaryDirectory() as d:
        pool = BufferPool(FileManager(d), 32, 'LRU')
        try:
            a, i = HeapFile(pool, 'aluno'), HeapFile(pool, 'inscricao')
            for r in alunos:
                a.insert(registro.encode(*r))
            for r in insc:
                i.insert(registro.encode(*r))
            pool.drop_all()
            pool.reset_stats()
            t = time.perf_counter()
            n = sum(1 for _ in cls(pool, m).join(a, i, (0, 1)))
            pool.flush()
            t = time.perf_counter() - t
            s = pool.stats()
            return n, s['physical_reads'], s['physical_writes'], s['requests'], t
        finally:
            pool.close()


def main():
    print(f"{'algoritmo':<12}{'par':<17}{'M':>3} | {'v1 L+G':>12}{'v1 req':>8}{'v1 s':>7} | "
          f"{'v2 L+G':>12}{'v2 req':>8}{'v2 s':>7} | pares")
    for nome, c1, c2 in (('sort-merge', V1_SM, V2.SortMerge),
                         ('nested-loop', V1_BNL, V2.NestedLoopBlocos)):
        for par, n_a, n_i in PARES:
            for m in (16, 4):
                n1, l1, g1, r1, t1 = mede(c1, n_a, n_i, m)
                n2, l2, g2, r2, t2 = mede(c2, n_a, n_i, m)
                assert n1 == n2, (n1, n2)
                print(f'{nome:<12}{par:<17}{m:>3} | {f"{l1}+{g1}":>12}{r1:>8}{t1:>7.3f} | '
                      f'{f"{l2}+{g2}":>12}{r2:>8}{t2:>7.3f} | {n2}')


if __name__ == '__main__':
    main()
