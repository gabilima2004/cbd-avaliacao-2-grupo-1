# Frente 5 — nested-loop em blocos e sort-merge

Branch `frente-5-juncoes`, criada a partir da `main` (frentes 1 e 3).
Código em `juncoes/`. Testes em `tests/test_frente5.py`. Evidências nesta pasta.

## 1. Escopo e decisões

| Item | Escolha | Por quê |
|---|---|---|
| Contrato | `join(esquerda, direita, campo, buffer, paginas_trabalho)`, como no plano. `campo` é um inteiro ou uma dupla `(campo_esquerda, campo_direita)`. | Na mestre–detalhe, a chave está no campo 0 de Aluno e no campo 1 de Inscricao. |
| Memória | M = 16 páginas de trabalho (plano). Nenhuma lista ou dicionário em Python guarda mais registros do que cabem em M páginas. | Ponto de atenção 7.1 do enunciado. |
| E/S | Só pelo buffer pool (`pin`/`unpin`/`allocate`). Os contadores vêm do buffer. | Para as contagens serem comparáveis com as outras frentes. |
| Nested-loop | Externa = a menor tabela, em lotes de M − 2 páginas; 1 página lê a interna e 1 fica para a saída. Sempre por varredura, mesmo com índice disponível. | Enunciado: três algoritmos fixos. O nested-loop em blocos não usa índice. O caminho usado fica em `last_access`. |
| Sort-merge | Ordenação externa com corridas de M páginas. O lado já ordenado pelo campo (atributo `ordem`, como na B+ primária) é lido direto. | O cenário com B+ primária tem que aparecer no custo. |
| Corridas | Arquivo temporário próprio (`juncoes/corrida.py`): páginas sequenciais, sem cabeçalho de arquivo, abertas como `kind='temp'` e descartadas no fim. | O heap tinha cabeçalho, lista de livres e uma requisição por registro (achado 3). |
| Chaves repetidas | O grupo da esquerda fica na memória livre e os registros da direita passam um a um. Se o grupo não couber, a junção lança `MemoriaInsuficiente`. | Na mestre–detalhe, o grupo é um aluno. NOT UNIQUE × NOT UNIQUE com grupo grande fica como limitação declarada, e não como resultado errado em silêncio. |

## 2. Custo estimado × medido

Buffer de 32 páginas, LRU, buffer frio, M = 16, semente 42, base do plano (8 e 128 blocos).
Fórmulas (Silberschatz):

- nested-loop: `b_ext + ceil(b_ext/(M−2)) × b_int`;
- sort-merge: `b × (2⌈log_{M−1}(b/M)⌉ + 1)` por lado (`b` se já ordenado), sem gravar o resultado.

Fonte: `bench_v2_lru.txt`. Com FIFO os números são os mesmos (`bench_v2_fifo.txt`).

| Algoritmo | Par | Livro | Medido (leituras + gravações) | Diferença |
|---|---|---|---|---|
| Nested-loop | pequena–pequena | 16 | 16 + 0 | — |
| Nested-loop | pequena–grande | 136 | 136 + 0 | — |
| Nested-loop | grande–grande | 1.408 | 1.408 + 0 | — |
| Sort-merge | pequena–pequena | 16 | 16 + 0 | Um lado fica na memória. A corrida de 8 páginas do outro nunca sai do pool de 32 páginas e é descartada sem gravar. |
| Sort-merge | pequena–grande | 392 | 270 + 136 = 406 | O livro supõe 15 páginas para cada merge. Aqui os dois lados dividem 16: as 8 páginas da tabela pequena não cabem ao lado das 8 corridas da grande + 1 de saída, então ela vira uma corrida (+8 gravações, +8 leituras). Algumas páginas ainda estão no pool quando são relidas. |
| Sort-merge | grande–grande | 768 | 544 + 288 = 832 | Mesma causa: 8 + 8 corridas + 1 saída = 17 > 16. A revisão junta só as 2 menores corridas (16 + 16 páginas: +32 leituras, +32 gravações) em vez de um passo inteiro. |
| Sort-merge, Aluno em B+ primária | grande–grande | 128 + 384 = 512 | 383 + 128 = 511 com a B+ real, na bancada (`results/frente5_campanha.csv`) | O lado ordenado não gera corridas. |

## 3. Code review do código bruto (v1)

Código bruto: `codigo_bruto_v1/` (SHA-256 em `SHA256SUMS.txt`).
Casos: `casos_falhos/casos.py`, os mesmos rodados antes (`antes_v1.txt`: 5 falhas) e depois (`depois_v2.txt`: 0 falhas).

