# Frente 2 – Organização primária em Árvore B+

*Seção da Frente 2 para o relatório técnico do grupo. Os números vêm de `arvore_b/resultados/selecoes_frente2.csv` (gerado por `python -m arvore_b.medicoes`) e de `arvore_b/resultados/estresse_fase4.csv`.*

## 1. Escopo

A Frente 2 implementa o arquivo de dados com **organização primária em Árvore B+**: os registros completos ficam nas folhas, ordenados pelo campo de ordenação, em duas variantes:

- **UNIQUE:** campo-chave sem repetição (ex.: `Aluno.aluno_id`, `Aluno.dre`);
- **NOT UNIQUE:** campo com repetição (ex.: `Aluno.faixa_cr`, `Inscricao.aluno_id`).

Ela oferece busca por igualdade, busca por faixa (`<`, `<=`, `>`, `>=`) e leitura em ordem por meio da interface comum do grupo (`scan_pages`, `find_equal`, `find_range`), além das operações registro a registro (Open, Reset, Find, FindNext, Read, Insert, Delete, Close, Scan) e de conjunto (FindAll, FindOrdered, Reorganize, bulk_load). Todo acesso a bloco passa pelo `BufferPool` da Frente 1 (`pin`/`unpin`/`allocate`).

## 2. Esquema físico

**Arquivos de uma tabela `nome`.** São dois arquivos de blocos de 4 KiB, abertos no `FileManager` com tipos diferentes, para que as métricas separem dados e índice:

| Arquivo | Tipo (métricas) | Conteúdo |
|---|---|---|
| `nome.dat` | `data` | bloco 0 = cabeçalho; demais = folhas (registros) e blocos livres |
| `nome.idx` | `index` | nós internos e blocos livres |

**Parâmetros derivados** (bloco de 4.096 B, registro de 128 B, inteiros de 4 B):

| Parâmetro | UNIQUE | NOT UNIQUE | Conta |
|---|---|---|---|
| Registros por folha (bfr) | 31 | 31 | ⌊(4096 − 32) / 128⌋ |
| Chave no nó interno | 4 B | 8 B (chave, PK) | — |
| Fan-out | 510 | 340 | 16 + 4p + k(p − 1) ≤ 4096 |
| Mínimo por folha | 16 | 16 | ⌈31/2⌉ |
| Mínimo de filhos por nó interno | 255 | 170 | ⌈p/2⌉ |

**Layouts:**
- **Cabeçalho (bloco 0 de `.dat`):** magic `BPT+`, versão, variante, índices dos campos de ordenação e de desempate, nº de campos, tamanho do registro e do bloco, raiz, altura, nº de registros, folhas, internos, primeira folha, capacidades e mínimos, cabeça e tamanho da lista livre de cada arquivo, nomes dos campos (8 × 16 B) e máscara dos campos únicos.
- **Folha:** cabeçalho de 32 B [tipo `L`, flags, n, `next_leaf`] seguido de até 31 registros de 128 B, ordenados e contíguos.
- **Nó interno:** cabeçalho de 16 B [tipo `I`, n_chaves], área de ponteiros (4 B cada), área de chaves (4 B ou 8 B cada). O filho Pᵢ contém as chaves em [Kᵢ, Kᵢ₊₁).
- **Bloco livre:** [tipo `F`, próximo livre], com o resto zerado.

## 3. Decisões de projeto e justificativas

