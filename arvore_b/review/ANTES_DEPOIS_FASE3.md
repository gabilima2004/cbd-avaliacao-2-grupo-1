# Frente 2 – Árvore B+ primária · Refatoração (Fase 3): antes → depois

**Antes:** `arvore_b/ia_bruto/bplustree.py` (tag `frente2-bruto`), testado com o `MockBuffer`.
**Depois:** `arvore_b/bplustree.py`, integrado ao `FileManager` e ao `BufferPool` da Frente 1. No código, cada correção está marcada com `[Dn]`.
**Evidência:** `verifica_fase3.py` repete cada sonda da Fase 2 sobre a versão nova (resultado: 13/13 OK). Uma bateria extra de estresse verificou os invariantes a cada operação.

---

## 1. Decisões tomadas na Fase 3

| Decisão | Escolha | Alternativa preterida | Justificativa |
|---|---|---|---|
| Blocos liberados (D7) | **Lista livre por arquivo**, encadeada pelos próprios blocos FREE; as cabeças ficam no cabeçalho | Manter "só aloca no fim" e compactar com `Reorganize` | Sem reaproveitamento, a ocupação em disco depois da manutenção ficava 3× maior que a necessária, o que distorce o indicador 6.1.1. Só se reaproveitam blocos que já pertencem à B+; o `FileManager` continua alocando apenas no fim. |
| Dados × índice nas métricas | **Dois arquivos por tabela:** `nome.dat` (kind `data`: cabeçalho + folhas) e `nome.idx` (kind `index`: nós internos) | Um arquivo só, com contadores próprios da B+ | O `BufferPool.stats()` da Frente 1 já separa as leituras por kind (`reads_by_kind`). Com dois arquivos, a separação vem das métricas oficiais, sem a B+ precisar espiar se cada pin foi acerto ou falta. Também dá direto o nº de blocos "de cada estrutura auxiliar" (indicador 6.1.1). |
| Alocação | `buffer.allocate(arquivo)` + `buffer.pin` (API da Frente 1) | `pin_new` do MockBuffer | O buffer real não tem `pin_new`. `allocate` não conta requisição, e o `pin` seguinte conta 1 requisição e 1 acerto, sem leitura física. |
| Pins | Gerenciador de contexto `with self._pin(arquivo, bloco) as h:` com `unpin` no `finally`; quem altera a página liga `h.dirty` | `pin`/`unpin` manuais | Elimina a classe inteira de defeitos "pin sem unpin". |
| `Reorganize` | `Reorganize(novo_nome)` gera uma nova árvore por bulk loading em streaming e a devolve | Reescrever o arquivo no lugar | O `FileManager` não oferece fechar, truncar nem remover um arquivo isolado. Os arquivos antigos ficam abandonados no disco (sugestão para a Frente 1). |

**Mudança de interface:** `BPlusTree.create(nome, buffer, ...)` e `BPlusTree.open(nome, buffer)` recebem um **nome lógico** (ex.: `"aluno_id"`), e não mais um caminho, porque o `FileManager` trabalha com nomes relativos ao seu diretório. A interface do grupo (`scan_pages`, `find_equal`, `find_range`) não mudou. Foi acrescentado o atributo `ultimo_acesso` (`"scan"`, `"primary:descida"`, `"primary:primeira_folha"`), que a bancada pode gravar no CSV como "acesso efetivo".

---

## 2. Tabela antes → depois

