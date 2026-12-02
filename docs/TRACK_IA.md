# Histórico colaborativo do uso de IA

Os registros são atribuídos às frentes quando a evidência identifica a responsabilidade. As datas dos commits referem-se ao Git e podem diferir das datas das conversas. As referências apontam para os prompts completos ou para os registros existentes, conforme a fidelidade declarada por cada frente.

## 1. Planejamento e contratos compartilhados

O enunciado orientou o [plano de trabalho](../Plano_de_trabalho_CBD.docx). O plano define seis frentes, uma por pessoa, e a estratégia de começar em paralelo com fontes pequenas ou simuladas. Fixou blocos de 4 KiB, registros de 128 B, 32 páginas no buffer, 16 páginas de trabalho e dados de 248/3.968 registros com semente 42. Também especificou `pin/unpin`, `scan_pages`, seleções por caminho explícito e junções em fluxo. O plano disponível documenta as decisões do grupo. O [log da frente 2](../arvore_b/prompts/frente2_prompts.md) preserva pedidos de orientação e aprovação do desenho da B+ dessa frente. O prompt coletivo de origem do plano permanece indeterminado.

## 2. Implementação e revisão por frente

| Frente e marco no Git | Objetivo e registro da interação | Contribuição e verificação documentadas |
|---|---|---|
| 1 · Arquivos, buffer e heap · 15/11, `a54911c` | Gerar os componentes físicos e testes de expulsão, persistência e carga. [Prompt](ia/frente1/prompt.txt) | A primeira proposta forneceu o heap e o pool. A revisão introduziu a lista de vagas, conferiu a ordem da alocação e mediu o efeito em E/S. [Revisão](ia/frente1/REVISAO_E_POST_MORTEM_FRENTE1.md) |
| 3 · Hash externo · 15/11, `7322f9a` | Implementar hash estático UNIQUE e NOT UNIQUE e hash secundário. [Prompt](ia/prompt.txt) | A primeira versão e os simulados permitiram criar e buscar chaves em overflow. A bancada isolada passou seis testes. O pipeline PowerShell exigiu correção na captura de saída. [Saída inicial](ia/testes_primeira_execucao.txt) · [saída final](ia/testes_final.txt) |
| 4 · B+ secundária e seleções · 15/11, `6b5fa15` | Gerar índice com uma entrada por chave, testes e experimento de seleções. [Prompt](ia/frente4/prompt.txt) | O código bruto ficou preservado antes da revisão. Um limite inválido na API foi reproduzido e corrigido. Testes passaram a diferenciar fontes reais e simuladas. [Evidências](ia/frente4/REVISAO.md) |
| 6 · PHJ e bancada · 17/11, `4b70881`, `3e43787`, `7c4384d` | Planejar, gerar o PHJ, testar e automatizar campanhas. [Registro consolidado](ia/frente6/PROMPTS.md) | O operador materializa partições pelo buffer. A revisão resolveu o desempate do lado de build, registrou o pico lógico de memória e testou liberação de temporários. [Revisão](ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md) |
| 5 · Nested-loop e sort-merge · 24/11, `e6920ab` | Implementar as duas junções e confrontar as contagens com as fórmulas de custo. [Prompt](ia/frente5/prompt.txt) | A revisão identificou o lote em registros em vez de páginas e E/S extra de ordenação. O mesmo reprodutor passou de cinco falhas para zero na revisão original. [Revisão](ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md) |
| 2 · B+ primária · 27–28/11, `8f9a114`, `aac65d1`, `5b9352c`, `ccc34ed`, `4874ea7` | Aprovar desenho, gerar a versão inicial, usar sondas de revisão, integrar e medir. [Log de prompts](../arvore_b/prompts/frente2_prompts.md) | Preservou a árvore bruta e o buffer simulado. A versão integrada validou entradas antes de gravar, reaproveitou páginas livres e corrigiu vazamento de pin. O SQLite e o estresse verificaram a refatoração. [Resultados](../arvore_b/review/RESULTADOS_FASE4.md) |

Os rascunhos por frente preservam escolhas, condições de teste e medidas de cada versão. A [revisão consolidada](RELATORIO_IA.md) indica quais comparações sustentam as conclusões atuais.

## 3. Testes em paralelo e integração

Os primeiros testes combinaram dublês e infra real. Dublês permitiram exigir dirty, observar liberação de páginas e provocar overflow ou splits. Arquivos reais passaram a validar reabertura, expulsão, LRU/FIFO e contadores. O oráculo SQLite passou a ser usado para validar resultados sem interferir no buffer medido. O merge da frente 3 está em `336c0d8`, o da frente 2 em `c2f97a8`, o da frente 1 em `1195a09` e a junção das contribuições de bancada em `ff0b152`.

A integração local trouxe os arquivos da frente 4 de `6b5fa15`, conectou a leitura por RID e registrou o acesso real das seleções e junções. O primeiro fechamento obteve 154 testes e 360/756 medições de seleção/junção. Uma asserção que esperava `scan` para o sort-merge foi ajustada para o caminho observado `scan+sort`. Outra foi atualizada para receber índices dos dois lados. [Registro e saídas](ia/integracao_frente3_notas.txt)

## 4. Auditoria final e preparação da entrega

O pedido de auditoria preservado solicitou clustering, ocupação antes/depois, revisão de memória/E/S e validação SQLite. A auditoria optou por uma cópia fisicamente agrupada, cuja aceitação está aberta ao professor. A revisão reservou uma página de escrita durante a formação das corridas e revalidou os custos. A suíte final passou 155 testes. A matriz final reuniu 1.680 seleções, 1.080 junções e 128 linhas de ocupação. O código integrado foi organizado no commit local `f92eb2b`. [Pedido e notas da auditoria](ia/auditoria_notas.txt) · [Auditoria](AUDITORIA_FINAL.md)

A etapa de preparação consolidou os relatórios, vinculou as fontes e gerou três gráficos de CSVs versionáveis. A validação da entrega repetiu os 155 testes. A revisão humana final deve conferir os créditos, conferir os DREs já preenchidos e escolher os recortes que o grupo consegue explicar na apresentação. [Pedido original](ia/prompt_consolidacao_entrega.txt) · [Relatório técnico](RELATORIO_TECNICO.md) · [Validação da entrega](ia/validacao_entrega.txt) · [Checklist](CHECKLIST_ENTREGA.md)

## Apêndice · exemplos retrospectivos ilustrativos

As perguntas abaixo foram redigidas na consolidação. São exemplos explicativos sem autoria individual atribuída.

- Como dividir as seis frentes e testar em paralelo usando contratos comuns?
- Como verificar busca e exclusão em overflow e forçar splits e fusões de uma B+?
- Como medir as páginas de trabalho da junção e conferir sua saída com SQLite?

## Revisão após o merge, 01/12/2026

O merge `1af3ac8` reuniu a documentação com a implementação mais recente da frente 4. O commit `32046ef` corrigiu incompatibilidades dos adaptadores, catálogo e montagem das configurações. A revisão seguinte atualizou os relatórios, recuperou literalmente o planejamento da frente 6 e repetiu a validação em série. As evidências novas estão em `results/pos_merge_2026_12_01/`; os totais antigos acima continuam associados às suas etapas.

Esta revisão documental foi assistida por IA. Não foi usada para atribuir uma revisão humana que não esteja comprovada. Os prompts incompletos das frentes 1 e 5 continuam identificados, e o primeiro código versionado da frente 6 não é apresentado como prova independente de ausência de edição anterior.
