# Relatório técnico da Frente 6 — campanha integrada do PHJ

## Integração comparativa posterior: Block Nested Loop e Sort-Merge

Esta atualização usa os arquivos existentes
`results/phj_campanha_integrada.csv`, `results/frente5_campanha.csv` e seus
resumos, sem alterar as medições originais. Os operadores da Frente 5 estão
em `juncoes/nested_loop.py` e `juncoes/sort_merge.py`; os adaptadores em
`bancada/frente5.py` expõem `JoinRequest → JoinExecution`, caminhos efetivos e
estimativas próprias. A CLI geral `bancada.phj` aceita os três algoritmos por
JSON. O histórico de pendências ao fim deste documento é anterior à integração.

Ambas as campanhas usaram seed 42, 32 páginas de buffer, 16 páginas de
trabalho, LRU/FIFO, três tamanhos, 11 layouts e três repetições. Cada campanha
comparou as seis colunas **com multiplicidade** ao SQLite antes da região
cronometrada. `python -m bancada.comparar_campanhas` verificou 66 configurações
comuns e 594 linhas `ok`: por configuração, contagem e checksum coincidem nas
nove execuções, e todas terminaram com flush, zero pins e temporários limpos.
A suíte completa passou com 137 testes (saída em
`docs/ia/frente6/testes_integracao_tres_joins.txt`). A validação nova cobre
os 11 layouts em LRU/FIFO para os dois joins da Frente 5, incluindo B+ e Hash
reais; a CLI foi exercitada com os três operadores.

E/S física medida pelo Buffer Pool; cada célula é **medida (estimada)** nas
três repetições. Exemplos selecionados, sem agregar organizações diferentes:

| Tamanho Aluno × Inscrição | Join | Heap/Heap LRU | Heap/Heap FIFO | B+/B+ LRU | B+/B+ FIFO |
|---|---|---:|---:|---:|---:|
| 248 × 248 | PHJ | 50 (48) | 50 (48) | 50 (48) | 50 (48) |
| 248 × 248 | BNL | 16 (16) | 16 (16) | 16 (16) | 16 (16) |
| 248 × 248 | SMJ | 16 (16) | 16 (16) | 16 (16) | 16 (16) |
| 248 × 3.968 | PHJ | 410 (408) | 424 (408) | 410 (408) | 424 (408) |
| 248 × 3.968 | BNL | 136 (136) | 136 (136) | 136 (136) | 136 (136) |
| 248 × 3.968 | SMJ | 406 (392) | 406 (392) | 136 (136) | 136 (136) |
| 3.968 × 3.968 | PHJ | 1.264 (768) | 1.200 (768) | 1.268 (768) | 1.218 (768) |
| 3.968 × 3.968 | BNL | 1.408 (1.408) | 1.408 (1.408) | 1.408 (1.408) | 1.408 (1.408) |
| 3.968 × 3.968 | SMJ | 832 (768) | 832 (768) | 256 (256) | 256 (256) |

O BNL escolhe o menor lado externo e sua fórmula é
`B_externo + ceil(B_externo/(M−2)) × B_interno`; as leituras medidas coincidiram
com essa base nesses exemplos. O SMJ pula a ordenação quando as duas B+
primárias entregam folhas pela chave de junção: no maior B+/B+ foram 256 E/S,
sem escrita temporária. Em Heap/Heap maior, as corridas e o merge parcial
explicam o desvio de 64 E/S acima da fórmula base do SMJ. A diferença entre
PHJ medido e estimado no maior par inclui reparticionamento, temporários e
metadados, conforme evidência detalhada abaixo. Índice secundário disponível
continua registrado mesmo quando o algoritmo varre a relação.

O CV temporal excedeu 5% em **20/66** grupos PHJ, **30/66** BNL e **37/66**
SMJ. Os grupos não foram filtrados. Os tempos das campanhas foram obtidos em
execuções separadas, sem esvaziar cache do sistema operacional nem `fsync`;
essas medidas não sustentam uma classificação temporal geral dos operadores.
Os cenários B+ secundária NOT UNIQUE de Inscrição e clustering continuam fora
dos 11 layouts disponíveis.

