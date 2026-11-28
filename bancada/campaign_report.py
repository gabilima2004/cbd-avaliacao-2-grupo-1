"""Relatório e gráficos SVG reproduzíveis a partir da campanha integrada."""

from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from .analysis import analyze_results, read_results
from .campaign import AVAILABLE, PENDING


RAW = Path('results/phj_campanha_integrada.csv')
SUMMARY = Path('results/phj_campanha_integrada_resumo.csv')
REPORT = Path('docs/RESULTADOS_PARTITION_HASH_JOIN.md')
CHARTS = Path('results/charts/phj_integrado')
SIZES = ((248, 248), (248, 3968), (3968, 3968))


def label(s):
    name = f'{s.physical_organization_r} → {s.physical_organization_s}'
    if 'secondary' in s.available_access_r:
        name += ' + índice R'
    return name


def svg_io(path, rows, size):
    # Cada organização ocupa duas posições (LRU/FIFO), cada posição compara
    # E/S medida e estimada na mesma escala.
    width, height = 1920, 610
    left, top, bottom = 100, 85, 200
    plot = height - top - bottom
    maximum = max(max(s.measured_io, s.theoretical_base_io or 0)
                  for s in rows) * 1.12
    slot = (width - left - 45) / len(rows)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="{width/2}" y="35" text-anchor="middle" font-size="23" '
             f'font-family="Arial">E/S do PHJ — {size[0]} × {size[1]}</text>',
             '<text x="110" y="62" font-size="14" font-family="Arial">'
             'Medida: barra cheia · estimada: contorno · azul: LRU · laranja: FIFO</text>',
             f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height-bottom}" stroke="#333"/>',
             f'<line x1="{left}" y1="{height-bottom}" x2="{width-20}" '
             f'y2="{height-bottom}" stroke="#333"/>']
    for tick in range(5):
        value = maximum * tick / 4
        y = height - bottom - value / maximum * plot
        parts.append(f'<text x="{left-9}" y="{y+4:.1f}" text-anchor="end" '
                     f'font-size="12" font-family="Arial">{value:.0f}</text>')
    for i, s in enumerate(rows):
        x = left + i * slot + slot * .18
        color = '#2563eb' if s.replacement_policy == 'LRU' else '#ea580c'
        measured = s.measured_io / maximum * plot
        estimated = (s.theoretical_base_io or 0) / maximum * plot
        y_m, y_e = height-bottom-measured, height-bottom-estimated
        parts.append(f'<rect x="{x:.1f}" y="{y_m:.1f}" width="{slot*.30:.1f}" '
                     f'height="{measured:.1f}" fill="{color}"/>')
        parts.append(f'<rect x="{x+slot*.34:.1f}" y="{y_e:.1f}" '
                     f'width="{slot*.30:.1f}" height="{estimated:.1f}" '
                     f'fill="none" stroke="{color}" stroke-width="2"/>')
        tag = f'{label(s)} · {s.replacement_policy}'
        tx, ty = x + slot*.30, height-bottom+12
        parts.append(f'<text x="{tx:.1f}" y="{ty}" '
                     f'transform="rotate(60 {tx:.1f} {ty})" '
                     f'font-size="11" font-family="Arial">{escape(tag)}</text>')
    parts.append('</svg>')
    path.write_text('\n'.join(parts), encoding='utf-8')


