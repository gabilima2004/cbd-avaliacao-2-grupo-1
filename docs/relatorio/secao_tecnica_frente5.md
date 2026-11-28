# Seção técnica — Frente 5: nested-loop em blocos e sort-merge

## 1. Escopo

Esta parte implementa dois dos três algoritmos de junção pedidos no enunciado (seção 5.1): o nested-loop em blocos e o sort-merge com ordenação externa. Os dois seguem o contrato do plano, `join(esquerda, direita, campo, buffer, paginas_trabalho)`, e toda leitura e gravação passa por `buffer.pin`/`unpin`/`allocate` da Frente 1, inclusive as corridas temporárias. Os algoritmos estão em `juncoes/`, os adaptadores para a bancada da Frente 6 em `bancada/frente5.py` e a campanha em `bancada/campaign_frente5.py`.

## 2. Opções adotadas

| Item | Escolha | Justificativa |
|---|---|---|
| Memória da junção | M = 16 páginas de trabalho, dentro do buffer pool de 32 | Padrão do grupo. Nenhuma lista ou dicionário em Python guarda mais registros do que cabem em M páginas (ponto de atenção 7.1). |
| Nested-loop: papéis | Externa = a tabela com menos páginas; lote de até M − 2 = 14 páginas; 1 página para a interna e 1 para a saída | Com a menor por fora, a interna é varrida menos vezes. O lote é contado em páginas, não em registros (achado 1 do code review). |
| Nested-loop: acesso | Sempre varredura, mesmo com índice disponível | O nested-loop em blocos não usa índice; o caminho usado fica registrado. |
| Sort-merge: passo 0 | Corridas de até M = 16 páginas, ordenadas em memória | Fórmula do livro. O lado menor fica só na memória, sem gravar, se couber ao lado do que o outro lado usa no merge final (achado 2). |
| Sort-merge: merge final | Uma página por corrida + 1 de saída. Se passar de M, junta só as menores corridas que faltam, e não um passo inteiro | Evita um passo de merge a mais nos dois lados (achado 4). |
| Sort-merge: entrada ordenada | Lado em B+ primária cuja chave é o campo da junção é lido direto pelas folhas, sem corridas | Aproveita a organização primária; é o único algoritmo do grupo que tira proveito dela. |
| Corridas | Arquivo temporário sequencial (`juncoes/corrida.py`), `kind='temp'`, sem cabeçalho nem lista de livres, um `pin` por página; removido no fim, também em erro | O heap como corrida fazia um `pin` por registro (achado 3). |
| Chaves repetidas | O grupo da esquerda com a mesma chave fica na memória livre; a direita passa registro a registro. Grupo maior que a memória livre lança `MemoriaInsuficiente` | Na mestre–detalhe o grupo é um aluno. NOT UNIQUE × NOT UNIQUE com grupo grande fica como limitação declarada. |
| Saída | Não materializada; contada pela bancada (contagem + checksum) | Política comum a todos os joins da bancada (Frente 6). |

## 3. Integração na bancada

Os adaptadores `BlockNestedLoopJoinAdapter` e `SortMergeJoinAdapter` implementam `execute(JoinRequest) -> JoinExecution`, `access_paths()` e `estimate_io()`, como pede `docs/BANCADA_EXPERIMENTAL.md`. Não geram dados, não zeram o buffer, não cronometram e não escrevem CSV.

A B+ primária da Frente 2 chega à bancada como `BPlusPrimarySource`. O adaptador do sort-merge verifica a chave da árvore (`tree.key_idx`): se é o campo da junção, marca o lado como ordenado. Isso vale para Aluno em B+ por `aluno_id` e também para Inscrição em B+, cuja chave é `aluno_id` com desempate por `inscricao_id`. Hash primário não conta como ordenado.

Testes: `python -m unittest tests.test_frente5_bancada -v` (8 testes): resultado igual ao SQLite em 7 layouts × LRU/FIFO para os dois algoritmos, a B+ real reconhecida como ordenada (grande–grande B+ × B+: 0 gravações), e os números de referência da Frente 5 repetidos dentro da bancada. A suíte inteira: `python -m unittest discover -s tests -p "test_*.py"`, 99 testes, OK.

## 4. Campanha

Comando: `python -m bancada.campaign_frente5`. Mesma matriz da campanha do partition-hash join: 11 combinações de organização e acesso × 3 pares de tamanho × LRU e FIFO × 3 repetições, para cada algoritmo. Total: 396 medições em 132 configurações. Antes de cada medição, fora do cronômetro, o próprio algoritmo é comparado com o SQLite (multiconjunto das seis colunas): 396 comparações, todas iguais. Buffer frio e contadores zerados a cada repetição.