Como confirmação independente da integração, a campanha Frente 5 foi
**reexecutada nesta branch** em `results/frente5_integracao_validada.csv` (mais
`_metricas.csv`, `_resumo.csv`, `_configs.json`): 396 medições `ok`, 396
validações SQLite, E/S medida e estimada idênticas nos 132 grupos da campanha
anterior. A checagem cruzada com o CSV PHJ confirmou novamente os 66 grupos
e as 594 saídas. Nesta reexecução, o CV > 5% ocorreu em **54/66** grupos BNL
e **45/66** SMJ; a diferença entre sessões evidencia a sensibilidade temporal
da medição, sem mudar o resultado lógico ou a E/S desta matriz.

```powershell
python -m unittest discover -v *> docs/ia/frente6/testes_integracao_tres_joins.txt
python -m bancada.campaign
python -m bancada.campaign_frente5
python -m bancada.comparar_campanhas
python -m bancada.graficos_frente5
python -m bancada.campaign_frente5 --output results/frente5_integracao_validada.csv --metrics results/frente5_integracao_validada_metricas.csv --summary results/frente5_integracao_validada_resumo.csv --configs results/frente5_integracao_validada_configs.json
python -c "from bancada.comparar_campanhas import check; print(check(['results/phj_campanha_integrada.csv','results/frente5_integracao_validada.csv']))"
```

Gráficos comparativos existentes:
`results/charts/frente5_estimado_x_medido.svg` e
`results/charts/frente5_grande_grande_organizacoes.svg`. Os CSVs brutos,
configurações e resumos de cada campanha ficam em `results/`.

## Escopo e rastreabilidade

Fonte exclusiva desta análise: `results/phj_campanha_integrada.csv` e `results/phj_campanha_integrada_resumo.csv`. Os CSVs anteriores permanecem como histórico e não são misturados aos números abaixo.
Comando executado: `python -m bancada.campaign`. Configurações exatas: `results/phj_campanha_integrada_configs.json`.
198 medições; 66 configurações; 198 válidas, 66 grupos com três repetições; 20 grupos com CV acima de 5%.

Aluno(id, dre, faixa_cr) e Inscrição(id, aluno_id, turma_id): mesmos dados lógicos por cardinalidade em todas as organizações; seed 42. Tamanhos 248 × 248, 248 × 3.968, 3.968 × 3.968; Buffer Pool 32 páginas, orçamento PHJ 16, LRU/FIFO.

## Contrato e medição

`JoinRequest → JoinExecution`: a requisição contém relações, chaves (Aluno.id = Inscrição.aluno_id), Buffer Pool, orçamento e opções; a execução devolve um iterador de pares de bytes na ordem R/S e `specific_metrics()` consultável após consumo. `measure_join()` esfria o buffer e zera contadores antes do cronômetro, consome o gerador completamente, calcula contagem e checksum independente da ordem, fecha o gerador, faz flush inclusive em erro e registra E/S.
Carga de dados/índices, referência SQLite, validação por multiconjunto de seis colunas, análise e escrita dos CSVs ocorrem fora do trecho cronometrado. As 198 validações contra SQLite passaram; não restaram temporários nem páginas fixadas. O cache do SO não foi esvaziado; não há `fsync` nem medição do RSS Python.

Acesso disponível e efetivo são distintos: o PHJ particiona lendo todas as páginas de R e S; não faz busca pelo índice primário nem pelo Hash secundário UNIQUE de Aluno. `available_access_*` registra o índice, `effective_access_*` registra `scan`, `bplus_leaf_scan` ou `hash_full_scan`.

## E/S medida versus estimada