| # | Problema na v1 | Tipo | Caso | Correção na v2 |
|---|---|---|---|---|
| 1 | O lote do nested-loop era contado em **registros** (`(M−2)×31`), não em páginas. Com páginas incompletas (heap com exclusões), um lote guardava até 31 vezes mais páginas que M − 2: memória acima do limite e menos varreduras da interna que o algoritmo real. | Memória acima da área reservada | C1: 1 varredura em vez de 20 | O lote conta páginas (`max_paginas_lote` nas métricas). |
| 2 | O sort-merge gravava uma corrida mesmo quando a tabela cabia na memória. | E/S desnecessária | C6: 34 em vez de 16 | O lado menor é preparado por último e fica na memória se couber ao lado das corridas do outro. |
| 3 | As corridas eram arquivos heap: bloco 0 de cabeçalho, lista de livres e um `pin` por **registro** inserido. | Eficiência (requisições) | C4: 17.682 requisições em vez de 832 | Arquivo de corrida sequencial com um `pin` por página. |
| 4 | A redução das corridas mandava os **dois** lados para no máximo 7 corridas: um passo de merge inteiro a mais em cada lado. | E/S desnecessária | C2: 1.298 E/S em vez de 832 | Junta só as k menores corridas que faltam para o merge final caber (aqui, 2). |
| 5 | O custo teórico informado não era o do livro (somava um passo extra e a releitura). | Medida errada | C5: 1.280 em vez de 768 | Fórmula do Silberschatz com o último merge feito junto da junção. |
| 6 | Arquivos de corrida nunca eram descartados, e o grupo de chaves repetidas não tinha limite de memória. | Vazamento / memória sem limite | testes `sem_sobras` e `grupo_grande` | `descarta()` no `finally` (vale em erro e quando o consumidor para no meio); grupo limitado, com erro explícito. |

O C3 (corridas sujas gravadas depois da junção) já passava na v1. Ele fica como teste de regressão.

## 4. Testes

```
python -m unittest tests.test_frente5 -v                   # 16 testes dos algoritmos
python -m unittest tests.test_frente5_bancada -v           # 8 testes da integração na bancada
python -m unittest discover -s tests -p "test_*.py"        # 99 testes do repositório
python tests/bench_frente5.py LRU                          # tabela do item 2
python docs/ia/frente5/casos_falhos/casos.py docs/ia/frente5/codigo_bruto_v1   # antes
python docs/ia/frente5/casos_falhos/casos.py .                                 # depois
python docs/ia/frente5/compara_v1_v2.py                    # estresse v1 x v2
```

| Grupo | O que cobre | Módulos |
|---|---|---|
| Correção | Mestre–detalhe nos 3 pares, LRU e FIFO, igual ao SQLite; lados invertidos; tabelas vazias; sem correspondência; chaves repetidas dos dois lados e negativas. | Reais (buffer e heap da frente 1) |
| Custo | Nested-loop = fórmula exata; externa é a menor; sort-merge grande–grande = 544 + 288; pequena–pequena = 16. | Reais |
| Caminho ordenado | Sort-merge pula a ordenação do lado ordenado e registra `ordered`; nested-loop registra `scan`. | Heap real embrulhado como B+ **simulada** em `test_frente5.py`; a B+ primária real da Frente 2 é testada em `test_frente5_bancada.py` |
| Robustez | Parar no meio sem sobrar página fixada nem corrida no pool; lote por páginas com páginas incompletas; grupo grande → `MemoriaInsuficiente`; argumentos inválidos. | Reais + tabela esparsa **simulada** |
| Estresse | 3.968 × 3.968 com M = 3, 4 e 5 e FIFO (dezenas de lotes, corridas e merges parciais), memória máxima ≤ M; pool de só 6 páginas, com corridas expulsas e relidas. | Reais |

Estresse v1 × v2 (`estresse_v1_v2.txt`, sort-merge, leituras + gravações / requisições):

| Par | M | v1 | v2 |
|---|---|---|---|
| grande–grande | 16 | 768 + 530 / 17.682 | 544 + 288 / 832 |
| grande–grande | 4 | 1.536 + 1.380 / 43.876 | 1.320 + 1.064 / 2.384 |
| pequena–grande | 16 | 399 + 274 / 9.122 | 270 + 136 / 408 |
| pequena–pequena | 16 | 16 + 18 / 562 | 16 + 0 / 32 |

