"""
estresse.py -- Fase 4: teste de estresse do codigo BRUTO x REFATORADO.

Rodar na raiz do repositorio:
    python -m arvore_b.tests.estresse

Executa a MESMA sequencia de operacoes (semente 42) nas duas versoes:
  * bruta:      arvore_b/ia_bruto/bplustree.py + ia_bruto/mock_buffer.py (o buffer
                para o qual ela foi escrita; nao tem a API do buffer real), com
                o arquivo mantido aberto (ver MockBufferArquivoAberto)
  * refatorada: arvore_b/bplustree.py + buffer_heap (Frente 1)
Ambos os buffers tem 32 paginas, LRU, e contam leituras/gravacoes fisicas.

Cenarios:
  E1  manutencao valida, ordem real (31/510)     -> custo e ocupacao
  E2  manutencao valida, ordem reduzida (4/4)    -> estrutura (divisoes/fusoes)
  E3  robustez: 2% de insercoes invalidas        -> registros fantasmas, pins presos
  E4  leitura: cursor completo + 2000 buscas      -> requisicoes ao buffer
  E5  carga com fill = 0,7                        -> ocupacao minima

Metodologia: cada cenario roda duas vezes por versao. A rodada de MEDICAO nao
verifica invariantes (o verificador percorre a arvore inteira e expulsaria do
buffer as paginas da carga). A rodada de CORRECAO repete a mesma carga com
verificacao periodica e informa em quantas checagens houve violacao.

Saida: tabela no terminal + arvore_b/resultados/estresse_fase4.csv
"""
import os as _os
import sys as _sys
# Permite rodar tambem pelo botao "Run" do editor: coloca a raiz do repositorio no sys.path.
_RAIZ = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", ".."))
if _RAIZ not in _sys.path:
    _sys.path.insert(0, _RAIZ)

import csv
import importlib.util
import os
import random
import tempfile
import time

from buffer_heap.files import FileManager
from buffer_heap.buffer import BufferPool
from arvore_b import bplustree as novo_mod

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA_BRUTO = os.path.join(AQUI, "..", "ia_bruto")
PASTA_SAIDA = os.path.join(AQUI, "..", "resultados")


def _carregar(nome_mod, arquivo):
    spec = importlib.util.spec_from_file_location(nome_mod, os.path.join(PASTA_BRUTO, arquivo))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bruto_mod = _carregar("bplustree_bruto", "bplustree.py")
mock_mod = _carregar("mock_buffer_bruto", "mock_buffer.py")