Estimativa base do adaptador PHJ: **3 × (páginas de dados R + S)**. B+ usa folhas ativas; Hash usa buckets e overflow; Heap usa páginas de dados. Essa fórmula não inclui cabeçalhos de temporários, metadados, efeitos de cache ou reparticionamentos. E/S medida = leituras físicas + escritas físicas do Buffer Pool, incluindo temporários. A diferença, por si só, não prova um defeito.

| Aluno × Inscrição | E/S estimada, intervalo | E/S medida LRU, intervalo | E/S medida FIFO, intervalo | Repartições | Fallback |
|---|---:|---:|---:|---:|---:|
| 248 × 248 | 48–60 | 50–56 | 50–56 | 0–0 | 0 |
| 248 × 3968 | 408–606 | 410–478 | 424–496 | 0–0 | 0 |
| 3968 × 3968 | 768–942 | 1264–1334 | 1171–1353 | 1–1 | 0 |

Os intervalos reúnem organizações distintas: compare linhas da mesma organização e política nas tabelas e gráficos abaixo. As 66 configurações tiveram E/S idêntica nas três repetições.
No Heap × Heap 248 × 248, estimativa 48 e medição 50, com 16 leituras/18 escritas temporárias. Em 248 × 3.968, Heap × Heap mediu 410 (LRU) e 424 (FIFO) para base 408; temporários 136/138 (LRU) e 143/145 (FIFO). Em 3.968 × 3.968, Heap × Heap mediu 1264 (LRU) e 1200 (FIFO) para base 768, com um reparticionamento e temporários 492/516 e 460/484. No Heap → Hash 248 × 3.968, a estimativa 606 excedeu a E/S medida (477 LRU, 495 FIFO), com 4.490/4.481 acertos no buffer em 4.829 requisições. A fórmula conta páginas lógicas transferidas três vezes e não representa essas retenções em cache; tampouco distingue buckets vazios. Esses contadores sustentam que materialização, releituras e reparticionamento contribuem para o desvio. Cabeçalhos temporários, escritas de metadados e efeitos de cache também entram na E/S medida, mas a campanha não isola a parcela exata de cada um. Fallback foi zero em todas as 198 execuções.

## Tabelas por tamanho, organização e política

Cada linha apresenta média de 3 tempos e E/S (constante entre repetições). “+ índice R” assinala Hash secundário UNIQUE disponível em Aluno, mas não usado no join.

### 248 × 248

![E/S medida e estimada, 248 × 248](../results/charts/phj_integrado/io_248_248.svg)

