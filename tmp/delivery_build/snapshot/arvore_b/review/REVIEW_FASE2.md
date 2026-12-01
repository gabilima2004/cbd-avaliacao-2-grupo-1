# Frente 2 – Árvore B+ primária · Code review do código bruto da IA (Fase 2)

**Objeto:** `ia_bruto/bplustree.py` e `ia_bruto/mock_buffer.py`, exatamente como a IA os gerou na Fase 1.
**Método:** leitura linha a linha guiada pelos pontos de atenção do enunciado (seção 7.1), mais sondas executáveis (`review/sondas.py` e `review/sondas2.py`) que tentam provocar cada defeito suspeito. Todo defeito marcado como **confirmado** tem uma saída de sonda como evidência.

**Classificação:** *Correção* (resultado ou estrutura errados) · *Desempenho* (blocos, CPU ou espaço desperdiçados) · *Robustez* (falha em situação anormal ou uso fora do caminho feliz) · *Métrica* (contadores que distorcem a medição da bancada).
**Severidade:** Alta = afeta resultados ou medições da bancada · Média = afeta manutenção, ocupação ou testes · Baixa = qualidade, sem efeito nas medições.

---

## 1. Resumo

| # | Linhas | Problema | Classe | Sev. | Evidência |
|---|---|---|---|---|---|
| D1 | bplustree 626–631, 647–653 | `bulk_load` com `fill < 1` gera folhas e nós abaixo da ocupação mínima | Correção | **Alta** | S1 – confirmado |
| D2 | bplustree 394–423 (409) | `Insert` não é atômico: grava um registro corrompido e incrementa `n_records` mesmo quando falha | Correção | **Alta** | S3/S3b – confirmado |
| D3 | todo o arquivo | Nenhum `try/finally` entre `pin` e `unpin` (exceto em `get_by_rid`): qualquer exceção vaza um pin | Robustez | **Alta** | S3, S11 – confirmado |
| D4 | mock_buffer 135–153 | `pin_new` conta requisição, mas não conta acerto nem falta: requisições ≠ acertos + faltas | Métrica | **Alta** | S2 – confirmado |
| D5 | bplustree 335–349 | `Read()` refixa a folha a cada registro: 4.096 requisições para ler 128 blocos, o que infla a taxa de acerto | Desempenho/Métrica | Média | S4 – confirmado |
| D6 | bplustree 342 | O cursor continua apontando para um bloco liberado (FREE) e `Read()` o lê como folha, sem checar o tipo | Robustez | Média | S5b – confirmado (resultado certo por sorte) |
| D7 | bplustree 221–231 | Blocos FREE nunca são reaproveitados: depois da manutenção, o arquivo fica 3× maior que o necessário | Desempenho (espaço) | Média | S6 – confirmado |
| D8 | bplustree 633 | `bulk_load` numa árvore que já teve registros: reinicia `n_blocks`, não zera `n_free` e deixa blocos velhos no arquivo | Robustez | Média | S7 – confirmado |
| D9 | bplustree 621, 671 | `bulk_load` (`sorted`) e `Reorganize` (`list(Scan())`) carregam a tabela inteira em listas Python | Desempenho (memória) | Média | leitura |
| D10 | bplustree 415 | Divisão sempre 50/50: com inserção crescente as folhas ficam ~52% cheias (2× mais folhas) | Desempenho (espaço) | Média | S9 – confirmado |
| D11 | bplustree 204–211, 234–243 | `_read_internal` desempacota as até 509 chaves do nó a cada descida: O(n) de CPU por nó | Desempenho (CPU) | Baixa | S8 – 11,3 µs/descida |
| D12 | bplustree 227–231 (+ 512, 536, 585, 610) | `_free` refixa um bloco que acabou de ser liberado só para escrever 'F' | Desempenho | Baixa | leitura |
| D13 | bplustree 476 + 483–489 | `Delete` grava a folha e `_fix_leaf` a fixa e lê de novo | Desempenho | Baixa | leitura |
| D14 | bplustree 194–197, 204–211 | `_read_leaf` e `_read_internal` confiam no `n` gravado na página: um `n` corrompido lê além dos 4.096 B | Robustez | Baixa | leitura |
| D15 | bplustree 199–202 | `_write_leaf` não limpa os slots ≥ n: sobram bytes velhos (o que torna o D6 silencioso) | Robustez | Baixa | S5b |
| D16 | bplustree 173–175 | Metadados só persistem no `Close()`: queda ou segunda instância aberta veem um cabeçalho velho | Robustez | Baixa | leitura |
| D17 | mock_buffer 86 | Seek detectado **por arquivo**: numa junção com dois arquivos intercalados, a contagem de seeks fica subestimada | Métrica | Baixa | leitura (avisar a Frente 1) |
| D18 | mock_buffer 140–146 | `pin_new` sobre um quadro já fixado zera a página de quem a está usando | Robustez | Baixa | leitura |
| D19 | bplustree 383–392 | `get_by_rid`: o RID (bloco, slot) muda em divisões e fusões, então não é um ponteiro estável para a Frente 4 | Interface | Média | por construção |

