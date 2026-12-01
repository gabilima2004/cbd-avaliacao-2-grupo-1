# POST_MORTEM – Frente 2 (Árvore B+ primária)

*Seção da Frente 2 para o `POST_MORTEM.md` da raiz do repositório.*

## 1. Como a IA foi usada

O código foi gerado pelo Claude (Anthropic) num processo em **seis fases**, com um "ok" do aluno entre elas. O log completo dos prompts está em `arvore_b/prompts/frente2_prompts.md`.

| Fase | O que foi pedido à IA | Produto | Marca no git |
|---|---|---|---|
| 0 | Decisões de projeto antes do código, com alternativas e fórmulas | Tabela de 15 decisões | — |
| 1 | Código completo da B+ e de um buffer simulado, **sem correções posteriores** | `ia_bruto/bplustree.py`, `ia_bruto/mock_buffer.py` | tag `frente2-bruto` |
| 2 | Code review crítico do próprio código, com prova executável de cada defeito | `review/REVIEW_FASE2.md`, `sondas.py`, `sondas2.py` | — |
| 3 | Correção dos defeitos e integração com o buffer real da Frente 1 | `arvore_b/bplustree.py`, `ANTES_DEPOIS_FASE3.md` | tag `frente2-refatorado` |
| 4 | Testes unitários, comparação com o SQLite, estresse bruto × refatorado | `tests/`, `RESULTADOS_FASE4.md` | — |
| 5 | Medições das seleções e textos | `medicoes.py`, `selecoes_frente2.csv`, este arquivo | — |

**O prompt-chave** (Prompt 1 do log) definia o escopo, os padrões obrigatórios do grupo e, principalmente, o método: *"O trabalho exige guardar o código BRUTO gerado pela IA antes de qualquer correção e depois fazer um code review crítico desse código. […] FASE 1 – Código bruto. […] Não corrija nada depois: esta versão será a 'bruta'."* Separar a geração da revisão foi o que tornou possível o restante deste documento.

`git diff frente2-bruto frente2-refatorado -- arvore_b/` mostra todas as mudanças entre as duas versões.

## 2. Code review crítico: o código bruto da IA

O review encontrou **19 defeitos** (detalhados em `review/REVIEW_FASE2.md`), dos quais 9 foram comprovados por sondas executáveis. Os mais importantes, com o trecho **exatamente como a IA o gerou**:

### D2 · Inserção não atômica (registro fantasma) · Correção · Alta
```python
        recs.insert(pos, rec)
        self.n_records += 1
        if len(recs) <= self.leaf_cap:
            self._write_leaf(page, recs, nxt)
            self.buffer.unpin(self.path, leaf, dirty=True)
```
O contador é incrementado e a página é alterada **antes** de o registro ser validado. Com `Insert((7, 2**40))`, o `struct.pack_into` falha no meio da gravação: o `Scan` passa a devolver `[(5,50), (7,0)]`, `n_records` vira 2 e a folha fica fixada.

### D3 · Pin sem unpin em qualquer exceção · Robustez · Alta
Nenhum `pin` do código bruto (salvo em `get_by_rid`) tinha `try/finally`. No estresse com 2% de inserções inválidas, cada falha prendeu uma página. Depois de 32 falhas o buffer esgotou e **3.766 de 5.000 operações falharam** com `BufferFullError`; no fim, nem o `Scan` rodava.

### D1 · `bulk_load` abaixo da ocupação mínima · Correção · Alta
```python
        if len(groups) > 1 and len(groups[-1]) < self.leaf_min:
            merged = groups[-2] + groups[-1]
            h = len(merged) // 2
            groups[-2:] = [merged[:h], merged[h:]]
```
Dividir `merged` ao meio só funciona se `len(merged) ≥ 2 × mínimo`. Com `fill = 0,7` e 25 registros, as folhas ficavam com 12 e 13, abaixo do mínimo de 16.