| R → S | Política | Caminho efetivo R / S | Média (ms) | CV % | E/S medida | Estimada | Δ E/S | Repart. | Fallback |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| bplus → bplus | FIFO | bplus_leaf_scan / bplus_leaf_scan | 4.446 | 4.73 | 50 | 48 | +2 | 0 | 0 |
| bplus → bplus | LRU | bplus_leaf_scan / bplus_leaf_scan | 4.569 | 2.09 | 50 | 48 | +2 | 0 | 0 |
| bplus → hash | FIFO | bplus_leaf_scan / hash_full_scan | 4.633 | 4.52 | 55 | 60 | -5 | 0 | 0 |
| bplus → hash | LRU | bplus_leaf_scan / hash_full_scan | 4.730 | 3.77 | 55 | 60 | -5 | 0 | 0 |
| bplus → heap | FIFO | bplus_leaf_scan / scan | 5.226 | 9.39 ⚠ | 50 | 48 | +2 | 0 | 0 |
| bplus → heap | LRU | bplus_leaf_scan / scan | 4.656 | 1.38 | 50 | 48 | +2 | 0 | 0 |
| hash → bplus | FIFO | hash_full_scan / bplus_leaf_scan | 4.519 | 4.33 | 51 | 48 | +3 | 0 | 0 |
| hash → bplus | LRU | hash_full_scan / bplus_leaf_scan | 4.425 | 4.40 | 51 | 48 | +3 | 0 | 0 |
| hash → hash | FIFO | hash_full_scan / hash_full_scan | 4.376 | 2.05 | 56 | 60 | -4 | 0 | 0 |
| hash → hash | LRU | hash_full_scan / hash_full_scan | 5.539 | 20.69 ⚠ | 56 | 60 | -4 | 0 | 0 |
| hash → heap | FIFO | hash_full_scan / scan | 4.467 | 16.43 ⚠ | 51 | 48 | +3 | 0 | 0 |
| hash → heap | LRU | hash_full_scan / scan | 7.986 | 13.82 ⚠ | 51 | 48 | +3 | 0 | 0 |
| heap → bplus | FIFO | scan / bplus_leaf_scan | 4.838 | 12.16 ⚠ | 50 | 48 | +2 | 0 | 0 |
| heap → bplus | LRU | scan / bplus_leaf_scan | 5.334 | 15.43 ⚠ | 50 | 48 | +2 | 0 | 0 |
| heap → bplus + índice R | FIFO | scan / bplus_leaf_scan | 4.314 | 1.38 | 50 | 48 | +2 | 0 | 0 |
| heap → bplus + índice R | LRU | scan / bplus_leaf_scan | 4.906 | 12.55 ⚠ | 50 | 48 | +2 | 0 | 0 |
| heap → hash | FIFO | scan / hash_full_scan | 4.613 | 2.11 | 55 | 60 | -5 | 0 | 0 |
| heap → hash | LRU | scan / hash_full_scan | 4.643 | 6.36 ⚠ | 55 | 60 | -5 | 0 | 0 |
| heap → hash + índice R | FIFO | scan / hash_full_scan | 4.269 | 1.58 | 55 | 60 | -5 | 0 | 0 |
| heap → hash + índice R | LRU | scan / hash_full_scan | 4.664 | 6.39 ⚠ | 55 | 60 | -5 | 0 | 0 |
| heap → heap | FIFO | scan / scan | 4.630 | 14.47 ⚠ | 50 | 48 | +2 | 0 | 0 |
| heap → heap | LRU | scan / scan | 4.486 | 3.36 | 50 | 48 | +2 | 0 | 0 |

### 248 × 3968

![E/S medida e estimada, 248 × 3968](../results/charts/phj_integrado/io_248_3968.svg)

| R → S | Política | Caminho efetivo R / S | Média (ms) | CV % | E/S medida | Estimada | Δ E/S | Repart. | Fallback |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| bplus → bplus | FIFO | bplus_leaf_scan / bplus_leaf_scan | 24.172 | 3.32 | 424 | 408 | +16 | 0 | 0 |
| bplus → bplus | LRU | bplus_leaf_scan / bplus_leaf_scan | 25.450 | 1.85 | 410 | 408 | +2 | 0 | 0 |
| bplus → hash | FIFO | bplus_leaf_scan / hash_full_scan | 24.794 | 2.01 | 495 | 606 | -111 | 0 | 0 |
| bplus → hash | LRU | bplus_leaf_scan / hash_full_scan | 24.753 | 1.22 | 477 | 606 | -129 | 0 | 0 |
| bplus → heap | FIFO | bplus_leaf_scan / scan | 24.841 | 1.32 | 424 | 408 | +16 | 0 | 0 |
| bplus → heap | LRU | bplus_leaf_scan / scan | 24.199 | 1.88 | 410 | 408 | +2 | 0 | 0 |
| hash → bplus | FIFO | hash_full_scan / bplus_leaf_scan | 24.368 | 5.52 ⚠ | 425 | 408 | +17 | 0 | 0 |
| hash → bplus | LRU | hash_full_scan / bplus_leaf_scan | 26.145 | 2.37 | 411 | 408 | +3 | 0 | 0 |
| hash → hash | FIFO | hash_full_scan / hash_full_scan | 24.976 | 2.91 | 496 | 606 | -110 | 0 | 0 |
| hash → hash | LRU | hash_full_scan / hash_full_scan | 25.289 | 3.62 | 478 | 606 | -128 | 0 | 0 |
| hash → heap | FIFO | hash_full_scan / scan | 24.252 | 2.72 | 425 | 408 | +17 | 0 | 0 |
| hash → heap | LRU | hash_full_scan / scan | 26.425 | 7.24 ⚠ | 411 | 408 | +3 | 0 | 0 |
| heap → bplus | FIFO | scan / bplus_leaf_scan | 24.596 | 3.00 | 424 | 408 | +16 | 0 | 0 |
| heap → bplus | LRU | scan / bplus_leaf_scan | 23.690 | 1.38 | 410 | 408 | +2 | 0 | 0 |
| heap → bplus + índice R | FIFO | scan / bplus_leaf_scan | 24.695 | 1.79 | 424 | 408 | +16 | 0 | 0 |
| heap → bplus + índice R | LRU | scan / bplus_leaf_scan | 24.610 | 2.85 | 410 | 408 | +2 | 0 | 0 |
| heap → hash | FIFO | scan / hash_full_scan | 24.295 | 2.93 | 495 | 606 | -111 | 0 | 0 |
| heap → hash | LRU | scan / hash_full_scan | 24.423 | 3.92 | 477 | 606 | -129 | 0 | 0 |
| heap → hash + índice R | FIFO | scan / hash_full_scan | 29.124 | 14.97 ⚠ | 495 | 606 | -111 | 0 | 0 |
| heap → hash + índice R | LRU | scan / hash_full_scan | 25.766 | 12.80 ⚠ | 477 | 606 | -129 | 0 | 0 |
| heap → heap | FIFO | scan / scan | 24.314 | 0.54 | 424 | 408 | +16 | 0 | 0 |
| heap → heap | LRU | scan / scan | 24.270 | 4.09 | 410 | 408 | +2 | 0 | 0 |