| # | Decisão | Escolha | Alternativa preterida | Justificativa |
|---|---|---|---|---|
| 1 | Onde ficam os registros | Completos nas folhas | Índice com folhas apontando para um heap | É a organização primária pedida; elimina um acesso por registro. |
| 2 | Registros por folha | 31 (o máximo) | Folhas com folga fixa | A mesma blocagem do heap (31), o que torna a comparação entre organizações direta: com carga a 100%, a B+ tem os mesmos blocos de dados do heap mais o nível interno. |
| 3 | Chaves repetidas | Chave composta (chave, PK) | Separadores repetidos com busca da ocorrência mais à esquerda | Toda entrada fica única: a divisão nunca é ambígua e o `Delete` remove exatamente um registro. O custo (fan-out 340 em vez de 510) não altera a altura com os nossos volumes. |
| 4 | Ponteiro para o pai | Não há; o caminho da descida fica numa pilha | Ponteiro para o pai em cada nó | Com ponteiro para o pai, dividir um nó interno obrigaria a regravar até ~255 filhos. |
| 5 | Encadeamento | Só `next_leaf` | `next` + `prev` | Nenhuma operação anda para trás (`<` e `<=` começam na primeira folha); sem `prev`, cada divisão economiza 1 gravação. |
| 6 | Busca dentro do nó | Busca binária direto na página fixada | Desempacotar o nó inteiro; busca linear | Cerca de 4× menos CPU por descida (15,8 → 3,9 µs). Entre blocos, a navegação é sempre pela descida, nunca por busca binária sobre os registros do arquivo. |
| 7 | Divisão | 50/50, propagada até a raiz | Redistribuir antes de dividir (B*) | Custo previsível e compatível com as fórmulas dos livros. |
| 8 | Remoção | Redistribuição (irmão esquerdo primeiro) ou fusão, propagada; a raiz com 1 filho é eliminada | Remoção preguiçosa | Mantém a ocupação mínima, como pede o item 3.4.3 do enunciado. |
| 9 | Carga da bancada | Bulk loading a 100% | Inserção registro a registro | Gera o mínimo de blocos e folhas contíguas. As consultas medidas só leem, então folhas cheias não têm desvantagem. |
| 10 | Blocos liberados | Lista livre por arquivo | Só alocar no fim e compactar com `Reorganize` | Sem reaproveitamento, depois da manutenção o arquivo ficava 3,7× maior (755 contra 202 blocos). O `FileManager` continua alocando só no fim; a B+ só reaproveita os próprios blocos. |
| 11 | Dados × índice | Dois arquivos (`.dat`, `.idx`) | Um arquivo com contadores próprios | Usa a separação por tipo do `BufferPool.stats()` sem a B+ precisar saber se cada pin foi acerto ou falta, e dá direto o nº de blocos de cada estrutura (indicador 6.1.1). |
| 12 | Pins | Gerenciador de contexto com `unpin` em `finally`; no máximo 3 pins simultâneos | `pin`/`unpin` manuais | Nenhuma página fica presa em caso de exceção; a árvore funciona com um buffer de apenas 4 páginas. |
| 13 | Metadados | Cabeçalho mantido em memória; gravado em `Close`/`flush`/fim do `bulk_load` | Reler o bloco 0 a cada operação | Somaria 1 leitura fixa a toda consulta e distorceria a comparação com as fórmulas. |
| 14 | Validação | O registro é validado antes de tocar em qualquer página | Validar durante a gravação | Uma inserção inválida não deixa registro fantasma nem página presa. |

**Não adotado:** a divisão assimétrica para inserção crescente. Com mínimo de ⌈31/2⌉ = 16, toda divisão precisa deixar ≥ 16 registros em cada lado, então a inserção em ordem crescente deixa as folhas ~52% cheias (248 folhas em vez de 128). A mitigação é usar `bulk_load` na carga e `Reorganize` depois da manutenção.

## 4. Ocupação de memória secundária

| Situação | Tabela | Folhas | Internos | Altura | Blocos `.dat` | Blocos `.idx` | Total |
|---|---|---|---|---|---|---|---|
| Bulk loading 100% | Pequena (248) | 8 | 1 | 2 | 9 | 1 | **10** |
| Bulk loading 100% | Grande (3.968) | 128 | 1 | 2 | 129 | 1 | **130** |
| Inserção crescente | Grande (3.968) | 248 | 1 | 2 | 249 | 1 | 250 |
| Após manutenção (20.000 ops, E1) | ~4.000 registros | — | — | 2 | — | — | **202** (8 livres) |
| Idem, sem lista livre (código bruto) | ~4.000 registros | — | — | 2 | — | — | 755 (561 livres) |

Com os volumes do plano, **a altura é sempre 2**. A árvore só ganharia um 3º nível acima de 31 × 510 = 15.810 registros com carga a 100%.

## 5. Custo estimado × medido (seleções)

**Condições:** buffer de 32 páginas, cada consulta com o buffer vazio e os contadores zerados, carga fora da medição, 3 repetições (coeficiente de variação das leituras = 0% em todas: a contagem de blocos é determinística). Notação: h = altura, b = nº de folhas, s = registros da resposta, bfr = 31. **Os resultados com LRU e com FIFO são idênticos** em todas as linhas desta tabela (ver seção 6).

