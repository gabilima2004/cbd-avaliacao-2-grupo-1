"""Gera resumos rastreáveis dos CSVs e extrai fragmentos literais para os PDFs.

Não executa experimentos nem substitui evidências históricas.
"""
import csv
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'results/pos_merge_2026_12_01'


def rows(name):
    with (DATA/name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def table(head, data):
    return '\n'.join(['| ' + ' | '.join(head) + ' |',
                      '| ' + ' | '.join(['---']*len(head)) + ' |'] +
                     ['| ' + ' | '.join(map(str, row)) + ' |' for row in data])


def interval(values):
    a, b = min(values), max(values)
    return str(int(a)) if a == b else f'{int(a)} a {int(b)}'


def update(path, marker, value):
    text = path.read_text(encoding='utf-8')
    start, end = f'<!-- {marker} -->', f'<!-- FIM_{marker} -->'
    if end in text:
        text = re.sub(re.escape(start) + r'.*?' + re.escape(end),
                      lambda _: start+'\n'+value+'\n'+end, text, flags=re.S)
    else:
        text = text.replace(start, start+'\n'+value+'\n'+end)
    path.write_text(text, encoding='utf-8')


def main():
    s, j, o, m = [rows(n) for n in ('selecoes.csv', 'juncoes.csv', 'ocupacao.csv', 'manutencao.csv')]
    assert len(s) == 1440 and len(j) == 1080 and len(o) == 128 and len(m) == 60
    assert all(r['validation_status'] == 'ok' for r in j)
    assert all(int(r['custo_min_leituras']) <= int(r['leituras_fisicas']) <= int(r['custo_max_leituras']) for r in s)
    assert all(int(r['requisicoes']) == int(r['acertos']) + int(r['faltas']) for r in s)
    assert all(int(r['physical_reads']) + int(r['physical_writes']) == int(r['measured_io']) for r in j)
    manifest=json.loads((DATA/'manifesto.json').read_text(encoding='utf-8'))
    assert len(manifest['comandos']) == 5 and all(c['exit_code'] == 0 for c in manifest['comandos'])
    for p, expected in manifest['codigo_sha256_lf'].items():
        assert hashlib.sha256((ROOT/p).read_bytes().replace(b'\r\n',b'\n')).hexdigest() == expected, p
    # Hash separately identifies the new driver, which was not tracked at execution time.
    manifest['orquestrador_sha256_lf'] = hashlib.sha256((ROOT/'tests/revalidar_pos_merge.py').read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    (DATA/'manifesto.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    suite=(DATA/'suite_execucao.txt').read_text(encoding='utf-8')
    assert 'Ran 168 tests' in suite and '\nOK\n' in suite
    sources='[Seleções](../results/pos_merge_2026_12_01/selecoes.csv), [junções](../results/pos_merge_2026_12_01/juncoes.csv), [ocupação](../results/pos_merge_2026_12_01/ocupacao.csv), [manutenção](../results/pos_merge_2026_12_01/manutencao.csv) e [manifesto](../results/pos_merge_2026_12_01/manifesto.json).'
    out=['### Cobertura e validação da versão integrada',
         'A execução nova passou nos 168 testes da suíte e nas cinco etapas do roteiro, todas com código de saída zero. As campanhas rodaram em sequência. As 1.440 seleções abrangem 480 cenários; as 1.080 junções abrangem 360 configurações. Cada cenário tem três repetições com buffer frio. A ocupação produziu 128 linhas por arquivo/fase, e a manutenção verificou 20 casos em 60 estados, com SQLite e zero pins pendentes. Essas contagens têm unidades diferentes e não são somadas como um número único de testes.',
         sources,
         'A matriz atual de seleções inclui igualdade e as quatro desigualdades em duas faixas de seletividade, sobre cinco organizações. A matriz histórica de 1.680 inclui também duas configurações com cópia agrupada, mas usa outro conjunto de consultas. A diferença de totais não representa perda de 240 testes nem uma comparação direta de cobertura.']
    coverage=[]
    for n in ('248','3968'):
        for policy in ('LRU','FIFO'):
            rr=[r for r in s if r['n']==n and r['politica']==policy]
            coverage.append([n,policy,len(rr)//3,interval([int(r['leituras_fisicas']) for r in rr]),
                             interval([int(r['requisicoes']) for r in rr]),interval([int(r['acertos']) for r in rr])])
    out += [table(['Registros','Política','Cenários','Leituras: min a max','Requisições: min a max','Acertos: min a max'],coverage),
            'Os intervalos cobrem todos os cenários de cada linha; seus extremos podem vir de consultas diferentes. Todas as seleções ficaram dentro dos limites estimados, com zero gravações. Requisições = acertos + faltas foi conferido linha a linha. Os CSVs preservam taxa de acerto, leituras de dados e índices, expulsão e flush, permitindo examinar cada configuração sem misturar os extremos.']
    examples=[('Heap scan, CR < 1','heap','faixa_cr_lt_1_baixa','scan'),
              ('Heap B+ sec., CR < 1','heap','faixa_cr_lt_1_baixa','secondary'),
              ('Heap scan, CR < 50','heap','faixa_cr_lt_50_alta','scan'),
              ('Heap B+ sec., CR < 50','heap','faixa_cr_lt_50_alta','secondary'),
              ('B+ prim., CR < 50','bplus_not_unique','faixa_cr_lt_50_alta','primary'),
              ('B+ sec. sobre B+, CR < 50','bplus_not_unique','faixa_cr_lt_50_alta','secondary')]
    example_rows=[]; plotted=[]
    for label,org,q,access in examples:
        rr=[r for r in s if (r['n'],r['politica'],r['organizacao'],r['consulta'],r['acesso_solicitado'],r['repeticao'])==('3968','LRU',org,q,access,'1')]
        assert len(rr)==1
        r=rr[0]; lo,hi,value=[int(r[k]) for k in ('custo_min_leituras','custo_max_leituras','leituras_fisicas')]
        example_rows.append([label,f'{lo} a {hi}',value,r['requisicoes'],r['acertos']])
        plotted.append((label,lo,hi,value))
    out += ['### Custos previstos e medidos nas seleções',
            table(['Cenário: 3.968, LRU','Estimativa: leituras','Medido','Requisições','Acertos'],example_rows),
            'A estimativa é um intervalo, não uma previsão pontual. Ele considera o percurso no índice e o acesso aos dados, desde o reaproveitamento de páginas até as revisitas. No heap, CR < 50 fez 1.606 leituras e 1.978 requisições: os 372 acertos não compensam a dispersão dos registros. Na B+ primária, a mesma faixa segue folhas contíguas e faz 63 leituras. Acrescentar um índice secundário sobre essa ordem pode ser redundante: o caminho secundário paga suas próprias páginas e fez 115 leituras.',
            '![Seleções: intervalo estimado e leituras medidas, 3.968 registros e LRU](figuras/selecoes_estimativas_atual.png)']
    # Every operator / selectivity appears, rather than only the two examples above.
    queries=list(dict.fromkeys(r['consulta'] for r in s))
    orgs=['heap','hash_unique','hash_not_unique','bplus_unique','bplus_not_unique']
    best=[]
    short={'scan':'scan','primary':'prim.','secondary':'sec.'}
    for q in queries:
        cells=[q.replace('faixa_cr_','').replace('dre_igual','DRE =').replace('_baixa','').replace('_alta','')]
        for org in orgs:
            rr=[r for r in s if (r['n'],r['politica'],r['organizacao'],r['consulta'],r['repeticao'])==('3968','LRU',org,q,'1')]
            lowest=min(int(r['leituras_fisicas']) for r in rr)
            paths='/'.join(short[r['acesso_solicitado']] for r in rr if int(r['leituras_fisicas'])==lowest)
            cells.append(f'{lowest} ({paths})')
        best.append(cells)
    out += ['### Comparação de todos os predicados',
            table(['Consulta','Heap','Hash U','Hash NU','B+ U','B+ NU'],best),
            'Cada célula mostra a menor leitura medida entre os caminhos disponíveis naquela organização, em 3.968 registros e LRU. U significa UNIQUE; NU, NOT UNIQUE. “lt”, “le”, “gt” e “ge” correspondem a <, <=, > e >=. Igualdades nas duas variantes NU podem ter apenas scan porque a chave primária é CR e não DRE. A tabela compara custo de consulta com índices já construídos; não inclui o custo de criá-los ou mantê-los.']
    def policy_compare(data,keys,policy_col,metric,rep):
        pairs=defaultdict(dict)
        for r in data:
            if r[rep]=='1': pairs[tuple(r[k] for k in keys)][r[policy_col]]=int(r[metric])
        assert all(set(v)=={'LRU','FIFO'} for v in pairs.values())
        return [sum(v['LRU']<v['FIFO'] for v in pairs.values()),sum(v['LRU']==v['FIFO'] for v in pairs.values()),sum(v['LRU']>v['FIFO'] for v in pairs.values())]
    sc=policy_compare(s,['n','organizacao','consulta','acesso_solicitado'],'politica','leituras_fisicas','repeticao')
    jc=policy_compare(j,['algorithm','r_size','s_size','physical_organization_r','physical_organization_s','access_scenario','available_access_r','available_access_s'],'replacement_policy','measured_io','repetition')
    out += ['### Efeito das políticas em toda a matriz',
            table(['Bateria, pares equivalentes','LRU menor E/S','Empate','FIFO menor E/S'],[['Seleções',*sc],['Junções',*jc]]),
            'A comparação mantém tamanho, consulta/algoritmo, organização e índices fixos e usa a primeira repetição; as demais confirmam estabilidade de E/S. A política não substitui a escolha do caminho de acesso. O microexperimento com páginas quentes da frente 1 continua útil para mostrar reuso, mas não é uma medição de todas as cargas desta matriz.']
    algorithms=['block_nested_loop_join','sort_merge_join','partition_hash_join']
    alg_labels={'block_nested_loop_join':'Nested-loop','sort_merge_join':'Sort-merge','partition_hash_join':'PHJ'}
    summary=[]
    for size in [('248','248'),('248','3968'),('3968','3968')]:
        for policy in ('LRU','FIFO'):
            for alg in algorithms:
                rr=[r for r in j if (r['r_size'],r['s_size'],r['replacement_policy'],r['algorithm'])==(*size,policy,alg)]
                assert len(rr)==60
                summary.append([f'{size[0]} x {size[1]}',policy,alg_labels[alg],interval([int(r['theoretical_base_io']) for r in rr]),interval([int(r['measured_io']) for r in rr])])
    out += ['### Custos de todos os algoritmos e tamanhos',
            table(['Registros R x S','Política','Algoritmo','Estimativa: min a max','Medido: min a max'],summary),
            'Cada linha resume 20 arranjos físicos, com três repetições por arranjo. Os intervalos não são barras de erro: mostram configurações diferentes. A previsão exata e a diferença medida de cada caso estão no CSV. A E/S inclui leituras e escritas e exclui materialização da saída.']
    configs=defaultdict(dict)
    keys=['r_size','s_size','replacement_policy','physical_organization_r','physical_organization_s','access_scenario','available_access_r','available_access_s']
    for r in j:
        if r['repetition']=='1': configs[tuple(r[k] for k in keys)][r['algorithm']]=int(r['measured_io'])
    assert len(configs)==120 and all(set(v)==set(algorithms) for v in configs.values())
    wins=[]
    for size in [('248','248'),('248','3968'),('3968','3968')]:
        for policy in ('LRU','FIFO'):
            vv=[v for k,v in configs.items() if k[:3]==(*size,policy)]
            wins.append([f'{size[0]} x {size[1]}',policy,*[sum(v[a]==min(v.values()) for v in vv) for a in algorithms]])
    out += [table(['R x S','Política','Nested-loop: mínimos','Sort-merge: mínimos','PHJ: mínimos'],wins),
            'As contagens incluem empates; por isso uma linha pode somar mais de 20. Elas não são uma probabilidade de um algoritmo vencer fora da amostra. Para relações pequenas, o nested-loop evita preparar temporários. Quando as duas entradas oferecem a ordem da junção, sort-merge evita a ordenação. PHJ permanece sensível ao tamanho das partições e ao skew; sua escolha deve ser sustentada pelo cenário, não só pelo custo-base 3 x (Br + Bs).']
    unstable=int(re.search(r'variacao de tempo >= 5%: (\d+)',(DATA/'juncoes_execucao.txt').read_text()).group(1))
    out += [f'Não houve configuração com variação de E/S de 5% ou mais nas repetições. O tempo variou pelo menos 5% em {unstable} das 360 configurações de junção, mesmo com execução sequencial. Portanto, a conclusão privilegia blocos transferidos; os tempos são observações e não sustentam um ranking estável.',
            '### Síntese para configuração física',
            'Para igualdade única, hash primário ou hash secundário no heap evita a varredura. Para faixas pequenas, B+ pode compensar mesmo com dados dispersos. Para faixas amplas, o heap com índice secundário pode fazer mais leituras que um scan; a B+ primária pelo campo mantém vantagem por localidade. Manter uma segunda cópia agrupada exige contabilizar espaço e reconstrução, não apenas o ganho de leitura. Os ensaios de manutenção mostram por que dimensionar o hash só para a carga inicial pode provocar overflow depois de inserções.',
            'No buffer, 32 páginas é a configuração avaliada, não um tamanho universalmente ótimo. Use o comparativo LRU/FIFO acima junto com o padrão de reuso. Nas junções, a relação menor, a ordem disponível e a memória de trabalho orientam a escolha. Os testes funcionais e de estresse sustentam os contratos nos casos exercitados; não substituem a comparação de custos nem autorizam extrapolar desempenho para bases maiores sem nova medição.']
    update(ROOT/'docs/RELATORIO_TECNICO.md','RESULTADOS_ATUAIS','\n\n'.join(out))
    validation='''A execução desta revisão registrou **168 testes aprovados**, **1.440 medições de seleção**, **1.080 medições de junção**, **128 linhas de ocupação por arquivo/fase** e **20 casos de manutenção em 60 estados**. Todas as etapas terminaram com código de saída zero. Os resultados experimentais são conferidos com SQLite; as campanhas de consulta verificam também contadores e pins. Os cenários de junção verificam cleanup e o limite lógico de build.

[Saída completa da suíte](../results/pos_merge_2026_12_01/suite_execucao.txt) · [Seleções](../results/pos_merge_2026_12_01/selecoes_execucao.txt) · [Junções](../results/pos_merge_2026_12_01/juncoes_execucao.txt) · [Manutenção](../results/pos_merge_2026_12_01/manutencao_execucao.txt) · [Manifesto](../results/pos_merge_2026_12_01/manifesto.json).

Para repetir, use `python tests/revalidar_pos_merge.py --saida results/nova_revalidacao`. O destino deve ser novo. Essa validação do código integrado não reexecuta todas as versões brutas históricas: os resultados de antes/depois das seis frentes continuam associados às suas próprias cargas e logs.'''
    update(ROOT/'docs/RELATORIO_IA.md','VALIDACAO_ATUAL',validation)
    raw6=subprocess.check_output(['git','show','4b70881:partition_hash_join/core.py'],cwd=ROOT).decode('utf-8')
    raw6path=ROOT/'docs/ia/revisao_pos_merge/phj_primeiro_commit.py.txt'
    raw6path.write_text(raw6,encoding='utf-8')
    fragments=[
        ('Frente 1: procurar vaga a cada inserção','docs/ia/frente1/codigo_bruto_v1/heap.py','        for blk in range(1, b.fm.nblocks(self.arquivo)):',8,
         'Esse laço começa no primeiro bloco para cada inserção. Com o arquivo crescendo, a busca pode visitar muitas páginas já cheias; a carga acumulada tende ao comportamento quadrático em número de páginas. A lista persistente de páginas com vaga elimina essa procura na versão revisada. A medição de 239.440 para 0 leituras se refere à carga descrita na seção 8, não a qualquer operação do heap.'),
        ('Frente 2: escrita sem validar todo o domínio','arvore_b/ia_bruto/bplustree.py','        recs.insert(pos, rec)',6,
         'O contador e a lista local mudam antes da serialização, e a liberação do pin ocorre depois da escrita. Uma falha de serialização nesse ponto pode impedir o unpin e deixar metadados inconsistentes. A revisão passou a validar tipo e faixa antes de alterar páginas e a usar contexto que libera o pin mesmo em exceções. O caso de estresse com entradas inválidas é a evidência; este recorte isolado não substitui a leitura do método inteiro.'),
        ('Frente 3: percorrer a cadeia de overflow','docs/ia/core_v1.py','    def _chain(self, key):',6,
         'O bruto já percorre o próximo bloco até o fim da cadeia. Busca e remoção em overflow foram exercitadas nos seis testes iniciais. Aqui a revisão confirma um comportamento correto, sem inventar um defeito inicial para produzir uma comparação favorável. A integração posterior testa o contrato com buffer e arquivos reais.'),
        ('Frente 4: None contorna a validação','docs/ia/frente4/codigo_bruto_v1/indice_bmais/core.py','    def _entries(self, limite=None, operador=None):',8,
         'Quando limite era None, a validação era pulada e o percurso podia devolver todos os registros. O reprodutor preservado registra duas falhas de ValueError não lançado. A versão atual exige limite e operador, valida a chave e rejeita None. O mesmo reprodutor passou; os logs antes e depois estão vinculados na seção 2.'),
        ('Frente 5: confundir registros com páginas','docs/ia/frente5/codigo_bruto_v1/juncoes/nested_loop.py','        limite = (self.M - 2) * REGISTROS_POR_PAGINA',8,
         'O limite assume páginas cheias. Depois de exclusões, juntar poucos registros pode exigir guardar referências de muitas páginas, excedendo a área reservada. A revisão conta páginas do lote e usa max_paginas_lote para verificar o orçamento. Os casos também avaliam corridas desnecessárias, temporários e custo teórico; cinco falhas passaram a zero no mesmo reprodutor.'),
        ('Frente 6: primeiro estado preservado no Git','docs/ia/revisao_pos_merge/phj_primeiro_commit.py.txt','    def _smaller(',3,
         'Este fragmento vem do commit 4b70881, blob 7dc3615a4e94707e8615f2931e852f5d446628c5, e já contém o desempate por registros. O relato da frente descreve uma política anterior que escolhia 70 em vez de 65 registros quando as partições empatavam em páginas. Essa versão anterior e sua saída falha não estão preservadas neste commit. Portanto, o trecho comprova a solução versionada, mas não serve como código bruto defeituoso nem como evidência executável de antes/depois desse caso. Essa lacuna permanece explícita.'),
    ]
    parts=[]; hashes={}
    for title,path,needle,count,explanation in fragments:
        content=(ROOT/path).read_text(encoding='utf-8'); lines=content.splitlines()
        begin=next(i for i,line in enumerate(lines) if needle in line)
        snippet='\n'.join(lines[begin:begin+count])
        sha=hashlib.sha256(content.replace('\r\n','\n').encode()).hexdigest()
        hashes[path]=sha
        rel='../'+path if path.startswith('arvore_b/') else path.removeprefix('docs/')
        parts += [f'### {title}',f'Fonte: [{path}]({rel}), linhas {begin+1} a {begin+count}. SHA-256 (LF): `{sha}`.',f'```python\n{snippet}\n```',explanation]
    update(ROOT/'docs/RELATORIO_IA.md','FRAGMENTOS_BRUTOS','\n\n'.join(parts))
    (ROOT/'docs/ia/revisao_pos_merge/fragmentos_sha256.json').write_text(json.dumps(hashes,ensure_ascii=False,indent=2),encoding='utf-8')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,4.5),layout='constrained')
    for i,(label,lo,hi,value) in enumerate(plotted):
        ax.plot([lo,hi],[i,i],color='#b5c9d2',linewidth=7,solid_capstyle='round')
        ax.scatter(value,i,color='#007f79',zorder=3,s=45)
        ax.annotate(f'  {value}',(value,i),fontsize=9,xytext=(4,7),textcoords='offset points')
    ax.set_yticks(range(len(plotted)),[p[0] for p in plotted]);ax.invert_yaxis()
    ax.set_xscale('log');ax.set_xlabel('Leituras físicas (blocos), escala logarítmica')
    ax.set_title('Faixa clara: estimativa mínima e máxima | ponto: medição')
    ax.grid(axis='x',alpha=.2)
    fig.savefig(ROOT/'docs/figuras/selecoes_estimativas_atual.png',dpi=180)
    plt.close(fig)
    print('Resumos conferidos. Políticas LRU/empate/FIFO:',sc,jc)


if __name__=='__main__':
    main()
