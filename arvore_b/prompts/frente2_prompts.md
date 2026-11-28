# Frente 2 – Árvore B+ primária · Log de prompts

**Ferramenta:** Claude (Anthropic), modelo Claude Opus 5.5, interface de chat do claude.ai com ferramentas de execução de código.
**Uso:** geração do código da Árvore B+ primária, code review do código gerado, testes e textos de apoio ao relatório.
**Convenção:** os prompts estão transcritos **literalmente**, na ordem em que foram enviados. Abaixo de cada um há um resumo do que a IA devolveu e onde o resultado está no repositório.

---

## Prompt 0 – Pedido do prompt otimizado

**Data:** 15/11/2026, 22:06
**Anexos:** `Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf` (enunciado) e `Plano_de_trabalho_CBD.docx` (divisão do grupo)

> Faça um prompt para eu enviar para você de forma otimizada para eu resolver esse trabalho:
> o pdf adicionado é o que deve ser feito no trabalho
> o documento adicionado, plano de trabalho é a divisão das partes do trabalho, a minha é a parte 2

**Resposta da IA:** leu os dois anexos e redigiu o prompt estruturado usado no Prompt 1, dividindo a Frente 2 em seis fases (0 a 5). A divisão serve para que o código bruto fique preservado antes de qualquer correção, como exige o item 7.2 do enunciado.

---

## Prompt 1 – Prompt principal (Fase 0: decisões de projeto)

**Data:** 15/11/2026, 22:08
**Anexos:** os mesmos do Prompt 0