## 2. Pontos de atenção do enunciado verificados **sem defeito**

| Ponto (enunciado 7.1) | Resultado | Como foi verificado |
|---|---|---|
| Leitura de blocos fora do buffer | **Não ocorre.** Todo acesso em `bplustree.py` passa por `pin`/`pin_new` | grep de `open(` e `read(`: só existem no `mock_buffer` |
| Página alterada sem dirty bit | **Não ocorre.** Todas as páginas escritas são liberadas com `dirty=True`; as liberadas sem alteração (`blk` em 512/585, `sb` em 536/610) de fato não foram alteradas | leitura de todos os `unpin` |
| Busca binária sobre registros em vez de blocos | **Não ocorre.** `bisect` só roda dentro de uma página já fixada; entre blocos, a navegação é pela descida | leitura de 234–243, 404, 470 |
| B+ que não mantém a ocupação mínima | **OK em Insert/Delete** (falha só no `bulk_load` com `fill < 1`, ver D1) | S10: 5.000 operações por variante, invariantes checados a cada 50 passos |
| Folhas não encadeadas | **OK.** `next_leaf` é atualizado na divisão (418–419) e nas fusões (507, 532) | S10 + comparação do `Scan` com a referência a cada passo |
| Divisões que não propagam até a raiz | **OK.** `_insert_in_parent` é recursivo e cria uma nova raiz; `_check_internal` derruba a raiz | árvore chegou a altura 5 no teste de fumaça |
| Duplicatas NOT UNIQUE perdidas entre folhas | **OK.** A chave composta (v, INT_MIN) posiciona antes da primeira duplicata | teste de fumaça: `find_equal` × referência para v = 0..20 |
| Offsets fora do bloco | **OK por construção** (4.092 e 4.088 ≤ 4.096 B), mas sem verificação em tempo de leitura (D14) | contas da Fase 0 |

---

## 3. Detalhamento dos defeitos

### D1 · `bulk_load` com `fill < 1` viola a ocupação mínima · Correção · Alta
**Código (626–631):**
```python
per_leaf = max(self.leaf_min, min(self.leaf_cap, int(round(self.leaf_cap * fill))))
...
if len(groups) > 1 and len(groups[-1]) < self.leaf_min:
    merged = groups[-2] + groups[-1]
    h = len(merged) // 2
    groups[-2:] = [merged[:h], merged[h:]]
```
**Problema:** a correção do último grupo divide `merged` ao meio. Isso só funciona quando `len(merged) ≥ 2·leaf_min`. Com `fill = 0,7` cada grupo tem 22 registros; se sobram 3, `merged` fica com 25 e as metades com 12 e 13, abaixo do mínimo de 16. O mesmo código se repete nos nós internos (647–653).
**Evidência (S1):** `fill=0.7 n=25 → folha 1 com 12 < min 16, folha 2 com 13 < min 16`; `fill=0.7 n=3965 → folhas 180 e 181 com 13 e 14`.
**Por que importa:** o teste de ocupação "antes e depois das cargas de manutenção" usaria `fill < 1`, e a primeira remoção nessas folhas dispararia fusões em cascata.
**Correção proposta:** se `len(merged) ≥ 2·min`, dar ao último grupo exatamente `min` registros, tirados do penúltimo; caso contrário, juntar os dois num único grupo (cabe, porque `< 2·min ≤ cap + 1`).