class MockBufferArquivoAberto(mock_mod.MockBuffer):
    """MockBuffer do codigo bruto com UMA mudanca: mantem cada arquivo aberto.

    O original abre e fecha o arquivo a cada bloco lido ou gravado. No Windows,
    com o antivirus inspecionando cada abertura, isso deixa o estresse dezenas
    de vezes mais lento. A contagem (leituras, gravacoes, sequenciais/aleatorias)
    e copiada linha a linha do original, entao os numeros nao mudam.
    O arquivo ia_bruto/mock_buffer.py continua intocado.
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._fh = {}

    def _handle(self, arquivo):
        fh = self._fh.get(arquivo)
        if fh is None:
            fh = open(arquivo, "r+b" if os.path.exists(arquivo) else "w+b")
            self._fh[arquivo] = fh
        return fh

    def _read_block(self, arquivo, bloco):
        last = self._last_block.get(arquivo)
        if last is not None and bloco == last + 1:
            self.seq_reads += 1
        else:
            self.random_reads += 1
        self._last_block[arquivo] = bloco
        self.physical_reads += 1
        data = bytearray(self.block_size)
        fh = self._handle(arquivo)
        fh.seek(bloco * self.block_size)
        chunk = fh.read(self.block_size)
        data[: len(chunk)] = chunk
        return data

    def _write_block(self, arquivo, bloco, data):
        self.physical_writes += 1
        fh = self._handle(arquivo)
        fh.seek(bloco * self.block_size)
        fh.write(data)

    def fechar(self):
        for fh in self._fh.values():
            fh.close()
        self._fh.clear()


# ====================================================================== adaptadores
class Versao:
    """Interface unica sobre as duas versoes, para rodar a mesma carga."""

    def __init__(self, tipo, unique, cap=None, fan=None):
        self.tipo, self.unique = tipo, unique
        d = tempfile.mkdtemp()
        campos = ["id", "k"]
        chave, desemp = ("id", None) if unique else ("k", "id")
        if tipo == "bruto":
            self.buf = MockBufferArquivoAberto(32, "LRU")
            self.t = bruto_mod.BPlusTree.create(os.path.join(d, "t.bpt"), self.buf, campos, chave,
                                                unique, desemp, leaf_capacity=cap, fanout=fan)
        else:
            self.buf = BufferPool(FileManager(d), 32, "LRU")
            self.t = novo_mod.BPlusTree.create("t", self.buf, campos, chave, unique, desemp,
                                               leaf_capacity=cap, fanout=fan)

    def zerar(self):
        if self.tipo == "bruto":
            self.buf.clear()
            self.buf.reset_counters()
        else:
            self.buf.drop_all()
            self.buf.reset_stats()

    def stats(self):
        s = self.buf.stats()
        return {"requisicoes": s["requests"], "acertos": s["hits"],
                "leituras": s["physical_reads"], "gravacoes": s["physical_writes"]}

    def blocos(self):
        st = self.t.stats()
        return st["blocos_total"], st["blocos_free"]

    def pins(self):
        return self.buf.pinned_count()

    def delete(self, r):
        return self.t.Delete(r[0]) if self.unique else self.t.Delete(r[1], r[0])

    def invariantes(self):
        return self.t.verificar_invariantes() if self.tipo == "novo" else invariantes_bruto(self.t)


def invariantes_bruto(t):
    """Mesmo verificador das sondas da Fase 2, sobre a estrutura do codigo bruto."""
    erros, prof = [], set()

    def visita(b, nivel, lo, hi, raiz):
        page = t.buffer.pin(t.path, b)
        tipo = bytes(page[0:1])
        if tipo == bruto_mod.T_LEAF:
            recs, _ = t._read_leaf(page)
            t.buffer.unpin(t.path, b)
            prof.add(nivel)
            if not raiz and len(recs) < t.leaf_min:
                erros.append("folha %d abaixo do minimo" % b)
            ks = [t._key(r) for r in recs]
            if ks != sorted(ks) or (ks and ((lo is not None and ks[0] < lo) or (hi is not None and ks[-1] >= hi))):
                erros.append("folha %d fora de ordem/intervalo" % b)
            return
        keys, ptrs = t._read_internal(page)
        t.buffer.unpin(t.path, b)
        if not raiz and len(ptrs) < t.int_min:
            erros.append("interno %d abaixo do minimo" % b)
        bounds = [lo] + keys + [hi]
        for i, c in enumerate(ptrs):
            visita(c, nivel + 1, bounds[i], bounds[i + 1], False)

    visita(t.root, 1, None, None, True)
    if len(prof) > 1:
        erros.append("folhas em profundidades diferentes")
    return erros


# ====================================================================== carga comum
def gerar_ops(n_ops, unique, invalidas=0.0, base=0, seed=42):
    """Lista deterministica de operacoes ('ins', rec) / ('del', rec)."""
    rnd = random.Random(seed)
    vivos, ops = {}, []
    for i in range(base):
        r = (i, rnd.randint(0, 99))
        vivos[i] = r
    carga = list(vivos.values())
    prox = base
    for _ in range(n_ops):
        if rnd.random() < invalidas:
            ops.append(("ins_invalida", (prox, 2 ** 40)))
            prox += 1
        elif rnd.random() < 0.5 or not vivos:
            r = (prox, rnd.randint(0, 99))
            prox += 1
            vivos[r[0]] = r
            ops.append(("ins", r))
        else:
            r = vivos.pop(rnd.choice(list(vivos)))
            ops.append(("del", r))
    return carga, ops, sorted(vivos.values(), key=(lambda r: r[0]) if unique else (lambda r: (r[1], r[0])))


def rodar(tipo, unique, cap, fan, carga, ops, esperado, checar_cada=0, fill=1.0):
    v = Versao(tipo, unique, cap, fan)
    if carga:
        v.t.bulk_load(carga, fill)
    v.zerar()
    falhas = rejeitadas = 0
    primeiro_erro = None
    violacoes_vistas = 0
    desconto = dict.fromkeys(("requisicoes", "acertos", "leituras", "gravacoes"), 0)
    t0 = time.perf_counter()
    for passo, (op, r) in enumerate(ops):
        try:
            if op == "del":
                v.delete(r)
            else:
                v.t.Insert(r)
        except ValueError:
            rejeitadas += 1                    # rejeicao correta de registro invalido
        except Exception as e:                 # qualquer outra falha conta como defeito
            falhas += 1
            if primeiro_erro is None:
                primeiro_erro = "passo %d: %s" % (passo, type(e).__name__)
        if checar_cada and passo % checar_cada == 0:
            # a checagem tambem usa o buffer: seu custo e descontado da medicao
            a = v.stats()
            c0 = time.perf_counter()
            if v.invariantes():
                violacoes_vistas += 1
            t0 += time.perf_counter() - c0
            b = v.stats()
            for k in desconto:
                desconto[k] += b[k] - a[k]
    seg = time.perf_counter() - t0
    st = {k: x - desconto[k] for k, x in v.stats().items()}
    try:
        final = list(v.t.Scan())
        correto = final == esperado
        fantasmas = len(final) - len(esperado)
    except Exception as e:
        correto, fantasmas = False, "scan falhou: %s" % type(e).__name__
    try:
        viol = len(v.invariantes())
    except Exception as e:
        viol = "falhou: %s" % type(e).__name__
    blocos, livres = v.blocos()
    return dict(versao=tipo, variante="unique" if unique else "not_unique",
                ordem="%d/%d" % (v.t.leaf_cap, v.t.fanout), operacoes=len(ops),
                tempo_s=round(seg, 3), **st, blocos_arquivo=blocos, blocos_free=livres,
                resultado_correto=correto, registros_fantasmas=fantasmas,
                violacoes_finais=viol, checagens_com_violacao=violacoes_vistas,
                rejeicoes_validas=rejeitadas, falhas_inesperadas=falhas,
                primeira_falha=primeiro_erro or "", pins_presos=v.pins())


def cenario_leitura(tipo):
    v = Versao(tipo, True)
    v.t.bulk_load([(i, i % 100) for i in range(3968)])
    rnd = random.Random(42)
    chaves = [rnd.randint(0, 3967) for _ in range(2000)]
    v.zerar()
    t0 = time.perf_counter()
    v.t.Reset()
    n = 0
    while v.t.Read() is not None:
        n += 1
    for k in chaves:
        for _ in v.t.find_equal("id", k, "primary"):
            pass
    seg = time.perf_counter() - t0
    st = v.stats()
    return dict(versao=tipo, variante="unique", ordem="31/510", operacoes=n + len(chaves),
                tempo_s=round(seg, 3), **st, blocos_arquivo=v.blocos()[0], blocos_free=0,
                resultado_correto=n == 3968, registros_fantasmas=0, violacoes_finais=0,
                checagens_com_violacao=0, rejeicoes_validas=0, falhas_inesperadas=0,
                primeira_falha="", pins_presos=v.pins())


# ====================================================================== principal
def main():
    linhas = []
    print("Estresse bruto x refatorado (leva cerca de 10 a 30 s)", flush=True)

    def par(cenario, *args, checar_cada=0, **kw):
        for tipo in ("bruto", "novo"):
            print("  rodando %-28s %-6s %s ..." % (cenario, tipo, "unique" if args[0] else "not_unique"), flush=True)
            # rodada 1 (medicao): sem checagens, que poluiriam o buffer
            r = rodar(tipo, *args, **kw)
            if checar_cada:
                # rodada 2 (correcao): mesma carga, invariantes a cada 'checar_cada' passos
                r["checagens_com_violacao"] = rodar(tipo, *args, checar_cada=checar_cada, **kw)["checagens_com_violacao"]
            r["cenario"] = cenario
            linhas.append(r)

    for unique in (True, False):
        carga, ops, esp = gerar_ops(20000, unique, base=3968)
        par("E1 manutencao 31/510", unique, None, None, carga, ops, esp, checar_cada=500)
        carga, ops, esp = gerar_ops(5000, unique, base=0)
        par("E2 manutencao 4/4", unique, 4, 4, carga, ops, esp, checar_cada=10)
        carga, ops, esp = gerar_ops(5000, unique, invalidas=0.02, base=0)
        par("E3 robustez 2% invalidas", unique, 4, 4, carga, ops, esp)
        carga, _ops, esp = gerar_ops(0, unique, base=3965)
        par("E5 bulk_load fill=0.7", unique, None, None, carga, [], esp, fill=0.7)
    for tipo in ("bruto", "novo"):
        print("  rodando %-28s %-6s unique ..." % ("E4 leitura", tipo), flush=True)
        r = cenario_leitura(tipo)
        r["cenario"] = "E4 leitura (cursor + 2000 buscas)"
        linhas.append(r)

    os.makedirs(PASTA_SAIDA, exist_ok=True)
    saida = os.path.join(PASTA_SAIDA, "estresse_fase4.csv")
    campos = ["cenario"] + [c for c in linhas[0] if c != "cenario"]
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(linhas)

    print()
    cols = [("cenario", 34), ("versao", 6), ("variante", 10), ("tempo_s", 7), ("requisicoes", 11),
            ("leituras", 8), ("gravacoes", 9), ("blocos_arquivo", 7), ("blocos_free", 5),
            ("resultado_correto", 7), ("registros_fantasmas", 9), ("violacoes_finais", 9),
            ("falhas_inesperadas", 7), ("pins_presos", 4)]
    cab = ["cenario", "versao", "variante", "tempo", "requisicoes", "leituras", "gravacoes",
           "blocos", "free", "correto", "fantasmas", "violacoes", "falhas", "pins"]
    print(" ".join(h.ljust(w)[:w] for h, (_, w) in zip(cab, cols)))
    for r in linhas:
        print(" ".join(str(r[c]).ljust(w)[:w] for c, w in cols))
        if r["primeira_falha"]:
            print("      primeira falha inesperada:", r["primeira_falha"])
    print("\nCSV gravado em", os.path.normpath(saida))


if __name__ == "__main__":
    main()