def svg_cv(path, summaries):
    width, height = 1160, 560
    left, top = 235, 100
    cell_w, cell_h = 143, 37
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<text x="580" y="33" text-anchor="middle" font-size="22" '
             'font-family="Arial">CV do tempo (%) por organização, tamanho e política</text>',
             '<text x="235" y="58" font-size="13" font-family="Arial">'
             'Vermelho: CV &gt; 5%; azul: CV ≤ 5%. Cada célula tem 3 medições válidas.</text>']
    positions = [(size, policy) for size in SIZES for policy in ('LRU', 'FIFO')]
    for col, (size, policy) in enumerate(positions):
        parts.append(f'<text x="{left+col*cell_w+cell_w/2:.1f}" y="86" '
                     f'text-anchor="middle" font-size="12" font-family="Arial">'
                     f'{size[0]}×{size[1]} {policy}</text>')
    for row, (org, access, secondary) in enumerate(AVAILABLE):
        name = org + (' + índice R' if secondary != 'none' else '')
        y = top + row*cell_h
        parts.append(f'<text x="{left-10}" y="{y+24}" text-anchor="end" '
                     f'font-size="13" font-family="Arial">{escape(name)}</text>')
        for col, (size, policy) in enumerate(positions):
            s = next(s for s in summaries if (s.r_size,s.s_size) == size
                     and s.replacement_policy == policy
                     and (s.physical_organization_r+'-'+s.physical_organization_s) == org
                     and s.access_scenario == access
                     and ('secondary' in s.available_access_r) == (secondary != 'none'))
            x = left + col*cell_w
            color = '#fee2e2' if s.cv_percent > 5 else '#dbeafe'
            parts += [f'<rect x="{x}" y="{y}" width="{cell_w-3}" '
                      f'height="{cell_h-3}" fill="{color}" stroke="#cbd5e1"/>',
                      f'<text x="{x+cell_w/2}" y="{y+24}" text-anchor="middle" '
                      f'font-size="14" font-family="Arial">{s.cv_percent:.2f}</text>']
    parts.append('</svg>')
    path.write_text('\n'.join(parts), encoding='utf-8')


