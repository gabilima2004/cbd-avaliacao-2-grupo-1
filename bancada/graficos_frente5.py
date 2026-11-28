"""Gráficos da Frente 5 a partir dos resumos da campanha.

Uso (na raiz):  python -m bancada.graficos_frente5

Lê results/frente5_campanha_resumo.csv e results/phj_campanha_integrada_resumo.csv
(LRU) e grava dois SVGs em results/charts/:
  - frente5_estimado_x_medido.svg: heap x heap, custo do livro ao lado do medido;
  - frente5_grande_grande_organizacoes.svg: grande-grande, os três algoritmos
    em quatro organizações das tabelas.
"""

import csv
from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RESUMO_F5 = RAIZ / 'results' / 'frente5_campanha_resumo.csv'
RESUMO_PHJ = RAIZ / 'results' / 'phj_campanha_integrada_resumo.csv'
SAIDA = RAIZ / 'results' / 'charts'

AZUL, LARANJA, VERDE_AGUA = '#257de0', '#f47230', '#00b894'
TEXTO, TEXTO_2, GRADE = '#191919', '#666666', '#e5e5e5'
CINZA = '#a3a3a3'
FONTE = 'font-family="Arial, Helvetica, sans-serif"'

PARES = [(248, 248, 'pequena–pequena'), (248, 3968, 'pequena–grande'),
         (3968, 3968, 'grande–grande')]
NOMES = {'block_nested_loop_join': 'Nested-loop em blocos',
         'sort_merge_join': 'Sort-merge',
         'partition_hash_join': 'Partition-hash (Frente 6)'}
ORGS = [(('heap', 'heap'), 'heap × heap'), (('bplus', 'heap'), 'B+ × heap'),
        (('bplus', 'bplus'), 'B+ × B+'), (('hash', 'hash'), 'hash × hash')]


def carrega(*arquivos):
    dados = {}
    for arq in arquivos:
        with open(arq, encoding='utf-8') as f:
            for r in csv.DictReader(f):
                if r['replacement_policy'] != 'LRU':
                    continue
                chave = (r['algorithm'], int(r['r_size']), int(r['s_size']),
                         r['physical_organization_r'], r['physical_organization_s'])
                dados[chave] = (int(float(r['measured_io'])),
                                int(float(r['theoretical_base_io'])))
    return dados


def fmt(n):
    return f'{n:,}'.replace(',', '.')


def barra(x, y_base, larg, alt, cor):
    """Barra com topo arredondado (4 px) e base reta na linha zero."""
    if alt <= 0:
        return ''
    r = min(4, larg / 2, alt)
    y = y_base - alt
    return (f'<path d="M{x:.1f},{y_base:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} '
            f'H{x + larg - r:.1f} Q{x + larg:.1f},{y:.1f} {x + larg:.1f},{y + r:.1f} '
            f'V{y_base:.1f} Z" fill="{cor}"/>')


def texto(x, y, s, tam=11, cor=TEXTO, ancora='middle', peso='normal'):
    return (f'<text x="{x:.1f}" y="{y:.1f}" {FONTE} font-size="{tam}" fill="{cor}" '
            f'text-anchor="{ancora}" font-weight="{peso}">{escape(s)}</text>')


def legenda(itens, x, y):
    partes = []
    for nome, cor in itens:
        partes.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" rx="2" fill="{cor}"/>')
        partes.append(texto(x + 15, y, nome, 11, TEXTO, 'start'))
        x += 25 + 6.5 * len(nome)
    return partes


def escala(maior):
    """Topo do eixo e passo redondos, com 4 divisões."""
    bruto = maior / 4
    pot = 10 ** (len(str(int(bruto))) - 1)
    for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if m * pot >= bruto:
            return m * pot * 4
    return 10 * pot * 4