```
CONTEXTO
Sou aluno de Construção de Banco de Dados (UFRJ, 2026.2, prof. Milton Ramirez). Em anexo estão o enunciado da Avaliação 2 (PDF) e o plano de trabalho do grupo (DOCX). Somos 6 pessoas, e a minha parte é a FRENTE 2: ÁRVORE B+ PRIMÁRIA. A entrega é em 22/11/2026. Leia os dois anexos antes de começar e siga o plano do grupo quando ele divergir de sugestões genéricas do enunciado.

O QUE É MINHA RESPONSABILIDADE
Implementar o arquivo de dados com organização primária em Árvore B+ (as folhas guardam os registros completos), em duas variantes:
  (a) chave UNIQUE (ex.: Aluno.aluno_id)
  (b) chave NOT UNIQUE (ex.: Inscricao.aluno_id ou Aluno.faixa_cr)
com busca por igualdade, busca por faixa (<, <=, >, >=) e leitura em ordem.
Fora do meu escopo: o buffer e o heap (frente 1), o hash (frente 3), a B+ SECUNDÁRIA e as seleções (frente 4) e as junções (frentes 5 e 6). Não implemente essas partes, mas minha B+ precisa se encaixar nelas.

PADRÕES DO GRUPO (obrigatórios)
- Python 3, só a biblioteca padrão (sqlite3 apenas para conferir resultados).
- Blocos de 4 KiB. O bloco 0 é o cabeçalho e o bloco n começa em n*4096. Novos blocos vão para o fim do arquivo.
- Registros fixos de 128 bytes, com campos inteiros e preenchimento.
- Buffer pool de 32 páginas (1 página = 1 bloco), LRU como base e FIFO para comparação. Junções usam até 16 páginas de trabalho.
- Sem prefetch, sem toss-immediate e sem prioridade para páginas de índice.
- TODO acesso a bloco passa pelo buffer:
    page = buffer.pin(arquivo, bloco)
    buffer.unpin(arquivo, bloco, dirty=True/False)
  Todo pin precisa de um unpin, e toda página alterada é liberada com dirty=True.
- Interface comum das tabelas (heap, B+ e hash):
    tabela.scan_pages()                                  -> registros de uma página de dados por vez
    tabela.find_equal(campo, valor, acesso)              -> iterador de registros
    tabela.find_range(campo, limite, operador, acesso)   -> iterador de registros
  acesso ∈ {"scan", "primary", "secondary"}
- Base de teste: Aluno(aluno_id, dre, faixa_cr 0..99) e Inscricao(inscricao_id, aluno_id FK, turma_id). Semente 42. Tabela pequena com 248 registros (8 blocos no heap) e grande com 3.968 (128 blocos). Preciso informar quantos blocos cada uma ocupa na B+.

COMO QUERO TRABALHAR (em fases; espere meu "ok" entre elas)
O trabalho exige guardar o código BRUTO gerado pela IA antes de qualquer correção e depois fazer um code review crítico desse código (relatório de IA e POST_MORTEM.md). Por isso:

FASE 0 – Decisões de projeto. Antes do código, proponha uma tabela com cada decisão, a alternativa preterida e a justificativa em 1 a 2 linhas:
  - layout do bloco 0 (cabeçalho: raiz, altura, nº de registros, nº de blocos, tipo de chave etc.)
  - estrutura do nó interno (chave + ponteiro, cabeçalho do nó), com o cálculo do fan-out para 4 KiB
  - estrutura da folha (registros de 128 B, nº de registros por folha, ponteiro para a próxima folha e, se fizer sentido, para a anterior)
  - tratamento de chaves repetidas (variante NOT UNIQUE): como as duplicatas atravessam folhas e como a busca acha a primeira ocorrência
  - ocupação mínima e regras de divisão, redistribuição e fusão
  - carga: bulk loading × inserção registro a registro (qual usar na carga da bancada e qual manter para manutenção)
  - fórmulas de custo dos livros-texto (Elmasri/Navathe e Silberschatz) para altura, busca por igualdade, faixa e scan, aplicadas aos nossos parâmetros

FASE 1 – Código bruto. Gere bplustree.py implementando Open, Reset, Find, FindNext, Read, Insert, Delete, Close, Scan, FindAll, FindOrdered, Reorganize (se pertinente), bulk_load, scan_pages, find_equal e find_range. Inclua um MockBuffer simples (pin/unpin com contadores de leituras, gravações, requisições e acertos) para eu testar sem depender da frente 1. Não corrija nada depois: esta versão será a "bruta".

FASE 2 – Code review crítico do próprio código da Fase 1. Procure ativamente e aponte linha a linha:
  - leitura de bloco fora do buffer (contagem subestimada)
  - pin sem unpin, ou página alterada sem dirty=True
  - busca binária sobre registros do arquivo em vez de descida pela árvore/blocos
  - B+ que não mantém a ocupação mínima, não encadeia as folhas ou não propaga a divisão até a raiz (incluindo a criação de uma nova raiz)
  - busca NOT UNIQUE que perde duplicatas que começam na folha anterior
  - offsets ou tamanhos fora da faixa do bloco
  - estruturas Python (listas/dicts) que carregam a tabela inteira na memória
  - complexidade e eficiência
  Classifique cada problema em correção, desempenho ou robustez.

FASE 3 – Versão refatorada com as correções, e um registro "antes → depois" de cada uma.

FASE 4 – Testes (unittest):
  - divisão de folha, divisão de nó interno e crescimento da raiz forçados (use uma ordem pequena configurável para testar)
  - busca com valores repetidos que atravessam várias folhas
  - delete com redistribuição e com fusão
  - invariantes verificados após cada operação: ordenação, ocupação mínima, encadeamento das folhas, mesma altura em todas as folhas, pins pendentes = 0
  - conferência dos resultados contra o sqlite3 com os mesmos dados
  - TESTE DE ESTRESSE: milhares de inserts/deletes aleatórios (semente 42) com verificação dos invariantes, comparando a versão bruta com a refatorada (correção, blocos lidos e tempo)

FASE 5 – Medições e textos:
  - script que gera um CSV com: configuração, variante (unique/not unique), operação, acesso efetivo, leituras e gravações físicas, requisições, acertos, taxa de acerto, nº de blocos (folhas, internos e total), custo estimado e custo medido
  - seleções: dre = valor (pontual), faixa_cr < 1 (~1%) e faixa_cr < 50 (~50%), com buffer vazio e contadores zerados, 3 repetições ou mais até a variação ficar abaixo de 5%, com LRU e FIFO
  - textos para o relatório: justificativa técnica da minha parte, análise estimado × medido e minha seção do POST_MORTEM.md

FORMATO DAS RESPOSTAS
- Responda em português.
- Código completo em arquivos (não em trechos soltos), com nomes de arquivo claros.
- Ao fim de cada fase, liste os pontos que eu devo saber explicar na apresentação oral.
- Se algo depender do professor ou de outra frente (ex.: formato exato do registro ou como o índice clustering se apoia na minha B+), sinalize e assuma um padrão razoável, sem travar.

Comece pela FASE 0.
```

**Resposta da IA (Fase 0):** uma tabela com 15 decisões de projeto, cada uma com a alternativa preterida e a justificativa. Os principais resultados:
- 31 registros por folha; fan-out de 510 (UNIQUE) e 340 (NOT UNIQUE, com chave composta (chave, PK)); ocupação mínima de 16 registros por folha.
- Layouts em bytes do bloco 0, da folha e do nó interno.
- Ocupação prevista com bulk loading: tabela pequena com 10 blocos e grande com 130, altura 2 nas duas.
- Fórmulas de custo de Elmasri/Navathe e Silberschatz aplicadas aos nossos parâmetros.
- Pendências com outras frentes: formato do registro, alocação de blocos, ponteiro (RID × PK) da B+ secundária e índice clustering.