### D5 · Cursor que refixa a folha a cada registro · Desempenho/Métrica · Média
```python
        while b != -1:
            page = self.buffer.pin(self.path, b)
            recs, nxt = self._read_leaf(page)
            self.buffer.unpin(self.path, b)
            if s < len(recs):
                self._cursor = (b, s + 1)
                return recs[s]
```
Ler as 3.968 linhas fazia 4.096 requisições ao buffer para 128 blocos, o que inflava a taxa de acerto para 97%.

### D7 · Blocos liberados nunca reaproveitados · Espaço · Média
```python
    def _alloc(self):
        b = self.n_blocks
        self.n_blocks += 1
        page = self.buffer.pin_new(self.path, b)
        return b, page
```
Depois de uma carga de manutenção, o arquivo tinha 556 blocos, 370 deles vazios, para 3.968 registros que cabem em 130.

### D4 e o buffer simulado · Métrica · Alta
```python
    def pin_new(self, arquivo, bloco):
        """Fixa um bloco recem-alocado: nao ha leitura fisica, a pagina nasce zerada e suja."""
        self.requests += 1
        self.new_blocks += 1
```
A criação de bloco contava como requisição, mas não como acerto nem como falta: depois da carga, eram 133 requisições contra 2 acertos + faltas. O `MockBuffer` também **abria e fechava o arquivo a cada bloco**, e no Windows (antivírus inspecionando cada abertura) um cenário de 1 s no Linux não terminou em 3 minutos.

**O que o review confirmou como correto** (também é parte do review): nenhuma leitura fora do buffer; o dirty bit era ligado em toda página alterada; não havia busca binária sobre os registros do arquivo; as folhas eram encadeadas; as divisões propagavam até a raiz; e a ocupação mínima se mantinha em `Insert`/`Delete` (5.000 operações por variante, verificadas a cada 50).

## 3. Justificativa da refatoração

| Defeito | Correção | Requisito atendido |
|---|---|---|
| D2 | Validação do registro (tamanho, tipo, faixa int32) **antes** de qualquer `pin`; contador só depois da gravação | Correção |
| D3 | Gerenciador de contexto `with self._pin(...)` com `unpin` no `finally` | Robustez (pin sem unpin, item 7.1 do enunciado) |
| D1 | Último grupo recebe exatamente o mínimo, tirado do penúltimo, ou os dois se fundem | Ocupação mínima (item 3.4.3) |
| D4 | Integração com o `BufferPool` real (`allocate` não conta requisição) | Métricas comparáveis entre frentes |
| D5 | O cursor guarda a folha atual (≤ 31 registros) e fixa uma página por folha | Desempenho e métrica |
| D6 | Contador de versão: o cursor se reposiciona pela última chave lida; a leitura valida o tipo do bloco | Robustez |
| D7 | Lista livre por arquivo, encadeada pelos blocos FREE | Ocupação de memória secundária (indicador 6.1.1) |
| D8 | `bulk_load` só sobre árvore recém-criada; nº de blocos lido do `FileManager` | Robustez |
| D9 | `bulk_load` em streaming (`ordenado=True`), usado pelo `Reorganize` | Estruturas Python maiores que o buffer (item 7.1) |
| D11 | Busca binária direto na página | Desempenho de CPU (15,8 → 3,9 µs por descida) |
| D12–D15 | Liberar sem refixar; não reler a folha na remoção; validar tipo e `n`; zerar slots livres | Eficiência e acessos fora da faixa do bloco |
| D10 | **Não corrigido** (inserção crescente deixa 52% de ocupação): é inerente ao mínimo de ⌈31/2⌉ | Mitigado por `bulk_load` e `Reorganize` |

**Decisão de integração:** dois arquivos por tabela (`.dat` com as folhas, `.idx` com os nós internos), para que o `BufferPool` da Frente 1 separe as leituras de dados e de índice sem código extra.

## 4. Evidência de testes

