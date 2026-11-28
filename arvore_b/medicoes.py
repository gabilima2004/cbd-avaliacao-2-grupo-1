"""
medicoes.py -- Fase 5: medicoes das selecoes sobre a Arvore B+ primaria.

Rodar na raiz do repositorio:
    python -m arvore_b.medicoes

Gera arvore_b/resultados/selecoes_frente2.csv com, para cada configuracao:
  configuracao (tabela, organizacao, politica, buffer), variante, operacao,
  acesso efetivo, leituras/gravacoes fisicas, requisicoes, acertos, taxa de
  acerto, blocos (folhas, internos, total), custo estimado (formula) e medido.

Metodologia (plano do grupo):
  * base carregada FORA da medicao (bulk loading, fill = 100%);
  * cada consulta comeca com buffer vazio e contadores zerados;
  * >= 3 repeticoes, ate a variacao das leituras ficar abaixo de 5%;
  * mesmos dados em todas as configuracoes; varia-se um fator por vez.

Organizacoes usadas (uma B+ por campo de ordenacao):
  B+ por aluno_id (UNIQUE) | B+ por dre (UNIQUE) | B+ por faixa_cr (NOT UNIQUE)
Acesso "scan" = campo do predicado nao e o de ordenacao (sem indice).
O acesso "secondary" e da Frente 4 e nao e medido aqui.
"""
import os as _os
import sys as _sys

_RAIZ = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), ".."))
if _RAIZ not in _sys.path:
    _sys.path.insert(0, _RAIZ)

import csv
import math
import random
import statistics
import tempfile
import time

from buffer_heap.files import FileManager
from buffer_heap.buffer import BufferPool
from arvore_b.bplustree import BPlusTree

AQUI = _os.path.dirname(_os.path.abspath(__file__))
SAIDA = _os.path.join(AQUI, "resultados", "selecoes_frente2.csv")
BUFFER_PAGINAS = 32
TAMANHOS = (("pequena", 248), ("grande", 3968))
POLITICAS = ("LRU", "FIFO")
N_PONTUAIS = 100           # dre = valor: media sobre 100 valores (semente 42)
N_SEQUENCIA = 1000         # carga "quente": 1000 buscas seguidas sem esvaziar o buffer
BFR = 31
CAMPOS = ["aluno_id", "dre", "faixa_cr"]


def gerar_alunos(n, seed=42):
    """Aluno(aluno_id, dre, faixa_cr): dre unico, faixa_cr de 0 a 99 (semente 42)."""
    rnd = random.Random(seed)
    dres = rnd.sample(range(100000, 999999), n)
    return [(i, dres[i - 1], rnd.randint(0, 99)) for i in range(1, n + 1)]


def construir(buf, tamanho, alunos):
    """Carrega as tres organizacoes (fora da medicao)."""
    arv = {
        "aluno_id": BPlusTree.create("%s_por_id" % tamanho, buf, CAMPOS, "aluno_id", True,
                                     campos_unicos=["dre"]),
        "dre": BPlusTree.create("%s_por_dre" % tamanho, buf, CAMPOS, "dre", True,
                                campos_unicos=["aluno_id"]),
        "faixa_cr": BPlusTree.create("%s_por_cr" % tamanho, buf, CAMPOS, "faixa_cr", False,
                                     "aluno_id", campos_unicos=["aluno_id", "dre"]),
    }
    for t in arv.values():
        t.bulk_load(alunos)
        t.flush()
    return arv


def medir_uma(buf, consultas):
    """Executa as consultas, cada uma com buffer frio; devolve a soma dos contadores."""
    tot = dict(requests=0, hits=0, misses=0, reads=0, reads_data=0, reads_index=0,
               writes=0, resposta=0, tempo=0.0)
    acesso = None
    for t, fazer in consultas:
        buf.drop_all()
        buf.reset_stats()
        t0 = time.perf_counter()
        n = sum(1 for _ in fazer())
        tot["tempo"] += time.perf_counter() - t0
        s = buf.stats()
        acesso = t.ultimo_acesso
        tot["requests"] += s["requests"]
        tot["hits"] += s["hits"]
        tot["misses"] += s["misses"]
        tot["reads"] += s["physical_reads"]
        tot["reads_data"] += s["reads_by_kind"].get("data", 0)
        tot["reads_index"] += s["reads_by_kind"].get("index", 0)
        tot["writes"] += s["physical_writes"]
        tot["resposta"] += n
    return tot, acesso