---

## Prompt 2 – Aprovação da Fase 0 (gera a Fase 1)

**Data:** 15/11/2026, 22:11

> ok

**Resposta da IA (Fase 1):** gerou o **código bruto**, preservado sem alterações em:
- `arvore_b/ia_bruto/bplustree.py`: a Árvore B+ completa.
- `arvore_b/ia_bruto/mock_buffer.py`: um buffer pool simulado com LRU/FIFO e contadores.

Teste de fumaça feito pela IA: carga de 3.968 registros gerou 128 folhas, 1 nó interno e altura 2 (130 blocos, como previsto). A busca por igualdade custou 2 leituras físicas. 3.000 inserções e remoções aleatórias com a ordem reduzida (4/4) deram resultados corretos e 0 pins pendentes. A primeira anomalia apareceu aqui: 210 blocos FREE em 320.

---

## Prompt 3 – Pedido de explicação

**Data:** 15/11/2026, 22:19

> me explique o que foi feito

**Resposta da IA:** explicação didática do problema, do funcionamento da árvore (analogia com uma lista telefônica), do papel de cada arquivo e de cada grupo de funções, e do motivo de a versão ser chamada de "bruta". Nenhum código foi gerado.

---

## Prompt 4 – Fase 2: code review

**Data:** 15/11/2026, 22:20

> proxima fase

**Resposta da IA (Fase 2):** um code review linha a linha do código bruto, com sondas executáveis como evidência de cada defeito:
- `arvore_b/review/REVIEW_FASE2.md`: 19 defeitos classificados (correção, desempenho, robustez, métrica) e a verificação, item por item, dos pontos de atenção do enunciado (7.1).
- `arvore_b/review/sondas.py` e `arvore_b/review/sondas2.py`: programas que provocam cada defeito.

Defeitos mais graves: `bulk_load` com `fill < 1` abaixo da ocupação mínima (D1), registro fantasma num `Insert` que falha (D2), pins vazados em qualquer exceção (D3) e contagem do buffer com requisições ≠ acertos + faltas (D4).

A IA pediu uma decisão antes da Fase 3: reaproveitar os blocos livres (A) ou manter o padrão do grupo (B).

---

## Prompts 5 a 9 – Dúvidas de uso (sem geração de código da árvore)

**27/11/2026, 22:07:** *"me explique o que foi feito em cada parte até agora, e o objetivo principal do trabalho"*
→ resumo do objetivo do trabalho e de cada fase.

**27/11/2026, 22:09:** *"ta na parte 1, como eu testo o que foi feito"*
→ a IA gerou `arvore_b/ia_bruto/teste_fase_1.py`, com 4 testes do código bruto: carga, busca por chave, busca por faixa e estresse. O arquivo foi escrito **depois** do código bruto e só o executa; não o altera.

**27/11/2026, 22:13:** *"ta bom posso dar commit desse código da fase 1 antes de seguirmos para a 2?"*
→ instruções de organização do repositório e de git (commit + tag `frente2-bruto`).

**27/11/2026, 22:29:** erro `ModuleNotFoundError: No module named 'arvore_b'` ao rodar o teste.
→ **Diagnóstico:** ao mover os arquivos para `ia_bruto/`, o editor (VS Code) reescreveu automaticamente os imports para `from arvore_b.ia_bruto...`, inclusive no `bplustree.py`. **Correção:** voltar aos imports originais (`from mock_buffer import MockBuffer`) e restaurar os arquivos brutos a partir da versão gerada pela IA, para garantir que o código bruto commitado é idêntico ao original.

**27/11/2026, 22:35 e 22:37:** instruções de commit e pedido deste arquivo de log.

---

## Prompts 10 a 12 – Integração com a Frente 1 e Fase 3 (refatoração)

**27/11/2026, 22:46:** envio do `buffer.py` da Frente 1 (sem texto).
→ A IA comparou a API real com o `MockBuffer`: `pin`/`unpin` compatíveis; o D4 não existe no buffer real; `allocate()` substitui `pin_new`; é preciso decidir como separar as leituras de dados e de índice; e falta ver o `files.py`.

**27/11/2026, 22:47:** envio do `files.py` da Frente 1, com o texto:

> pode escolher

→ A IA escolheu (1) **lista livre de blocos** (opção A do D7) e (2) **dois arquivos por tabela** (`.dat` com as folhas, `.idx` com os internos), para usar a separação por kind das métricas da Frente 1. Gerou a versão refatorada:
- `arvore_b/bplustree.py`: versão corrigida, com marcas `[Dn]` em cada correção.
- `verifica_fase3.py`: repete as sondas da Fase 2 na versão nova (13/13 OK).
- `arvore_b/review/ANTES_DEPOIS_FASE3.md`: tabela antes → depois.