- **`verifica_fase3.py`:** repete cada sonda da Fase 2 na versão nova (13/13 OK).
- **`tests/test_bplustree.py`:** 37 testes `unittest`: divisões, crescimento e queda da raiz, duplicatas em várias folhas, redistribuição, fusão, invariantes verificados **a cada operação**, buffer de 4 páginas com FIFO, robustez e **comparação com o SQLite** antes e depois de 2.300 modificações.
- **`tests/estresse.py`:** a mesma carga (semente 42) no código bruto e no refatorado:

| Cenário | Métrica | Bruto | Refatorado |
|---|---|---|---|
| E1 – 20.000 ops, ordem real | Blocos do arquivo (unique) | 755 | **202** |
| | Requisições ao buffer | 47.826 | **45.260** |
| | Leituras físicas | 9.845 | 9.954 (+1%, ver abaixo) |
| E2 – 5.000 ops, ordem 4/4 | Blocos / gravações (unique) | 1.195 / 1.410 | **52 / 105** |
| E3 – 2% de inserções inválidas | Falhas inesperadas / pins presos | **3.766 / 32** | 0 / 0 |
| | Resultado final correto | não (`Scan` falha) | sim |
| E4 – cursor + 2.000 buscas | Requisições (cursor + buscas) | 8.096 (4.096 + 4.000) | **4.128 (128 + 4.000)** |
| E5 – bulk_load fill = 0,7 | Violações de ocupação mínima | 2 | **0** |

O código refatorado supera o ingênuo em correção (E3, E5), espaço (E1, E2) e requisições (E1, E2, E4). **O único custo medido** é +1% de leituras no E1: dos 553 blocos reaproveitados da lista livre, 151 já tinham saído do buffer e foram relidos só para recuperar o ponteiro para o próximo bloco livre. É a contrapartida de 73% menos blocos no disco.

## 5. Erros cometidos durante o próprio processo (e como foram encontrados)

A IA também errou nas fases de correção e teste. Estes erros foram encontrados pelos testes ou pela análise dos números, nunca por inspeção visual:

1. **N1 – defeito introduzido na refatoração.** Ao separar `.dat` e `.idx`, o teste `leaf == self.root` passou a comparar números de bloco de **arquivos diferentes**: a folha 2 de `.dat` foi tomada pela raiz 2 de `.idx`, e a fusão deixou de acontecer. O estresse acusou `folha 2 com 1 < mínimo 2` no passo 127. Correção: `self.height == 1`. **Lição:** uma decisão de projeto correta quebrou uma hipótese implícita do código antigo (um único espaço de números de bloco).
2. **Medição contaminada.** Na primeira versão do estresse, a verificação de invariantes rodava durante a medição e enchia o buffer: a versão refatorada parecia ler **10× mais**. Separar a rodada de medição da rodada de correção inverteu a conclusão. **Lição:** o instrumento de medida perturba o que mede.
3. **Teste do SQLite sem `commit()`.** O `rollback()` de um teste apagava os dados dos outros, e dois testes falharam por um motivo alheio à árvore. **Lição:** código de teste gerado por IA também precisa de review.
4. **Arredondamento no CSV.** Na carga quente, 1 leitura de índice em 1.000 consultas aparecia como 0,00 por consulta. Foi percebido porque "0 leituras de índice" é fisicamente impossível. Correção: gravar também os totais.
5. **Integração com o ambiente.** O editor (VS Code) reescreveu os imports do código bruto ao mover os arquivos (`from arvore_b.ia_bruto.mock_buffer import …`). Foi detectado e revertido antes do commit, preservando o código bruto idêntico ao gerado.

## 6. Lições

1. **Os defeitos graves do código da IA estavam fora do caminho normal:** erros de entrada, configurações incomuns (fill < 1), métricas e espaço. Testes só com operações válidas não teriam encontrado nenhum deles.
2. **Verificar invariantes estruturais a cada operação** encontrou o erro (N1) que a comparação de resultados não mostraria de imediato.
3. **Toda correção tem custo, e ele deve ser medido:** a lista livre custa 1% de leituras e economiza 73% de espaço.
4. **Números "bonitos demais" ou impossíveis devem ser investigados** antes de entrar no relatório (itens 2 e 4 da seção 5).