def painel(x0, y0, larg, alt, titulo, grupos, series, maximo):
    """Um painel de barras agrupadas. grupos = [(rótulo, [valor por série])]."""
    maximo = escala(maximo)
    partes = [texto(x0 + larg / 2, y0, titulo, 12, TEXTO, 'middle', 'bold')]
    topo, base = y0 + 22, y0 + alt - 30
    h = base - topo
    for i in range(5):
        v = maximo * i / 4
        y = base - h * i / 4
        partes.append(f'<line x1="{x0}" x2="{x0 + larg}" y1="{y:.1f}" y2="{y:.1f}" '
                      f'stroke="{GRADE}" stroke-width="1"/>')
        partes.append(texto(x0 - 6, y + 4, fmt(round(v)), 10, TEXTO_2, 'end'))
    g_larg = larg / len(grupos)
    b_larg = min(34, (g_larg - 24) / len(series))
    for gi, (rotulo, valores) in enumerate(grupos):
        gx = x0 + gi * g_larg + (g_larg - b_larg * len(series)) / 2
        for si, v in enumerate(valores):
            bx = gx + si * b_larg
            bh = h * v / maximo
            partes.append(barra(bx + 1, base, b_larg - 2, bh, series[si][1]))
            partes.append(texto(bx + b_larg / 2, base - bh - 4, fmt(v), 10))
        partes.append(texto(x0 + gi * g_larg + g_larg / 2, base + 16, rotulo, 11, TEXTO_2))
    partes.append(f'<line x1="{x0}" x2="{x0 + larg}" y1="{base}" y2="{base}" '
                  f'stroke="{TEXTO_2}" stroke-width="1"/>')
    return partes


def svg(larg, alt, partes, titulo):
    return '\n'.join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{larg}" height="{alt}" '
        f'viewBox="0 0 {larg} {alt}" role="img" aria-label="{escape(titulo)}">',
        f'<rect width="{larg}" height="{alt}" fill="#ffffff"/>', *partes, '</svg>'])


def grafico_estimado_x_medido(dados):
    series = [('Estimado (fórmula do livro)', CINZA), ('Medido', AZUL)]
    titulo = 'Frente 5: custo estimado × medido, heap × heap, LRU (blocos transferidos)'
    partes = [texto(20, 26, titulo, 14, TEXTO, 'start', 'bold')]
    partes += legenda(series, 20, 50)
    for i, (r, s, nome) in enumerate(PARES):
        grupos = []
        for alg in ('block_nested_loop_join', 'sort_merge_join'):
            med, est = dados[(alg, r, s, 'heap', 'heap')]
            grupos.append((NOMES[alg], [est, med]))
        maximo = max(max(v) for _, v in grupos) * 1.08
        partes += painel(70 + i * 300, 80, 240, 300, nome, grupos, series, maximo)
    partes.append(texto(20, 400, 'Cada painel tem a própria escala. Fonte: '
                        'results/frente5_campanha_resumo.csv.', 10, TEXTO_2, 'start'))
    return svg(960, 412, partes, titulo)


def grafico_organizacoes(dados):
    algs = ['block_nested_loop_join', 'sort_merge_join', 'partition_hash_join']
    series = [(NOMES[a], c) for a, c in zip(algs, (AZUL, LARANJA, VERDE_AGUA))]
    titulo = 'Grande–grande (128 × 128 páginas), LRU: blocos transferidos por organização'
    partes = [texto(20, 26, titulo, 14, TEXTO, 'start', 'bold')]
    partes += legenda(series, 20, 50)
    grupos = [(rot, [dados[(a, 3968, 3968, *org)][0] for a in algs]) for org, rot in ORGS]
    maximo = max(max(v) for _, v in grupos) * 1.05
    partes += painel(70, 80, 860, 330, 'Aluno × Inscrição', grupos, series, maximo)
    partes.append(texto(20, 432, 'Fontes: results/frente5_campanha_resumo.csv e '
                        'results/phj_campanha_integrada_resumo.csv.', 10, TEXTO_2, 'start'))
    return svg(960, 444, partes, titulo)


def main():
    dados = carrega(RESUMO_F5, RESUMO_PHJ)
    SAIDA.mkdir(parents=True, exist_ok=True)
    (SAIDA / 'frente5_estimado_x_medido.svg').write_text(
        grafico_estimado_x_medido(dados), encoding='utf-8')
    (SAIDA / 'frente5_grande_grande_organizacoes.svg').write_text(
        grafico_organizacoes(dados), encoding='utf-8')
    print('ok:', SAIDA / 'frente5_estimado_x_medido.svg',
          SAIDA / 'frente5_grande_grande_organizacoes.svg')


if __name__ == '__main__':
    main()
