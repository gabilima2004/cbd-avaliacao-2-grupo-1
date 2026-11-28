"""
teste_fase1.py -- Testes rapidos da versao bruta da Arvore B+ (Fase 1).

Como rodar: coloque este arquivo na MESMA pasta de bplustree.py e mock_buffer.py
e execute no terminal:   python teste_fase1.py
"""
import os
import random
import tempfile

from bplustree import BPlusTree
from mock_buffer import MockBuffer

PASTA = tempfile.mkdtemp()   # arquivos de teste vao para uma pasta temporaria
random.seed(42)


def titulo(txt):
    print("\n" + "=" * 70 + "\n" + txt + "\n" + "=" * 70)


# ---------------------------------------------------------------------------
titulo("TESTE 1 - Carga em massa da tabela grande (3.968 alunos)")
buf = MockBuffer(n_pages=32, policy="LRU")
alunos = [(i, 100000 + i, random.randint(0, 99)) for i in range(1, 3969)]
t = BPlusTree.create(os.path.join(PASTA, "aluno.bpt"), buf,
                     ["aluno_id", "dre", "faixa_cr"], "aluno_id",
                     unique=True, campos_unicos=["dre"])
t.bulk_load(alunos)
s = t.stats()
print("Altura:", s["altura"], "| Folhas:", s["folhas"], "| Nos internos:", s["internos"],
      "| Blocos no arquivo:", s["blocos_total"])
print("Esperado pela Fase 0: altura 2, 128 folhas, 1 no interno, 130 blocos")
print("RESULTADO:", "OK" if (s["altura"], s["folhas"], s["blocos_total"]) == (2, 128, 130) else "DIFERENTE")


# ---------------------------------------------------------------------------
titulo("TESTE 2 - Busca de um aluno pela chave (deve custar 2 blocos)")
buf.clear()            # esvazia o buffer
buf.reset_counters()   # zera os contadores
achado = list(t.find_equal("aluno_id", 1234, "primary"))
print("Registro encontrado:", achado)
print("Leituras fisicas:", buf.stats()["physical_reads"], "(esperado: 2 = raiz + folha)")


# ---------------------------------------------------------------------------
titulo("TESTE 3 - Busca por faixa: faixa_cr < 50 (arvore ordenada por faixa_cr)")
buf2 = MockBuffer()
t2 = BPlusTree.create(os.path.join(PASTA, "aluno_cr.bpt"), buf2,
                      ["aluno_id", "dre", "faixa_cr"], "faixa_cr",
                      unique=False, campo_desempate="aluno_id")
t2.bulk_load(alunos)
buf2.clear(); buf2.reset_counters()
res = list(t2.find_range("faixa_cr", 50, "<", "primary"))
esperado = [a for a in alunos if a[2] < 50]
print("Registros devolvidos:", len(res), "| Esperado:", len(esperado),
      "| %.0f%% da tabela" % (100 * len(res) / len(alunos)))
print("Leituras fisicas:", buf2.stats()["physical_reads"])
print("RESULTADO:", "OK" if sorted(res) == sorted(esperado) else "ERRO")


# ---------------------------------------------------------------------------
titulo("TESTE 4 - Estresse: 3.000 insercoes/remocoes com arvore miniatura")
print("(4 registros por folha para forcar muitas divisoes e fusoes)")
buf3 = MockBuffer()
t3 = BPlusTree.create(os.path.join(PASTA, "mini.bpt"), buf3, ["id", "x"], "id",
                      unique=True, leaf_capacity=4, fanout=4)
referencia = {}
ok = True
for passo in range(3000):
    if random.random() < 0.6 or not referencia:
        i = random.randint(1, 500)
        if i in referencia:
            continue
        t3.Insert((i, i * 10))
        referencia[i] = (i, i * 10)
    else:
        i = random.choice(list(referencia))
        referencia.pop(i)
        t3.Delete(i)
    if list(t3.Scan()) != sorted(referencia.values()):
        print("ERRO no passo", passo)
        ok = False
        break
print("Estado final:", t3.stats())
print("Paginas presas no buffer (deve ser 0):", buf3.pinned_count())
print("RESULTADO:", "OK" if ok and buf3.pinned_count() == 0 else "ERRO")

print("\nFim dos testes. Arquivos temporarios em:", PASTA)