def medir_sequencia(buf, t, fazer_lista):
    """Carga quente: buffer esvaziado UMA vez, consultas seguidas."""
    buf.drop_all()
    buf.reset_stats()
    t0 = time.perf_counter()
    n = 0
    for fazer in fazer_lista:
        n += sum(1 for _ in fazer())
    dt = time.perf_counter() - t0
    s = buf.stats()
    return dict(requests=s["requests"], hits=s["hits"], misses=s["misses"],
                reads=s["physical_reads"], reads_data=s["reads_by_kind"].get("data", 0),
                reads_index=s["reads_by_kind"].get("index", 0), writes=s["physical_writes"],
                resposta=n, tempo=dt), t.ultimo_acesso


def repetir(func, minimo=3, maximo=10, limite_cv=5.0):
    """Repete ate >= 'minimo' vezes e coeficiente de variacao das leituras < 5%."""
    res = []
    while True:
        res.append(func())
        leituras = [r[0]["reads"] for r in res]
        media = statistics.mean(leituras)
        cv = 100 * statistics.pstdev(leituras) / media if media else 0.0
        if len(res) >= minimo and (cv < limite_cv or len(res) >= maximo):
            break
    tempos = [r[0]["tempo"] for r in res]
    base, acesso = res[-1]
    return base, acesso, len(res), cv, statistics.median(tempos)


