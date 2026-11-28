# Frente 2 – Árvore B+ primária · Testes (Fase 4)

Duas peças:

| Arquivo | O que faz | Como rodar (na raiz do repositório) |
|---|---|---|
| `arvore_b/tests/test_bplustree.py` | 37 testes `unittest` da versão refatorada, incluindo a comparação com o SQLite | `python -m unittest arvore_b.tests.test_bplustree -v` |
| `arvore_b/tests/estresse.py` | Estresse **bruto × refatorado** com a mesma carga (semente 42); grava `arvore_b/resultados/estresse_fase4.csv` | `python -m arvore_b.tests.estresse` |

Resultado: **37/37 testes OK** (~3 s) e estresse completo em ~5 s.

---

## 1. Suíte unittest (versão refatorada)

Todo teste termina verificando **0 páginas fixadas**. Os testes estruturais usam ordem reduzida (folha 4 / fan-out 4, e também 3/3 e 5/5) para forçar as situações raras.

| Classe | Testes | O que cobre (item do prompt da Fase 4) |
|---|---|---|
| `TestEstrutura` | 5 | Árvore vazia; **divisão de folha** (4 → 2+3); **divisão de nó interno e crescimento da raiz** (alturas 1→2→3→4 verificadas a cada inserção); inserção decrescente e aleatória; capacidades reais (31/510/16/255 e 31/340/16/170) |
| `TestDuplicatas` | 4 | **Valor repetido em ≥ 4 folhas** (find_equal, FindAll, Find/FindNext); **primeira duplicata no fim da folha anterior**; remoção de uma duplicata específica pela PK; chave composta repetida recusada |
| `TestRemocao` | 5 | **Remoção com redistribuição** (o nº de folhas não muda e o conteúdo fica [3,4] [5,6,7]); **remoção com fusão e queda da raiz** (2 folhas → 1, altura 2 → 1, blocos para a lista livre); fusão de nós internos até esvaziar 80 registros (a altura só diminui); remoção inexistente; reaproveitamento de blocos em 5 rodadas |
| `TestInvariantes` | 2 | 1.500 operações aleatórias por variante com **invariantes verificados a cada operação** (ordenação, ocupação mínima, intervalos, mesma profundidade, encadeamento = ordem da árvore, contadores, lista livre) |
| `TestBufferPequenoFIFO` | 2 | A mesma carga com **buffer de 4 páginas e FIFO** (a árvore usa no máximo 3 pins simultâneos) |
| `TestRobustez` | 8 | Inserção inválida (overflow, tamanho, tipo) não altera nada; cursor depois de fusão e de inserção; `bulk_load` só em árvore nova; duplicata e entrada fora de ordem recusadas; **ocupação mínima para 6 valores de fill × 11 tamanhos**; fechar e reabrir com novo buffer; `Reorganize` compacta 250 → 130 blocos |
| `TestContraSQLite` | 7 | **Mesmos dados no SQLite** (3.968 alunos e 6.000 inscrições, semente 42): leitura em ordem; `dre = v` (primary e scan); `aluno_id = v`; igualdade NOT UNIQUE (faixa_cr e Inscricao.aluno_id); **faixa_cr < 1 e < 50**; os 4 operadores em valores de borda; repetição de tudo **depois** de 1.500 remoções e 800 inserções |
| `TestCustos` | 4 | Com buffer frio, as medições batem com a Fase 0: 10 e 130 blocos; igualdade = 1 leitura de índice + 1 de dados; `<` sem descida e ⌈s/31⌉ (+1) folhas; scan = 128; cursor = 128 requisições |

**Defeito encontrado durante a escrita dos testes (no próprio teste, não na árvore):** o `setUpClass` inseria os dados no SQLite sem `commit()`. O `rollback()` do teste de manutenção apagava então os dados carregados, e dois testes falharam com "listas diferentes". Correção: `commit()` depois da carga. Fica como exemplo de que o código de teste gerado pela IA também precisa de revisão.

---