### D2 · `Insert` não é atômico · Correção · Alta
**Código (407–412):** `recs.insert(...)`, depois `self.n_records += 1` e só então `_write_leaf(...)`.
**Problema:** o contador é incrementado antes da gravação, e nada valida o registro antes de mexer na página. Se `struct.pack_into` falhar (valor fora do int32), o cabeçalho da folha já foi escrito com o novo `n` e o slot fica gravado pela metade.
**Evidência (S3b):** `Insert((7, 2**40))` lança exceção, mas o `Scan` depois devolve `[(5, 50), (7, 0)]`. Um **registro fantasma** passou a existir na tabela, `n_records = 2`, e a folha continua fixada.
**Correção proposta:** validar o tamanho e a faixa int32 de cada campo **antes** de qualquer pin; incrementar `n_records` só depois da gravação; liberar a página com `try/finally`.

### D3 · Nenhum `try/finally` entre `pin` e `unpin` · Robustez · Alta
**Problema:** o enunciado lista "pin sem unpin" como erro típico. No caminho feliz os pins ficam balanceados (S10: 0 pins pendentes), mas **qualquer exceção** deixa a página presa para sempre. Com 32 quadros, bastam 32 falhas para o buffer travar com `BufferFullError` e todos os experimentos seguintes falharem.
**Evidência:** S3 (1 pin vazado depois da exceção) e S11 (com 2 quadros, a remoção que precisa de 3 pins simultâneos falha e deixa os pins presos).
**Correção proposta:** um gerenciador de contexto `with self._pinned(b) as page:` que faz o `unpin` no `finally`, propagando `dirty`.

### D4 · `pin_new` distorce a taxa de acerto · Métrica · Alta
**Código (mock_buffer 137):** `self.requests += 1`, sem contar acerto nem falta.
**Evidência (S2):** depois do `bulk_load` da tabela grande, **133 requisições contra 2 acertos + faltas**. A taxa `hits/requests` sai subestimada em qualquer cenário com inserção.
**Correção proposta:** registrar a criação de bloco num contador próprio (`new_blocks`) **fora** de `requests`, ou contá-la como falta sem leitura física. A regra precisa ser a mesma da Frente 1, para os CSVs ficarem comparáveis.

### D5 · `Read()` refixa a folha a cada registro · Desempenho/Métrica · Média
**Evidência (S4):** ler as 3.968 linhas pelo cursor gera **4.096 requisições** e 128 leituras físicas, enquanto `scan_pages` faz 128/128. A taxa de acerto sobe artificialmente para 97%.
**Correção proposta:** o cursor guarda os registros da folha atual (no máximo 31) e só fixa a próxima folha quando esgotar a atual.

### D6 · Cursor obsoleto lê um bloco FREE · Robustez · Média
**Evidência (S5b):** com o cursor na 2ª folha, `Delete(3)` funde essa folha com a 1ª e libera o bloco (tipo `'F'`). O `Read()` seguinte lê o bloco FREE **como se fosse folha**. O resultado saiu certo só porque `_free` muda apenas o byte de tipo e os bytes velhos (`n`, `next`) continuam lá (ver D15).
**Correção proposta:** checar o tipo do nó em `Read()` e manter um contador de versão da árvore, incrementado a cada modificação; um cursor com versão antiga se reposiciona pela chave do último registro lido.

### D7 · Blocos liberados nunca são reaproveitados · Desempenho (espaço) · Média
**Evidência (S6):** depois de 5 rodadas de 2.000 remoções e 2.000 reinserções sobre a tabela grande, o arquivo tem **556 blocos, 370 deles FREE**, para 3.968 registros que caberiam em 130.
**Por que importa:** o indicador 6.1.1 (ocupação de memória secundária) da B+ ficaria muito pior que o do heap, que reaproveita posições.
**Correção proposta:** uma lista livre encadeada pelos próprios blocos FREE, com a cabeça guardada no cabeçalho. Isso diverge levemente do padrão "aloca no fim", mas só dentro do arquivo da B+. **Combinar com o grupo.**