### 3968 × 3968

![E/S medida e estimada, 3968 × 3968](../results/charts/phj_integrado/io_3968_3968.svg)

| R → S | Política | Caminho efetivo R / S | Média (ms) | CV % | E/S medida | Estimada | Δ E/S | Repart. | Fallback |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| bplus → bplus | FIFO | bplus_leaf_scan / bplus_leaf_scan | 69.336 | 3.36 | 1218 | 768 | +450 | 1 | 0 |
| bplus → bplus | LRU | bplus_leaf_scan / bplus_leaf_scan | 70.764 | 7.41 ⚠ | 1268 | 768 | +500 | 1 | 0 |
| bplus → hash | FIFO | bplus_leaf_scan / hash_full_scan | 70.275 | 1.36 | 1353 | 942 | +411 | 1 | 0 |
| bplus → hash | LRU | bplus_leaf_scan / hash_full_scan | 68.121 | 1.26 | 1329 | 942 | +387 | 1 | 0 |
| bplus → heap | FIFO | bplus_leaf_scan / scan | 78.092 | 24.09 ⚠ | 1200 | 768 | +432 | 1 | 0 |
| bplus → heap | LRU | bplus_leaf_scan / scan | 84.434 | 28.78 ⚠ | 1264 | 768 | +496 | 1 | 0 |
| hash → bplus | FIFO | hash_full_scan / bplus_leaf_scan | 68.159 | 1.63 | 1189 | 768 | +421 | 1 | 0 |
| hash → bplus | LRU | hash_full_scan / bplus_leaf_scan | 66.919 | 1.72 | 1273 | 768 | +505 | 1 | 0 |
| hash → hash | FIFO | hash_full_scan / hash_full_scan | 68.056 | 2.16 | 1324 | 942 | +382 | 1 | 0 |
| hash → hash | LRU | hash_full_scan / hash_full_scan | 69.086 | 2.04 | 1334 | 942 | +392 | 1 | 0 |
| hash → heap | FIFO | hash_full_scan / scan | 65.758 | 1.23 | 1171 | 768 | +403 | 1 | 0 |
| hash → heap | LRU | hash_full_scan / scan | 73.420 | 15.33 ⚠ | 1269 | 768 | +501 | 1 | 0 |
| heap → bplus | FIFO | scan / bplus_leaf_scan | 65.718 | 1.14 | 1218 | 768 | +450 | 1 | 0 |
| heap → bplus | LRU | scan / bplus_leaf_scan | 68.689 | 1.41 | 1268 | 768 | +500 | 1 | 0 |
| heap → bplus + índice R | FIFO | scan / bplus_leaf_scan | 167.871 | 54.14 ⚠ | 1218 | 768 | +450 | 1 | 0 |
| heap → bplus + índice R | LRU | scan / bplus_leaf_scan | 70.529 | 7.35 ⚠ | 1268 | 768 | +500 | 1 | 0 |
| heap → hash | FIFO | scan / hash_full_scan | 67.120 | 3.64 | 1353 | 942 | +411 | 1 | 0 |
| heap → hash | LRU | scan / hash_full_scan | 66.040 | 0.23 | 1329 | 942 | +387 | 1 | 0 |
| heap → hash + índice R | FIFO | scan / hash_full_scan | 67.382 | 0.95 | 1353 | 942 | +411 | 1 | 0 |
| heap → hash + índice R | LRU | scan / hash_full_scan | 222.301 | 1.75 | 1329 | 942 | +387 | 1 | 0 |
| heap → heap | FIFO | scan / scan | 64.737 | 1.02 | 1200 | 768 | +432 | 1 | 0 |
| heap → heap | LRU | scan / scan | 67.989 | 4.22 | 1264 | 768 | +496 | 1 | 0 |