## 2. Estresse bruto × refatorado

**Montagem.** A mesma lista de operações (semente 42) roda nas duas versões:
- bruta: `ia_bruto/bplustree.py` com o `MockBuffer`, o buffer para o qual ela foi escrita (ela não tem a API do buffer real);
- refatorada: `arvore_b/bplustree.py` com o `BufferPool` da Frente 1.

Os dois buffers têm 32 páginas, usam LRU e contam leituras e gravações físicas.

**Ajuste para o Windows.** O `MockBuffer` original abre e fecha o arquivo a cada bloco lido ou gravado. No Windows, com o antivírus inspecionando cada abertura, o cenário E1 da versão bruta não terminava nem em 3 minutos (no Linux, ~1 s). O script usa então `MockBufferArquivoAberto`, uma subclasse que **mantém o arquivo aberto** e copia linha a linha a contagem do original. Todas as requisições, leituras, gravações e blocos ficaram idênticos aos da execução com o `MockBuffer` original; só o tempo muda. O arquivo `ia_bruto/mock_buffer.py` continua intocado. Isso também é um achado de eficiência do código bruto: E/S que abre o arquivo a cada bloco.

**Metodologia (descoberta durante a fase).** Na primeira versão do script, os invariantes eram verificados no meio da carga de medição. O verificador percorre a árvore inteira e expulsa do buffer as páginas da carga, o que **inflou as leituras da versão refatorada em até 10×**, já que o verificador novo é mais completo. Descontar só as requisições do verificador não bastou, porque a poluição do buffer persistia. A solução foi rodar **cada cenário duas vezes**: uma rodada de **medição** sem verificação e uma de **correção** com verificação periódica.

### 2.1 Resultados

| Cenário | Variante | Versão | Requisições | Leituras | Gravações | Blocos (FREE) | Correto | Falhas | Pins presos |
|---|---|---|---|---|---|---|---|---|---|
| **E1** manutenção, 3.968 + 20.000 ops, ordem 31/510 | unique | bruta | 47.826 | 9.845 | 10.438 | 755 (561) | sim | 0 | 0 |
| | | refatorada | 45.260 | 9.954 | 9.994 | **202 (8)** | sim | 0 | 0 |
| | not unique | bruta | 47.520 | 17.695 | 18.105 | 572 (378) | sim | 0 | 0 |
| | | refatorada | 45.056 | 17.874 | 17.912 | **200 (6)** | sim | 0 | 0 |
| **E2** manutenção, 5.000 ops, ordem 4/4 | unique | bruta | 22.892 | 253 | 1.410 | 1.195 (1.187) | sim | 0 | 0 |
| | | refatorada | 20.507 | **88** | **105** | **52 (44)** | sim | 0 | 0 |
| | not unique | bruta | 18.507 | 56 | 592 | 571 (565) | sim | 0 | 0 |
| | | refatorada | 17.131 | **41** | **47** | **40 (34)** | sim | 0 | 0 |
| **E3** robustez: 5.000 ops com 2% de inserções inválidas | unique | bruta | — | — | — | — | **não** | **3.766** | **32** |
| | | refatorada | 25.030 | 1.600 | 1.562 | 67 (17) | sim | 0 | 0 |
| | not unique | bruta | — | — | — | — | **não** | **2.763** | **32** |
| | | refatorada | 19.450 | 834 | 818 | 51 (12) | sim | 0 | 0 |
| **E4** leitura: cursor completo + 2.000 buscas | unique | bruta | 8.096 | 1.648 | 0 | 130 | sim | 0 | 0 |
| | | refatorada | **4.128** | 1.648 | 0 | 130 | sim | 0 | 0 |
| **E5** `bulk_load` com fill = 0,7 (3.965 registros) | ambas | bruta | — | — | — | 183 | **2 violações** de ocupação mínima | — | — |
| | | refatorada | — | — | — | 182 | 0 violações | — | — |