Arquivos: `results/frente5_campanha.csv` (medições, colunas da bancada), `results/frente5_campanha_metricas.csv` (lotes, varreduras, corridas e merges por medição), `results/frente5_campanha_resumo.csv` (grupos com CV) e `results/frente5_campanha_configs.json`.

Base: 248 e 3.968 registros, semente 42, Aluno ⋈ Inscrição por `aluno_id`. Páginas de dados: heap e B+ têm 8 e 128 páginas; o hash de Aluno também; o hash de Inscrição por `aluno_id` (chave repetida) tem 12, 194 (pequena–grande) e 186 (grande–grande) páginas, por causa dos buckets de overflow.

Relação com os cenários do enunciado (5.1): heap × heap = sem índice (a); um lado em B+ ou hash = primária e sem índice (b); os dois lados em B+ ou hash = primária nas duas (c); Aluno em heap com hash secundário UNIQUE e Inscrição em B+ ou hash = primária e secundário (d). O cenário (e) depende da B+ secundária NOT UNIQUE, que ainda não existe no repositório.

A E/S foi idêntica nas três repetições de todas as 132 configurações. O tempo de relógio passou de 5 % de CV em 67 delas (execuções de milissegundos); a análise usa a E/S.

## 5. Custo estimado × medido

Fórmulas (Silberschatz), com b = páginas de dados de cada lado:

- nested-loop: `b_ext + ⌈b_ext / (M − 2)⌉ × b_int`;
- sort-merge: `b × (2⌈log_{M−1}(b/M)⌉ + 1)` por lado, ou `b` se o lado já está ordenado; sem gravar o resultado.

Valores com LRU, em blocos transferidos (leituras + gravações). Com FIFO os valores são iguais, exceto em três configurações do sort-merge em pequena–grande com Inscrição em hash, que têm 1 bloco a menos.

### Pequena–pequena (8 × 8 páginas)

| Aluno | Inscrição | Nested-loop livro / medido | Sort-merge livro / medido |
|---|---|---|---|
| heap | heap | 16 / 16 | 16 / 16 |
| B+ | heap, B+ | 16 / 16 | 16 / 16 |
| heap | B+ | 16 / 16 | 16 / 16 |
| hash | heap, B+ | 16 / 17 | 16 / 17 |
| heap, B+ | hash | 20 / 21 | 20 / 21 |
| hash | hash | 20 / 22 | 20 / 22 |

As duas tabelas cabem nas 16 páginas: os dois algoritmos leem cada página uma vez e não gravam nada. O +1 do hash é o bloco 0 (cabeçalho), que `scan_pages()` do hash lê a cada varredura e a fórmula não conta.

### Pequena–grande (8 × 128 páginas)

| Aluno | Inscrição | Nested-loop livro / medido | Sort-merge livro / medido |
|---|---|---|---|
| heap | heap | 136 / 136 | 392 / 406 |
| B+ | heap | 136 / 136 | 392 / 390 |
| qualquer | B+ | 136 / 136 (137 com hash) | 136 / 136 (137 com hash) |
| hash | heap | 136 / 137 | 392 / 407 |
| heap, B+, hash | hash | 202 / 203 a 204 | 590 / 471 a 487 |

- O nested-loop é o melhor neste par: Aluno inteira cabe no lote de 14 páginas, então Inscrição é varrida uma vez.
- Sort-merge heap × heap, 406 em vez de 392: o livro supõe 15 páginas para cada merge. Aqui os dois lados dividem as 16: as 8 páginas de Aluno não cabem ao lado das 8 corridas de Inscrição + 1 de saída, e Aluno vira uma corrida (+8 gravações, +8 leituras), menos algumas páginas que ainda estão no pool quando são relidas.
- Com Inscrição em B+, o sort-merge não ordena Inscrição e iguala o nested-loop (136).
- Com Inscrição em hash, o medido fica abaixo do livro: a fórmula usa as 194 páginas do hash, muitas quase vazias, mas as corridas são gravadas compactas (135 a 143 páginas).

### Grande–grande (128 × 128 páginas)

| Aluno | Inscrição | Nested-loop livro / medido | Sort-merge livro / medido |
|---|---|---|---|
| heap | heap | 1.408 / 1.408 | 768 / 832 |
| hash | heap | 1.408 / 1.409 | 768 / 833 |
| B+ | heap | 1.408 / 1.408 | 512 / 511 |
| heap, hash | B+ | 1.408 / 1.408 a 1.409 | 512 / 511 a 512 |
| **B+** | **B+** | 1.408 / 1.408 | **256 / 256** |
| heap, hash | hash | 1.988 / 1.998 a 1.999 | 942 / 915 a 916 |
| B+ | hash | 1.988 / 1.998 | 686 / 579 |