## Variação temporal

![Coeficiente de variação por tamanho, organização e política](../results/charts/phj_integrado/cv_tempos.svg)

20 de 66 grupos excederam 5% de CV (máximo 54.14%). Todos têm 3/3 execuções válidas. Os grupos marcados ⚠ permanecem nas tabelas; as diferenças de tempo entre organizações ou políticas não sustentam recomendações de desempenho temporal sem novas repetições e controle do ambiente. A E/S é determinística nesta campanha.

## Reproduzir e comparar futuramente

```powershell
python -m unittest discover -v
python -m bancada.campaign
python -m bancada.campaign_report
```

Evidências: CSV bruto, resumo, configurações JSON e `docs/ia/frente6/testes_campanha_integrada.txt` (saída dos testes). Os arquivos de dez repetições antigos continuam disponíveis somente para comparação histórica, sem mistura estatística.

Na campanha conjunta, reutilizar **exatamente** os dados de Aluno e Inscrição da seed 42, os três pares de tamanhos, as organizações e índices implementados, políticas LRU/FIFO, Buffer Pool 32, orçamento 16, oráculo SQLite, checksum, buffer frio e a mesma fronteira de cronômetro/flush. Registrar o caminho efetivo e o modelo de custo próprio de cada novo algoritmo.

## Escopo histórico da campanha inicial

Os itens em aberto abaixo registram o estado da campanha de 198 medições. A [campanha integrada posterior](../results/pos_merge_2026_12_01/) inclui os três operadores e configurações com índices secundários e clustering.

- [x] PHJ e adaptador `JoinRequest → JoinExecution`, Heap/B+/Hash primários, Hash secundário UNIQUE de Aluno disponível.
- [x] 198 medições válidas, SQLite por multiconjunto fora da medição, CSV bruto, resumo e gráficos por tamanho/organização/política.
- [x] E/S medida/estimada, temporários, repartição, fallback e CV registrados, inclusive CV > 5%.
- [ ] B+ secundária NOT UNIQUE de Inscrição com RIDs; cenários secundário + secundário dependem desse componente.
- [ ] Confirmar semântica e implementar índices secundários clustering antes de medir essas combinações.
- [ ] Após entrega de Block Nested Loop e Sort-Merge: inspecionar assinaturas reais; criar adaptadores sem alterar algoritmos; declarar caminhos efetivos e custos próprios.
- [ ] Validar os dois joins contra SQLite nos mesmos dados, checar pins/temporários e executar a matriz conjunta com `measure_join()`; gerar novos CSVs e análise comparativa.