**Defeito introduzido pela própria IA na refatoração (N1):** ao separar os arquivos, o teste `leaf == self.root` passou a comparar números de bloco de arquivos diferentes, e a fusão deixava de acontecer. O estresse detectou o erro no passo 127; a correção foi `self.height == 1`. Depois disso, a bateria passou a verificar os invariantes a cada operação.

---

## Prompts 13 a 20 – Commits das Fases 2 e 3 (sem geração de código)

**27/11/2026, 22:56 a 23:21:** commits feitos "por parte" (Fase 2 e Fase 3), reenvio dos arquivos e ajuste do import do `verifica_fase3.py` para o pacote real da Frente 1 (`buffer_heap`), descoberto com `git ls-files`. `verifica_fase3.py` na máquina do aluno: 13/13 OK; D11 de 15,8 µs (bruto) para 3,9 µs (refatorado).

---

## Prompt 21 – Fase 4: testes

**27/11/2026, 23:22**

> vamos para a parte 4

**Resposta da IA (Fase 4):**
- `arvore_b/tests/test_bplustree.py`: 37 testes `unittest` (estrutura, duplicatas, redistribuição, fusão, invariantes a cada operação, buffer de 4 páginas com FIFO, robustez, SQLite, custos).
- `arvore_b/tests/estresse.py`: estresse bruto × refatorado (cenários E1 a E5), gravando `arvore_b/resultados/estresse_fase4.csv`.
- `arvore_b/review/RESULTADOS_FASE4.md`: tabelas e análise.

**Problemas encontrados pela IA durante a fase:**
1. Teste do SQLite sem `commit()`: o `rollback()` de um teste apagava os dados dos outros (defeito no código de teste).
2. Medição contaminada: verificar invariantes durante a carga poluía o buffer e fazia a versão refatorada parecer ler 10× mais. A IA dividiu cada cenário numa rodada de medição e outra de correção.
3. Custo real da lista livre: +1% de leituras na ordem real (151 de 553 blocos reaproveitados precisaram ser relidos), contra −73% de blocos no arquivo.

---

## Prompts 22 a 31 – Commit da Fase 4 e ajustes de execução no Windows

**27/11/2026, 23:32 a 23:51:** organização dos diretórios e commit da Fase 4. Dois problemas de ambiente:
1. `ModuleNotFoundError: buffer_heap` ao rodar o script pelo botão "Run" do VS Code. A IA acrescentou aos scripts de teste a inclusão da raiz do repositório no `sys.path`.
2. O estresse "parado" por mais de 3 minutos no Windows. Diagnóstico da IA: o `MockBuffer` bruto abre e fecha o arquivo a cada bloco (cerca de 40 mil vezes), e o antivírus inspeciona cada abertura. Correção no script de estresse: uma subclasse que mantém o arquivo aberto e conta igual ao original (contagens idênticas; o `ia_bruto/` não foi alterado). Na máquina do aluno, todos os números do estresse bateram exatamente com os da IA.

---

## Prompt 32 – Fase 5: medições e textos

**27/11/2026, 23:51**

> ok

**Resposta da IA (Fase 5):**
- `arvore_b/medicoes.py`: seleções do plano (`dre = valor`, `faixa_cr < 1`, `faixa_cr < 50` e as faixas opcionais em `aluno_id`) nas tabelas pequena e grande, com acesso primary e scan, LRU e FIFO, buffer frio, ≥ 3 repetições com CV < 5%, e uma carga quente de 1.000 buscas para comparar as políticas.
- `arvore_b/resultados/selecoes_frente2.csv`: o CSV no formato do plano.
- `arvore_b/review/RELATORIO_TECNICO_FRENTE2.md`: esquema físico, decisões justificadas, ocupação, estimado × medido com a explicação das diferenças, LRU × FIFO e recomendações.
- `arvore_b/review/POST_MORTEM_FRENTE2.md`: a seção da Frente 2 para o `POST_MORTEM.md`.

**Problemas encontrados pela IA durante a fase:**
1. Com 20 valores, `dre = v` por scan deu 49 leituras contra 64 estimadas: efeito de amostragem. A amostra foi aumentada para 100 (58,3 contra 64).
2. Arredondamento no CSV: 1 leitura de índice em 1.000 consultas aparecia como 0,00. Foram acrescentadas colunas com os totais.
3. Um número da Fase 3 (`faixa_cr >= 50`) foi citado com dados de outro gerador e corrigido ao ser remedido com a base da Fase 5.