| # | Defeito | Antes (medido na Fase 2) | Depois (medido na Fase 3) | Status |
|---|---|---|---|---|
| D1 | `bulk_load` com `fill < 1` abaixo da ocupação mínima | `fill=0,7, n=25` → folhas com 12 e 13 (mín. 16) | 5 cargas com `fill` de 0,5 a 1,0: **0 violações** | Corrigido |
| D2 | `Insert` não atômico | `Scan = [(5,50),(7,0)]`, `n_records = 2` (registro fantasma) | `Scan = [(5,50)]`, `n_records = 1` | Corrigido |
| D3 | Pin vazado em exceção | 1 pin pendente; buffer de 2 páginas travava | **0 pins** pendentes em todos os cenários | Corrigido |
| D4 | requisições ≠ acertos + faltas | 133 × 2 | 260 = 260 | Corrigido pela integração com o buffer real |
| D5 | `Read()` refixa a folha a cada registro | 4.096 requisições para 128 blocos | **128 requisições**, 128 leituras | Corrigido |
| D6 | Cursor lê bloco FREE | Lia bloco FREE como folha (certo por sorte) | Contador de versão: o cursor se reposiciona pela última chave lida; a leitura valida o tipo | Corrigido |
| D7 | Blocos FREE nunca reaproveitados | 556 blocos, **370 FREE** | **186 blocos, 0 FREE** (mesma carga de manutenção) | Corrigido |
| D8 | `bulk_load` sobre árvore usada | Cabeçalho com 4 blocos, arquivo com 29 | Recusado com `RuntimeError`; o nº de blocos agora vem de `fm.nblocks()`, então não há como divergir | Corrigido |
| D9 | Tabela inteira em listas Python | `sorted(...)` e `list(Scan())` | `bulk_load(..., ordenado=True)` em streaming (2 folhas + 1 lista (chave, bloco) por nível); `Reorganize` usa streaming. O `sorted` permanece só para entrada desordenada, na carga fora da medição | Corrigido (documentado) |
| D10 | Divisão 50/50 com inserção crescente | 248 folhas (52%) | 248 folhas (52%) | **Não corrigido.** Com mínimo = ⌈31/2⌉, toda divisão precisa deixar ≥ 16 registros em cada lado. Mitigação: `bulk_load` na bancada e `Reorganize` após manutenção |
| D11 | Nó interno inteiro desempacotado por descida | 11,3 µs/descida | **2,7–2,9 µs** (busca binária direto na página) | Corrigido |
| D12 | `_free` refixa bloco já fixado | 1 pin extra por fusão | `_mark_free` usa a página já fixada | Corrigido |
| D13 | `Delete` grava e relê a folha | 1 pin extra por remoção com underflow | A folha fica fixada durante a correção | Corrigido |
| D14 | Leitura confia no `n` da página | Sem validação | `CorruptPageError` se o tipo ou o `n` estiverem fora da faixa | Corrigido |
| D15 | Bytes velhos nos slots livres | Sobras visíveis (tornaram o D6 silencioso) | Página zerada antes de cada gravação e ao liberar | Corrigido |
| D16 | Cabeçalho só persiste no `Close` | — | Mantido por decisão (Fase 0). Acrescentado `flush()`; o cabeçalho também é gravado ao fim do `bulk_load` | Documentado |
| D17 | Seeks contados por arquivo | Só no MockBuffer | O `FileManager` real não distingue sequencial × aleatório | Repassado à Frente 1 |
| D18 | `pin_new` zera página em uso | Só no MockBuffer | Não existe no buffer real | Não se aplica |
| D19 | RID instável para a Frente 4 | — | `get_by_rid` documentado como válido só sem divisões ou fusões posteriores (caso da bancada) | Documentado / combinar com a Frente 4 |

---

## 3. Defeito introduzido na própria refatoração (e encontrado pelos testes)

**N1 · Comparação de blocos de arquivos diferentes · Correção · Alta**

A separação em `.dat` e `.idx` criou duas numerações de bloco independentes. A remoção ainda usava o teste do código bruto para saber se a folha era a raiz:

```python
if leaf == self.root or len(recs) >= self.leaf_min:   # ANTES
```

Com a folha no bloco 2 de `.dat` e a raiz no bloco 2 de `.idx`, a folha foi tomada como raiz e **a fusão não aconteceu**: o estresse acusou `folha 2 com 1 < mínimo 2` no passo 127. A correção:

```python
if self.height == 1 or len(recs) >= self.leaf_min:    # DEPOIS
```

**Lição para o POST_MORTEM:** a primeira rodada do estresse só verificava os invariantes a cada 50 passos e mesmo assim pegou o erro. Depois disso, a bateria passou a verificar **a cada operação**. Uma mudança de projeto feita corretamente (dois arquivos) invalidou uma hipótese implícita do código antigo (um único espaço de números de bloco), e só o teste de estresse com verificação de invariantes revelou isso.

---

## 4. Validação adicional

**Estresse com invariantes verificados a cada operação** (ordenação, ocupação mínima, intervalos das chaves, mesma profundidade, encadeamento das folhas = ordem da árvore, contadores, lista livre e blocos do arquivo):

| Variante | Folha / fan-out | Operações | Buffer | Altura final | Resultado |
|---|---|---|---|---|---|
| UNIQUE | 4 / 4 | 4.000 | 32, LRU | 6 | OK |
| NOT UNIQUE | 4 / 4 | 4.000 | 32, FIFO | 5 | OK |
| UNIQUE | 3 / 3 | 3.000 | **4**, LRU | 7 | OK |
| NOT UNIQUE | 5 / 5 | 3.000 | **5**, FIFO | 5 | OK |
| UNIQUE | 31 / 510 | 20.000 | 32, LRU | 2 | OK |
| NOT UNIQUE | 31 / 340 | 20.000 | 32, FIFO | 2 | OK |

Em todos os casos também foram conferidos: `Scan`, `find_equal` e `find_range` (quatro operadores, 40 valores) contra a referência, o cursor `Read()` e a **reabertura** do arquivo (`Close` → novo `BufferPool` → `open`).

**Custo medido × fórmula da Fase 0** (tabela grande, 3.968 alunos, bulk loading, buffer frio):

| Consulta | Registros | Leituras (dados + índice) | Fórmula | Acesso efetivo |
|---|---|---|---|---|
| `aluno_id = 1234` | 1 | 2 (1 + 1) | h = 2 | primary:descida |
| `dre = 101234` (sem índice) | 1 | 40 (40 + 0) | ~b/2 = 64 em média | scan (para no 1º acerto) |
| `faixa_cr < 1` | 29 | 1 (1 + 0) | ⌈29/31⌉ = 1 | primary:primeira_folha |
| `faixa_cr < 50` | 1.926 | 63 (63 + 0) | ⌈1926/31⌉ = 63 | primary:primeira_folha |
| `faixa_cr >= 50` | 2.042 | 67 (66 + 1) | (h−1) + ⌈2042/31⌉ = 1 + 66 | primary:descida |
| `faixa_cr = 42` | 42 | 4 (3 + 1) | (h−1) + ⌈42/31⌉ + 1 = 4 (a sequência cruza uma folha) | primary:descida |

Ocupação: a tabela pequena tem 10 blocos (9 `.dat` + 1 `.idx`) e a grande 130 (129 `.dat` + 1 `.idx`), como previsto na Fase 0.

---

## 5. Sugestões e pendências para outras frentes

1. **Frente 1:** (a) oferecer `close(nome)`/`remove(nome)` no `FileManager`, para que o `Reorganize` não deixe arquivos abandonados; (b) contar seeks (leitura não consecutiva no mesmo arquivo), já que o enunciado pede distinguir acessos sequenciais e aleatórios; (c) registrar que o `pin` logo após o `allocate` conta como acerto, para que o grupo use a mesma regra nos CSVs.
2. **Frente 4:** decidir entre RID (bloco, slot), válido porque a bancada só lê depois da carga, e PK no índice secundário sobre a B+ (D19).
3. **Frente 6 (bancada):** abrir as tabelas **antes** de `reset_stats()`, para que a leitura do cabeçalho no `open` não entre na medição; gravar `ultimo_acesso` no CSV.