- O nested-loop bate com a fórmula: 128 + ⌈128/14⌉ × 128 = 1.408. Com Inscrição em hash, a interna tem 186 páginas e é varrida 10 vezes; cada varredura lê também o cabeçalho (+10).
- Sort-merge heap × heap, 832 em vez de 768: 8 corridas de cada lado + 1 de saída = 17 páginas, e só há 16. A revisão junta só as 2 menores corridas (+32 leituras e +32 gravações), em vez de um passo inteiro nos dois lados.
- Um lado em B+ tira esse lado da ordenação: 128 + 384 = 512, e o problema das 17 páginas desaparece (8 corridas + 1 + 1 = 10).
- **B+ primária nas duas tabelas é o melhor resultado de toda a campanha: 256 transferências, só a leitura das folhas, nenhuma gravação.**

![Custo estimado × medido, heap × heap](../../results/charts/frente5_estimado_x_medido.svg)

## 6. Comparação com o partition-hash join (Frente 6)

Mesma bancada, mesmos dados, LRU. Fonte do PHJ: `results/phj_campanha_integrada_resumo.csv`.

| Par | Organização | Nested-loop | Sort-merge | PHJ |
|---|---|---|---|---|
| pequena–pequena | heap × heap | 16 | 16 | 50 |
| pequena–grande | heap × heap | **136** | 406 | 410 |
| pequena–grande | B+ × B+ | **136** | **136** | 410 |
| grande–grande | heap × heap | 1.408 | **832** | 1.264 |
| grande–grande | B+ × B+ | 1.408 | **256** | 1.268 |
| grande–grande | hash × hash | 1.999 | **916** | 1.334 |

![Grande–grande por organização](../../results/charts/frente5_grande_grande_organizacoes.svg)

Os dois gráficos são gerados por `python -m bancada.graficos_frente5`, a partir dos resumos da campanha.

## 7. LRU × FIFO

Nos dois algoritmos da Frente 5 a política quase não muda a E/S: nenhuma diferença no nested-loop e diferença de 1 bloco em 3 das 66 configurações do sort-merge. Motivo: o nested-loop lê a interna em varredura sequencial maior que o pool, sem reuso; e o sort-merge escreve e lê cada corrida uma vez, em ordem. Sem reuso, LRU e FIFO expulsam as mesmas páginas. No PHJ, as duas políticas diferem (por exemplo, 1.264 × 1.200 em grande–grande heap).

## 8. Código bruto da IA × código refatorado

Seis achados, com casos que falham na v1 e passam na v2, estão em `docs/ia/frente5/` (revisão, casos falhos e estresse). Resumo do estresse (sort-merge, leituras + gravações / requisições ao buffer):

| Par | M | v1 | v2 |
|---|---|---|---|
| grande–grande | 16 | 768 + 530 / 17.682 | 544 + 288 / 832 |
| grande–grande | 4 | 1.536 + 1.380 / 43.876 | 1.320 + 1.064 / 2.384 |
| pequena–grande | 16 | 399 + 274 / 9.122 | 270 + 136 / 408 |
| pequena–pequena | 16 | 16 + 18 / 562 | 16 + 0 / 32 |

## 9. Recomendações de configuração (parte da Frente 5)

- **Uma tabela cabe nas 16 páginas de trabalho:** nested-loop em blocos, com a pequena por fora. Custa uma leitura de cada tabela (136), qualquer que seja a organização.
- **As duas tabelas são grandes e estão em B+ primária pelo campo da junção:** sort-merge, que só lê as folhas (256). É o menor custo medido na campanha.
- **Só uma das grandes está em B+ pelo campo da junção:** sort-merge (512), que ordena só o outro lado.
- **Nenhuma em B+ pelo campo da junção:** sort-merge (832 em heap) ainda fica abaixo do nested-loop (1.408) e do PHJ (1.264) com 16 páginas.
- **Hash primário pelo campo da junção não ajuda nenhum dos dois:** o hash não entrega ordem e tem mais páginas por causa do overflow; os dois algoritmos ficam mais caros que em heap.
- **Política do buffer:** indiferente para estes dois algoritmos; manter LRU como base.

## 10. Limitações

- NOT UNIQUE × NOT UNIQUE com um grupo de chaves iguais maior que a memória livre gera `MemoriaInsuficiente`, em vez de resultado errado. A mestre–detalhe não chega a esse caso.
- O cenário (e), com índice secundário nas duas tabelas, depende da B+ secundária NOT UNIQUE, ainda não implementada no repositório.
- Os dois algoritmos não usam índice secundário: o nested-loop em blocos sempre varre e o sort-merge só aproveita ordem física. Nos layouts com hash secundário em Aluno, o acesso efetivo é a varredura.
- O tempo de relógio não ficou abaixo de 5 % de CV em metade das configurações; a conclusão se apoia na contagem de blocos, que não variou entre repetições.