def main():
    linhas = []
    print("Medicoes da Frente 2 (selecoes sobre a B+ primaria)", flush=True)
    for nome_tam, n in TAMANHOS:
        alunos = gerar_alunos(n)
        rnd = random.Random(42)
        dres = [a[1] for a in rnd.sample(alunos, N_PONTUAIS)]
        dres_seq = [rnd.choice(alunos)[1] for _ in range(N_SEQUENCIA)]
        for politica in POLITICAS:
            print("  tabela %-7s (%4d registros)  politica %s ..." % (nome_tam, n, politica), flush=True)
            buf = BufferPool(FileManager(tempfile.mkdtemp()), BUFFER_PAGINAS, politica)
            arv = construir(buf, nome_tam, alunos)

            def linha(op, predicado, t, acesso_pedido, formula, estimado, res, n_consultas=1):
                base, acesso, reps, cv, tmed = res
                st = t.stats()
                k = float(n_consultas)
                resp = base["resposta"] / k
                linhas.append({
                    "frente": 2, "tabela": "Aluno (%s)" % nome_tam, "n_registros": n,
                    "organizacao": "B+ primaria por %s" % st["campo_chave"],
                    "variante": st["variante"], "politica": politica,
                    "buffer_paginas": BUFFER_PAGINAS, "operacao": op, "predicado": predicado,
                    "acesso_solicitado": acesso_pedido, "acesso_efetivo": acesso,
                    "consultas_por_medicao": n_consultas,
                    "registros_resposta": round(resp, 2),
                    "seletividade_pct": round(100 * resp / n, 2),
                    "repeticoes": reps, "cv_leituras_pct": round(cv, 2),
                    # valores POR CONSULTA (media quando consultas_por_medicao > 1)
                    "requisicoes": round(base["requests"] / k, 4),
                    "acertos": round(base["hits"] / k, 4),
                    "faltas": round(base["misses"] / k, 4),
                    "taxa_acerto": round(base["hits"] / base["requests"], 4) if base["requests"] else 0.0,
                    "leituras_fisicas": round(base["reads"] / k, 4),
                    "leituras_dados": round(base["reads_data"] / k, 4),
                    "leituras_indice": round(base["reads_index"] / k, 4),
                    "gravacoes_fisicas": round(base["writes"] / k, 4),
                    # totais da medicao inteira (sem arredondamento)
                    "requisicoes_total": base["requests"],
                    "leituras_total": base["reads"],
                    "leituras_dados_total": base["reads_data"],
                    "leituras_indice_total": base["reads_index"],
                    "altura": st["altura"], "folhas": st["folhas"], "internos": st["internos"],
                    "blocos_total": st["blocos_total"],
                    "custo_formula": formula,
                    "custo_estimado": round(estimado, 2) if estimado is not None else "",
                    "custo_medido": round(base["reads"] / k, 4),
                    "diferenca": round(base["reads"] / k - estimado, 4) if estimado is not None else "",
                    "tempo_ms_mediana": round(1000 * tmed / k, 4),
                })

            por_id, por_dre, por_cr = arv["aluno_id"], arv["dre"], arv["faixa_cr"]
            h, b = por_dre.height, por_id.n_leaves

            # 1) selecao por igualdade em campo UNIQUE: dre = valor ------------------
            res = repetir(lambda: medir_uma(buf, [(por_dre, (lambda v=v: por_dre.find_equal("dre", v, "primary")))
                                                  for v in dres]))
            linha("igualdade UNIQUE", "dre = valor (media de %d)" % N_PONTUAIS, por_dre, "primary",
                  "h", h, res, N_PONTUAIS)
            res = repetir(lambda: medir_uma(buf, [(por_id, (lambda v=v: por_id.find_equal("dre", v, "scan")))
                                                  for v in dres]))
            linha("igualdade UNIQUE", "dre = valor (media de %d)" % N_PONTUAIS, por_id, "scan",
                  "b/2 (para no 1o acerto)", b / 2, res, N_PONTUAIS)

            # 2) faixa em campo NOT UNIQUE: faixa_cr < 1 e < 50 -----------------------
            for lim in (1, 50):
                s = sum(1 for a in alunos if a[2] < lim)
                res = repetir(lambda: medir_uma(buf, [(por_cr, lambda: por_cr.find_range("faixa_cr", lim, "<", "primary"))]))
                linha("faixa NOT UNIQUE", "faixa_cr < %d" % lim, por_cr, "primary",
                      "ceil(s/bfr)", math.ceil(s / BFR), res)
                res = repetir(lambda: medir_uma(buf, [(por_id, lambda: por_id.find_range("faixa_cr", lim, "<", "scan"))]))
                linha("faixa NOT UNIQUE", "faixa_cr < %d" % lim, por_id, "scan", "b", b, res)

            # 3) (opcional) faixa em campo UNIQUE: aluno_id <= 1% e <= 50% ---------------
            for pct in (1, 50):
                lim = max(1, n * pct // 100)
                res = repetir(lambda: medir_uma(buf, [(por_id, lambda: por_id.find_range("aluno_id", lim, "<=", "primary"))]))
                linha("faixa UNIQUE (opcional)", "aluno_id <= %d" % lim, por_id, "primary",
                      "ceil(s/bfr)", math.ceil(lim / BFR), res)
                res = repetir(lambda: medir_uma(buf, [(por_dre, lambda: por_dre.find_range("aluno_id", lim, "<=", "scan"))]))
                linha("faixa UNIQUE (opcional)", "aluno_id <= %d" % lim, por_dre, "scan", "b", b, res)

            # 4) carga quente (LRU x FIFO): 200 buscas pontuais seguidas ------------------
            res = repetir(lambda: medir_sequencia(buf, por_dre, [(lambda v=v: por_dre.find_equal("dre", v, "primary"))
                                                                 for v in dres_seq]))
            linha("sequencia quente", "%d x dre = valor sem esvaziar o buffer" % N_SEQUENCIA, por_dre,
                  "primary", "h por busca (buffer frio)", h, res, N_SEQUENCIA)
            buf.close()

    _os.makedirs(_os.path.dirname(SAIDA), exist_ok=True)
    with open(SAIDA, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)

    print("\n%-8s %-5s %-24s %-28s %-24s %7s %6s %6s %6s %7s" % (
        "tabela", "pol.", "organizacao", "predicado", "acesso efetivo", "resp.", "estim.", "medido", "taxa", "reps/cv"))
    for r in linhas:
        print("%-8s %-5s %-24s %-28s %-24s %7s %6s %6s %6s %3d/%.1f" % (
            r["tabela"][7:-1], r["politica"], r["organizacao"][13:], r["predicado"][:28],
            r["acesso_efetivo"], r["registros_resposta"], r["custo_estimado"], r["custo_medido"],
            r["taxa_acerto"], r["repeticoes"], r["cv_leituras_pct"]))
    print("\nCSV gravado em", _os.path.normpath(SAIDA))


if __name__ == "__main__":
    main()