| Tabela | Predicado | Organização | Acesso efetivo | s (seletiv.) | Fórmula | Estimado | Medido | Dados + índice |
|---|---|---|---|---|---|---|---|---|
| Pequena | `dre = v` (média de 100) | B+ por dre | primary:descida | 1 | h | 2 | **2** | 1 + 1 |
| Pequena | `dre = v` (média de 100) | B+ por aluno_id | scan | 1 | b/2 | 4 | **4,37** | 4,37 + 0 |
| Pequena | `faixa_cr < 1` | B+ por faixa_cr | primary:primeira_folha | 3 (1,2%) | ⌈s/bfr⌉ | 1 | **1** | 1 + 0 |
| Pequena | `faixa_cr < 1` | B+ por aluno_id | scan | 3 | b | 8 | **8** | 8 + 0 |
| Pequena | `faixa_cr < 50` | B+ por faixa_cr | primary:primeira_folha | 128 (51,6%) | ⌈s/bfr⌉ | 5 | **5** | 5 + 0 |
| Pequena | `faixa_cr < 50` | B+ por aluno_id | scan | 128 | b | 8 | **8** | 8 + 0 |
| Pequena | `aluno_id <= 2` (opcional) | B+ por aluno_id | primary:primeira_folha | 2 (0,8%) | ⌈s/bfr⌉ | 1 | **1** | 1 + 0 |
| Pequena | `aluno_id <= 124` (opcional) | B+ por aluno_id | primary:primeira_folha | 124 (50%) | ⌈s/bfr⌉ | 4 | **5** | 5 + 0 |
| Grande | `dre = v` (média de 100) | B+ por dre | primary:descida | 1 | h | 2 | **2** | 1 + 1 |
| Grande | `dre = v` (média de 100) | B+ por aluno_id | scan | 1 | b/2 | 64 | **58,3** | 58,3 + 0 |
| Grande | `faixa_cr < 1` | B+ por faixa_cr | primary:primeira_folha | 38 (0,96%) | ⌈s/bfr⌉ | 2 | **2** | 2 + 0 |
| Grande | `faixa_cr < 1` | B+ por aluno_id | scan | 38 | b | 128 | **128** | 128 + 0 |
| Grande | `faixa_cr < 50` | B+ por faixa_cr | primary:primeira_folha | 1.958 (49,3%) | ⌈s/bfr⌉ | 64 | **64** | 64 + 0 |
| Grande | `faixa_cr < 50` | B+ por aluno_id | scan | 1.958 | b | 128 | **128** | 128 + 0 |
| Grande | `aluno_id <= 39` (opcional) | B+ por aluno_id | primary:primeira_folha | 39 (1%) | ⌈s/bfr⌉ | 2 | **2** | 2 + 0 |
| Grande | `aluno_id <= 1984` (opcional) | B+ por aluno_id | primary:primeira_folha | 1.984 (50%) | ⌈s/bfr⌉ | 64 | **65** | 65 + 0 |

As faixas por scan em campo UNIQUE (`aluno_id <= …` sobre a B+ por dre) custam b = 8 / 128, como as de `faixa_cr`.

### 5.1 Explicação das diferenças

1. **Faixa que termina exatamente no fim de uma folha (+1).** `aluno_id <= 124` ocupa exatamente 4 folhas (4 × 31 = 124), e `aluno_id <= 1984` exatamente 64. Como a busca só sabe que a faixa acabou ao ver o primeiro registro que **não** satisfaz o predicado, ela lê **mais uma folha**. As fórmulas dos livros contam só os blocos que contêm a resposta. Quando a faixa acaba no meio de uma folha (`faixa_cr < 50`: 1.958 = 63 × 31 + 5), a folha de parada é a própria última folha da resposta e não há o +1.
2. **Igualdade por scan abaixo de b/2.** A fórmula b/2 é o valor **esperado** para uma posição uniforme; o medido é a média de uma amostra de 100 valores de `dre` (semente 42), cujos registros ficaram, em média, um pouco antes do meio do arquivo ordenado por aluno_id (58,3 contra 64 na grande; 4,37 contra 4 na pequena). Com 20 valores a diferença era maior (49 contra 64), o que confirma que é efeito de amostragem e não da implementação. A busca para no primeiro acerto porque `dre` é UNIQUE.
3. **Faixas `<`/`<=` sem leitura de índice.** Elas começam na primeira folha (`first_leaf`, guardada no cabeçalho), sem descer pela árvore, e por isso a parcela de índice é 0. A fórmula de índice primário dos livros (Elmasri S4; Silberschatz A5) inclui a descida (+h−1 = +1). Para `>`/`>=`, a implementação desce (por exemplo, `faixa_cr >= 50` na grande, com 2.010 registros: 1 leitura de índice + 65 de dados = (h−1) + ⌈2010/31⌉ = 66).
4. **Igualdade primária = h exatamente:** 1 leitura do nó interno (`.idx`) + 1 da folha (`.dat`), como na fórmula de índice primário/clustering (Elmasri S3a/S5; Silberschatz A2).