Na rodada de correção com verificação periódica (E1: a cada 500 ops; E2: a cada 10), **nenhuma das versões teve violação**. Isso confirma o review da Fase 2: no caminho normal de `Insert`/`Delete`, a estrutura do código bruto já estava correta, e os defeitos dele estão nos casos de erro, na carga com fill < 1, nas métricas e no espaço.

### 2.2 Análise

**E1/E2 – espaço.** É o ganho mais visível. Na ordem real, o arquivo cai de 755 para **202 blocos** (−73%) e de 572 para 200 (−65%). Na ordem 4/4, cai de 1.195 para **52** (−96%). A causa é a lista livre (D7): a versão bruta nunca reaproveita um bloco liberado.

**E1/E2 – E/S.** As requisições caem 5–10% (D5, D12, D13: menos pins redundantes). As gravações caem pouco na ordem real (−2 a −4%) e muito na ordem 4/4 (**−93%**). Na ordem 4/4, a versão bruta espalha a árvore por 1.195 blocos, então a página que ela precisa está menos vezes no buffer, e cada expulsão de página suja vira uma gravação.

**E1 – o único custo da refatoração.** Na ordem real, as leituras **sobem 1%** (9.845 → 9.954 e 17.695 → 17.874). A investigação mostrou a origem: dos 553 blocos reaproveitados da lista livre (unique), **151 já tinham saído do buffer** e precisaram ser lidos só para recuperar o ponteiro para o próximo bloco livre (not unique: 203 de 372). É a contrapartida da lista livre: **cerca de 150–200 leituras a mais para economizar cerca de 370–550 blocos de disco**. Uma melhoria possível, fora do escopo, é guardar os primeiros ponteiros da lista livre no próprio cabeçalho, para evitar essa leitura.

**E3 – robustez.** É a diferença qualitativa. Na versão bruta, a **primeira inserção inválida** (passo 40) lança `struct.error` com a página ainda fixada (D3) e deixa um registro fantasma (D2). Cada nova falha prende mais uma página. Depois de 32 falhas o buffer fica sem quadros livres e **todas as operações seguintes falham** com `BufferFullError` (3.766 de 5.000 na variante unique). No fim, nem o `Scan` consegue rodar. A versão refatorada recusa o registro com `ValueError` **antes** de tocar em qualquer página e termina correta, com 0 pins. As requisições da versão bruta nesse cenário não são comparáveis: ela para de trabalhar no passo 40.

**E4 – leitura.** O cursor `Read()` refatorado faz **metade das requisições** (8.096 → 4.128), com o mesmo número de leituras físicas (D5): um pin por folha, em vez de um pin por registro.

**E5 – bulk loading.** Confirma o D1: com fill = 0,7, a versão bruta gera 2 folhas abaixo do mínimo; a refatorada, nenhuma.

**Tempo.** A refatorada é mais rápida no E1 (0,80 → 0,52 s e 1,10 → 0,51 s) e no E4 (2,4×), graças à busca binária direto na página (D11). No E2 e no E3 ela é um pouco mais lenta, mas aqui o tempo é pouco informativo: as duas versões usam buffers diferentes, e o tempo inclui o custo do próprio buffer. Como diz o enunciado, **o tempo não substitui a contagem de blocos**.

---

## 3. Lições para o POST_MORTEM

1. **Medir também perturba.** Verificar os invariantes durante a medição polui o buffer e inverte a conclusão: a versão refatorada parecia ler 10× mais. Separar a rodada de medição da rodada de correção foi essencial.
2. **Toda escolha de projeto tem custo.** A lista livre reduz o arquivo em até 96%, mas custa ~1% de leituras na ordem real. Os dois números vão para o relatório.
3. **O código de teste também erra.** O `commit()` que faltava no SQLite fez dois testes falharem por um motivo alheio à árvore.
4. **Os defeitos do código bruto estavam fora do caminho normal:** erros, configurações incomuns (fill < 1), métricas e espaço. Um teste só com operações válidas não teria encontrado nenhum deles, e foi preciso um cenário de robustez (E3) para mostrar a diferença.