Na primeira bateria, um teste falhou por defeito do próprio teste: cada subcaso reabria o mesmo arquivo `aluno` e somava registros. Corrigi o teste (pasta nova por medição), e não o resultado esperado.

## 5. Integração

- **B+ primária (frente 2):** o sort-merge espera que a tabela ordenada tenha o atributo `ordem` (campo pelo qual `scan_pages()` sai em ordem) e `data_blocks`. Na bancada, a B+ real chega como `BPlusPrimarySource`; o adaptador (`bancada/frente5.py`) confere `tree.key_idx` e marca o lado como ordenado. Testado em `tests/test_frente5_bancada.py` e na campanha (B+ × B+ grande–grande: 256 transferências, nenhuma gravação).
- **Descarte de temporários:** a corrida usa `buffer.remove_file`, que a Frente 6 acrescentou ao buffer na `main`. Se ele não existir, tira os quadros do pool diretamente.
- **Bancada (frente 6):** cada algoritmo expõe `nome`, `stats` (com `custo_teorico`) e `last_access`, que é o que a bancada precisa para o CSV.
- Hash primário e índices secundários não mudam nenhum dos dois algoritmos: o nested-loop sempre varre, e o sort-merge só aproveita leitura já ordenada.

## 6. Trecho para o POST_MORTEM.md

> **Frente 5 — junções.** A primeira versão da IA dava o resultado certo (igual ao SQLite) nos três pares de tabelas. O defeito estava no custo, não no resultado. Os testes funcionais passavam; foi a comparação com a fórmula do livro que mostrou o problema. O sort-merge fazia 1.298 transferências onde o livro prevê 768, porque gravava corridas desnecessárias e fazia um passo de merge a mais nos dois lados. Ele também fazia 17.682 requisições ao buffer, uma por registro, por usar o heap como arquivo de corrida. O nested-loop contava o lote em registros e, com páginas incompletas, passava da área reservada. A versão revisada fica em 832 transferências: a diferença para o livro vem de os dois lados dividirem as 16 páginas no merge final, o que o livro não considera. O nested-loop bate exatamente com a fórmula. Não foi testado: NOT UNIQUE × NOT UNIQUE com grupos maiores que a memória livre (gera erro explícito) e o cenário com índice secundário nas duas tabelas, que depende da B+ secundária. Com a B+ primária real, na bancada, o sort-merge pula a ordenação: B+ × B+ grande–grande custa 256 transferências, o menor valor da campanha.

## 7. Para conferir

**Comando:** `python -m unittest tests.test_frente5 -v`. Procure `Ran 16 tests` e `OK`.

**Trecho para explicar** (`juncoes/sort_merge.py`, redução das corridas):

```python
excesso = esq.paginas_no_merge() + dir_.paginas_no_merge() + 1 - self.M
...
k = min(excesso + 1, self.M - 1, len(lado.corridas))
grupo, resto = lado.corridas[:k], lado.corridas[k:]
nova = self._grava(heapq.merge(*(c.le() for c in grupo), key=lado.k))
```

O merge final precisa de uma página por corrida, mais uma de saída. Se passar de M, junta só as corridas que faltam: juntar k corridas reduz a contagem em k − 1.

## Atualização de integração na bancada geral (29/11/2026)

O registro de adaptadores da CLI `bancada.phj` agora aceita
`block_nested_loop_join`, `sort_merge_join` e `partition_hash_join` via JSON,
preservando o comando antigo Heap/Heap PHJ. O teste da bancada cobre os 11
layouts disponíveis em LRU e FIFO para os dois joins desta frente e verifica
os três algoritmos na CLI. A suíte completa atual passou com 137 testes; a
saída está em `docs/ia/frente6/testes_integracao_tres_joins.txt` (substitui as
contagens históricas de 8/99 testes nesta revisão).

`python -m bancada.comparar_campanhas` conferiu os CSVs brutos de PHJ e desta
frente: 66 configurações comuns, 594 medições `ok`, mesmas contagens e
checksums em cada grupo de nove repetições, zero pins e temporários ao final.
Cada campanha também validou os multiconjuntos completos de seis colunas
contra SQLite fora do cronômetro. Os valores comparativos de E/S, a variação
temporal e os comandos estão em `docs/RESULTADOS_PARTITION_HASH_JOIN.md`.
Uma reexecução em `results/frente5_integracao_validada.csv` e seus arquivos
associados confirmou 396 comparações SQLite, 132 grupos com mesma E/S e
estimativa do CSV original, e CV > 5% em 54 grupos BNL e 45 SMJ nesta sessão.