## 6. LRU × FIFO

**Seleções isoladas com buffer frio (tabela da seção 5): nenhuma diferença.** Cada consulta lê cada bloco no máximo uma vez, e o maior conjunto lido (128 folhas) é varrido uma única vez em sequência. Não há re-referência, então a política de substituição nunca é consultada de forma que mude o resultado.

Para observar a política, uma **carga quente** executa 1.000 buscas `dre = v` seguidas, sem esvaziar o buffer:

| Tabela | Política | Leituras físicas | Dados | Índice | Taxa de acerto |
|---|---|---|---|---|---|
| Pequena (10 blocos) | LRU | 9 | 8 | 1 | 99,55% |
| Pequena (10 blocos) | FIFO | 9 | 8 | 1 | 99,55% |
| Grande (130 blocos) | LRU | **778** | 777 | **1** | **61,1%** |
| Grande (130 blocos) | FIFO | 810 | 785 | **25** | 59,5% |

- **Pequena:** a tabela inteira cabe no buffer de 32 páginas. Depois de lida uma vez, todo acesso é acerto, qualquer que seja a política.
- **Grande:** a LRU mantém a raiz no buffer o tempo todo, porque ela é referenciada em toda busca e sempre volta ao fim da fila. A FIFO **não** reordena nos acertos: a raiz envelhece e é expulsa a cada ~32 faltas, e precisou ser relida **25 vezes**. A diferença total é de 4% nas leituras (32 blocos).

**Recomendação de política para a B+:** **LRU**, que protege naturalmente os nós internos (muito referenciados). A diferença nas seleções é pequena; o efeito da política deve ser maior nas junções (Frentes 5 e 6), em que há re-leitura da relação interna.

## 7. Recomendações (organização primária em B+)

| Carga de trabalho | Recomendação | Motivo (medido) |
|---|---|---|
| Igualdade frequente no campo de ordenação | **B+ primária** nesse campo | 2 blocos (h) contra b/2 ≈ 58–64 por scan na tabela grande |
| Faixas no campo de ordenação, baixa seletividade (~1%) | **B+ primária** | 2 blocos contra 128 do scan (64×) |
| Faixas no campo de ordenação, alta seletividade (~50%) | **B+ primária** | 64–65 contra 128 (2×): lê só as folhas da resposta |
| Predicado em campo que **não** é o de ordenação | B+ primária não ajuda; usar índice secundário (Frente 4) ou outra organização | O custo cai para b (scan completo) |
| Tabela pequena (cabe no buffer) | Qualquer organização serve depois da primeira leitura | 100% de acertos na carga quente |
| Muitas inserções em ordem crescente | `bulk_load` + `Reorganize` periódico | Inserção crescente dobra o nº de folhas (52% de ocupação) |
| Muitas inserções e remoções | B+ com lista livre | 202 contra 755 blocos depois da manutenção |
| Política de buffer | LRU | Mantém a raiz: 1 contra 25 leituras de índice em 1.000 buscas |

**Limitação estrutural:** uma tabela só pode estar ordenada fisicamente por **um** campo. Para atender `dre = v` e `faixa_cr < x` com acesso primário, foram usadas duas cópias da tabela Aluno (B+ por dre e B+ por faixa_cr). Num SGBD real, uma delas seria um índice secundário.

## 8. Pendências e integração

- **Frente 4 (índice secundário sobre a B+):** o RID (bloco, slot) de um registro muda quando há divisão ou fusão; só é estável porque a bancada só lê depois da carga. A alternativa robusta é guardar a PK e fazer uma descida extra por registro.
- **Índice secundário clustering em tabela B+:** o arquivo só pode estar ordenado fisicamente por um campo. A interpretação depende de confirmação com o professor (plano do grupo).
- **Frente 1:** sugestões de um `close/remove` de arquivo isolado (para o `Reorganize`), de contagem de seeks (sequencial × aleatório) e de registrar que o `pin` logo após o `allocate` conta como acerto.
- **Frente 6:** abrir as tabelas antes de `reset_stats()`; gravar `ultimo_acesso` no CSV; usar o mesmo gerador de dados (a Frente 2 usou `random.Random(42)` com dre sorteado sem repetição entre 100000 e 999999).