### D8 · `bulk_load` sobre uma árvore já usada · Robustez · Média
**Evidência (S7):** depois de inserir e remover 40 registros e fazer o `bulk_load` de 8, o cabeçalho diz `blocos_total = 4` e `blocos_free = 27`, mas o arquivo tem 29 blocos. O cabeçalho fica inconsistente.
**Correção proposta:** exigir um arquivo recém-criado (`n_blocks == 2` e `n_free == 0`) ou zerar o estado e truncar o arquivo.

### D9 · Tabela inteira em memória Python · Desempenho (memória) · Média
**Código:** `sorted(...)` (621) e `list(self.Scan())` (671). O enunciado aponta esse tipo de estrutura como erro típico.
**Avaliação:** no `bulk_load`, a carga acontece **fora da medição**, então é aceitável desde que justificado. No `Reorganize` é desnecessário, porque as folhas **já estão em ordem**.
**Correção proposta:** `bulk_load(..., ja_ordenado=True)` consumindo um iterador em streaming (memória: 1 folha + 1 lista de (chave, bloco) por nível, ~128 entradas). O `Reorganize` passa `self.Scan()` direto. O `sorted` fica só quando a entrada vem desordenada, documentado.

### D10 · Divisão 50/50 com inserção crescente · Desempenho (espaço) · Média
**Evidência (S9):** inserir aluno_id de 1 a 3.968 em ordem gera **248 folhas (52% de ocupação)**, contra 128 no bulk loading.
**Correção proposta:** quando a inserção cai no fim da folha mais à direita, dividir deixando a folha esquerda cheia (como fazem SGBDs reais). Isso não afeta a bancada, que usa `bulk_load`, mas é um bom ponto para a análise.

### D11–D18 · Baixa severidade (resumo)
- **D11:** desempacotar o nó interno inteiro custa O(fan-out) de CPU por nível. A busca binária pode ler as chaves direto da página com `unpack_from`. Não muda a contagem de blocos, só o tempo de relógio.
- **D12/D13:** requisições extras ao buffer (normalmente acertos) em `_free` e em `Delete` → `_fix_leaf`. Elas inflam `requests` nas medições de manutenção.
- **D14:** validar `n ≤ capacidade` e o tipo do nó ao ler a página. Hoje, um `n` corrompido causaria um `struct.error` fora da faixa do bloco (ponto 7.1 do enunciado).
- **D15:** limpar os slots não usados ao gravar a folha e zerar o bloco inteiro ao liberá-lo.
- **D16:** decisão consciente da Fase 0 (não reler o cabeçalho a cada operação). Fica documentada; a mitigação é gravar o cabeçalho também ao fim do `bulk_load` e do `Reorganize`, o que já acontece.
- **D17/D18:** defeitos do buffer simulado, a repassar para a Frente 1 conferir na implementação real.

### D19 · RID instável para a Frente 4 · Interface · Média
Numa B+ primária os registros mudam de bloco a cada divisão ou fusão. Um índice secundário que guarde (bloco, slot) só é válido se for construído **depois** da carga e **sem modificações** posteriores, que é o caso da bancada. Fica documentado como restrição; a alternativa robusta (guardar a PK) custa uma descida extra por registro.

---

## 4. O que a Fase 3 vai corrigir (prioridade)

1. **D2, D3:** atomicidade do `Insert` e `try/finally` em todos os pins.
2. **D1, D8:** `bulk_load` correto para qualquer `fill` e só sobre um arquivo novo.
3. **D4, D5:** métricas coerentes (`requests = hits + misses`; cursor com um pin por folha).
4. **D6, D14, D15:** checagem de tipo e de `n` na leitura, limpeza de slots e blocos, cursor com versão.
5. **D7, D9:** lista livre (se o grupo aprovar) e `bulk_load` em streaming.
6. **D10, D11, D12, D13:** otimizações de espaço e CPU.
7. **D16–D19:** só documentação, ou repasse para outras frentes.