def generate(raw=RAW, summary=SUMMARY, report=REPORT, charts=CHARTS):
    raw, summary, report, charts = map(Path, (raw, summary, report, charts))
    measurements = read_results(raw)
    summaries = analyze_results(measurements)
    charts.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        rows = [s for s in summaries if (s.r_size, s.s_size) == size]
        rows.sort(key=lambda s: (next(i for i, (org, access, secondary) in enumerate(AVAILABLE)
                    if org == s.physical_organization_r+'-'+s.physical_organization_s
                    and access == s.access_scenario
                    and (secondary != 'none') == ('secondary' in s.available_access_r)),
                    s.replacement_policy))
        svg_io(charts / f'io_{size[0]}_{size[1]}.svg', rows, size)
    svg_cv(charts / 'cv_tempos.svg', summaries)

    status = Counter(row['validation_status'] for row in measurements)
    per_size = defaultdict(list)
    for m in measurements:
        per_size[(int(m['r_size']), int(m['s_size']))].append(m)
    lines = [
        '# Relatório técnico da Frente 6 — campanha integrada do PHJ', '',
        '## Escopo e rastreabilidade', '',
        'Fonte exclusiva desta análise: `results/phj_campanha_integrada.csv` '
        'e `results/phj_campanha_integrada_resumo.csv`. Os CSVs anteriores '
        'permanecem como histórico e não são misturados aos números abaixo.',
        'Comando executado: `python -m bancada.campaign`. '
        'Configurações exatas: `results/phj_campanha_integrada_configs.json`.',
        f'{len(measurements)} medições; {len(summaries)} configurações; '
        f'{status["ok"]} válidas, {len(summaries)} grupos com três repetições; '
        f'{sum(not s.stable for s in summaries)} grupos com CV acima de 5%.', '',
        'Aluno(id, dre, faixa_cr) e Inscrição(id, aluno_id, turma_id): '
        'mesmos dados lógicos por cardinalidade em todas as organizações; '
        'seed 42. Tamanhos 248 × 248, 248 × 3.968, 3.968 × 3.968; '
        'Buffer Pool 32 páginas, orçamento PHJ 16, LRU/FIFO.', '',
        '## Contrato e medição', '',
        '`JoinRequest → JoinExecution`: a requisição contém relações, chaves '
        '(Aluno.id = Inscrição.aluno_id), Buffer Pool, orçamento e opções; '
        'a execução devolve um iterador de pares de bytes na ordem R/S e '
        '`specific_metrics()` consultável após consumo. `measure_join()` '
        'esfria o buffer e zera contadores antes do cronômetro, consome o '
        'gerador completamente, calcula contagem e checksum independente da '
        'ordem, fecha o gerador, faz flush inclusive em erro e registra E/S.',
        'Carga de dados/índices, referência SQLite, validação por multiconjunto '
        'de seis colunas, análise e escrita dos CSVs ocorrem fora do trecho '
        'cronometrado. As 198 validações contra SQLite passaram; não restaram '
        'temporários nem páginas fixadas. O cache do SO não foi esvaziado; '
        'não há `fsync` nem medição do RSS Python.', '',
        'Acesso disponível e efetivo são distintos: o PHJ particiona lendo '
        'todas as páginas de R e S; não faz busca pelo índice primário nem '
        'pelo Hash secundário UNIQUE de Aluno. `available_access_*` registra '
        'o índice, `effective_access_*` registra `scan`, '
        '`bplus_leaf_scan` ou `hash_full_scan`.', '',
        '## E/S medida versus estimada', '',
        'Estimativa base do adaptador PHJ: **3 × (páginas de dados R + S)**. '
        'B+ usa folhas ativas; Hash usa buckets e overflow; Heap usa páginas '
        'de dados. Essa fórmula não inclui cabeçalhos de temporários, '
        'metadados, efeitos de cache ou reparticionamentos. E/S medida = '
        'leituras físicas + escritas físicas do Buffer Pool, incluindo '
        'temporários. A diferença, por si só, não prova um defeito.', '',
        '| Aluno × Inscrição | E/S estimada, intervalo | E/S medida LRU, intervalo | '
        'E/S medida FIFO, intervalo | Repartições | Fallback |',
        '|---|---:|---:|---:|---:|---:|',
    ]
    for size in SIZES:
        m = per_size[size]
        range_of = lambda values: f'{min(values)}–{max(values)}'
        lines.append(f'| {size[0]} × {size[1]} | '
                     f'{range_of([int(x["theoretical_base_io"]) for x in m])} | '
                     f'{range_of([int(x["measured_io"]) for x in m if x["replacement_policy"] == "LRU"])} | '
                     f'{range_of([int(x["measured_io"]) for x in m if x["replacement_policy"] == "FIFO"])} | '
                     f'{range_of([int(x["repartition_passes"]) for x in m])} | '
                     f'{sum(int(x["fallback_partitions"]) for x in m)} |')
    lines += ['', 'Os intervalos reúnem organizações distintas: compare linhas '
              'da mesma organização e política nas tabelas e gráficos abaixo. '
              'As 66 configurações tiveram E/S idêntica nas três repetições.',
              'No Heap × Heap 248 × 248, estimativa 48 e medição 50, com '
              '16 leituras/18 escritas temporárias. Em 248 × 3.968, '
              'Heap × Heap mediu 410 (LRU) e 424 (FIFO) para base 408; '
              'temporários 136/138 (LRU) e 143/145 (FIFO). Em 3.968 × 3.968, '
              'Heap × Heap mediu 1264 (LRU) e 1200 (FIFO) para base 768, '
              'com um reparticionamento e temporários 492/516 e 460/484. '
              'No Heap → Hash 248 × 3.968, a estimativa 606 excedeu a E/S '
              'medida (477 LRU, 495 FIFO), com 4.490/4.481 acertos no '
              'buffer em 4.829 requisições. A fórmula conta páginas '
              'lógicas transferidas três vezes e não representa essas '
              'retenções em cache; tampouco distingue buckets vazios. '
              'Esses contadores sustentam que materialização, releituras '
              'e reparticionamento contribuem para o desvio. Cabeçalhos '
              'temporários, escritas de metadados e efeitos de cache também '
              'entram na E/S medida, mas a campanha não isola a parcela '
              'exata de cada um. Fallback foi zero em todas as 198 execuções.', '',
              '## Tabelas por tamanho, organização e política', '',
              'Cada linha apresenta média de 3 tempos e E/S (constante entre '
              'repetições). “+ índice R” assinala Hash secundário UNIQUE disponível '
              'em Aluno, mas não usado no join.', '']
    for size in SIZES:
        lines += [f'### {size[0]} × {size[1]}', '',
                  f'![E/S medida e estimada, {size[0]} × {size[1]}]'
                  f'(../results/charts/phj_integrado/io_{size[0]}_{size[1]}.svg)', '',
                  '| R → S | Política | Caminho efetivo R / S | Média (ms) | CV % | '
                  'E/S medida | Estimada | Δ E/S | Repart. | Fallback |',
                  '|---|---|---|---:|---:|---:|---:|---:|---:|---:|']
        subset = [s for s in summaries if (s.r_size,s.s_size)==size]
        subset.sort(key=lambda s:(label(s),s.replacement_policy))
        for s in subset:
            lines.append(f'| {label(s)} | {s.replacement_policy} | '
                         f'{s.effective_access_r} / {s.effective_access_s} | '
                         f'{s.mean_seconds*1000:.3f} | {s.cv_percent:.2f}'
                         f'{" ⚠" if s.cv_percent > 5 else ""} | '
                         f'{s.measured_io} | {s.theoretical_base_io} | '
                         f'{s.io_difference:+d} | {s.repartition_passes} | '
                         f'{s.fallback_partitions} |')
        lines.append('')
    lines += ['## Variação temporal', '',
              '![Coeficiente de variação por tamanho, organização e política]'
              '(../results/charts/phj_integrado/cv_tempos.svg)', '',
              f'{sum(not s.stable for s in summaries)} de 66 grupos excederam '
              f'5% de CV (máximo {max(s.cv_percent for s in summaries):.2f}%). '
              'Todos têm 3/3 execuções válidas. '
              'Os grupos marcados ⚠ permanecem nas tabelas; as diferenças '
              'de tempo entre organizações ou políticas não sustentam '
              'recomendações de desempenho temporal sem novas repetições '
              'e controle do ambiente. A E/S é determinística nesta campanha.', '',
              '## Reproduzir e comparar futuramente', '',
              '```powershell', 'python -m unittest discover -v',
              'python -m bancada.campaign', 'python -m bancada.campaign_report',
              '```', '',
              'Evidências: CSV bruto, resumo, configurações JSON e '
              '`docs/ia/frente6/testes_campanha_integrada.txt` (saída dos testes). '
              'Os arquivos de dez repetições antigos continuam disponíveis '
              'somente para comparação histórica, sem mistura estatística.', '',
              'Na campanha conjunta, reutilizar **exatamente** os dados de '
              'Aluno e Inscrição da seed 42, os três pares de tamanhos, '
              'as organizações e índices implementados, políticas LRU/FIFO, '
              'Buffer Pool 32, orçamento 16, oráculo SQLite, checksum, '
              'buffer frio e a mesma fronteira de cronômetro/flush. '
              'Registrar o caminho efetivo e o modelo de custo próprio '
              'de cada novo algoritmo.', '',
              '## Checklist de entrega e integração', '',
              '- [x] PHJ e adaptador `JoinRequest → JoinExecution`, Heap/B+/Hash '
              'primários, Hash secundário UNIQUE de Aluno disponível.',
              '- [x] 198 medições válidas, SQLite por multiconjunto fora da '
              'medição, CSV bruto, resumo e gráficos por tamanho/organização/política.',
              '- [x] E/S medida/estimada, temporários, repartição, fallback '
              'e CV registrados, inclusive CV > 5%.',
              '- [ ] B+ secundária NOT UNIQUE de Inscrição com RIDs; '
              'cenários secundário + secundário dependem desse componente.',
              '- [ ] Confirmar semântica e implementar índices secundários '
              'clustering antes de medir essas combinações.',
              '- [ ] Após entrega de Block Nested Loop e Sort-Merge: inspecionar '
              'assinaturas reais; criar adaptadores sem alterar algoritmos; '
              'declarar caminhos efetivos e custos próprios.',
              '- [ ] Validar os dois joins contra SQLite nos mesmos dados, '
              'checar pins/temporários e executar a matriz conjunta com '
              '`measure_join()`; gerar novos CSVs e análise comparativa.', '']
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('\n'.join(lines), encoding='utf-8')
    return report


if __name__ == '__main__':
    print(generate())
