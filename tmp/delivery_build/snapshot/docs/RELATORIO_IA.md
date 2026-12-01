# Avaliação 2 · Relatório de uso de IA

**Universidade Federal do Rio de Janeiro · Construção de Banco de Dados · Grupo 1**

**Professor** Milton R. Ramirez

**Integrantes e DREs** Pedro Araújo Lima - DRE 123492138 · Dimitri Ramos Vidigal - DRE 122138668 · Cecilia Nogueira Rosa - DRE 123128323 · Nicollas Viellas Lee - DRE 123704789 · Gabriella Lima - DRE 123257839 · Giulia Cadorin - DRE 122105940

## 1. Método e colaboração

O grupo dividiu o problema em seis frentes e fixou contratos físicos e de consulta no [plano](../Plano_de_trabalho_CBD.docx). A IA ajudou a propor desenhos, produzir primeiras versões, criar sondas e organizar testes e documentação. As decisões de projeto foram confrontadas com o enunciado, com invariantes de páginas, com medições de E/S e com SQLite. A cronologia e a proveniência de cada registro estão no [TRACK_IA](TRACK_IA.md). A fidelidade do registro depende da evidência disponível em cada frente.

Os artefatos brutos ficam no caminho original. Os resultados de versões diferentes aparecem com sua fase, carga e fonte. Testes com dublês validam contratos, e as campanhas físicas rodam com o buffer real. Falhas de testes, integração e captura de saída são identificadas separadamente dos defeitos do operador.

## 2. Evidências e revisão das seis frentes

| Frente | Prompts e código inicial | Problema confirmado, correção e evidência |
|---|---|---|
| 1 · Buffer e heap | [Prompt](ia/frente1/prompt.txt) · [bruto](ia/frente1/codigo_bruto_v1/) | Inserções buscavam vagas com scans repetidos. Foi usada uma lista persistente de páginas com vaga. Também se passou a abrir espaço no pool antes de reservar um bloco ou ler do arquivo. Na carga de 3.968 registros, as leituras passaram de 239.440 para 0. Na varredura fria, ficaram em 128 nas duas versões. [Revisão e medição](ia/frente1/REVISAO_E_POST_MORTEM_FRENTE1.md) |
| 2 · B+ primária | [Log](../arvore_b/prompts/frente2_prompts.md) · [bruto](../arvore_b/ia_bruto/bplustree.py) | Entrada inválida podia prender uma página e deixar registro fantasma. O código passou a validar antes de alterar páginas e a liberar pins em contexto. Sondas também encontraram ocupação abaixo do mínimo no bulk load e falta de reuso dos blocos livres. No estresse com entradas inválidas, a versão bruta parou de trabalhar após saturar o pool e a refatorada terminou com zero pins pendentes. [Antes/depois](../arvore_b/review/ANTES_DEPOIS_FASE3.md) · [estresse](../arvore_b/review/RESULTADOS_FASE4.md) |
| 3 · Hash externo | [Prompt](ia/prompt.txt) · [bruto](ia/core_v1.py) · [init original](ia/init_v1.py) | Os seis testes iniciais passaram, incluindo busca e exclusão em overflow e 3.968 inserções com comparação SQLite. A falha observada na primeira execução era a captura de stderr pelo PowerShell. O runner passou a preservar a saída e o código real. A integração posterior acrescentou uso do buffer real e leitura por RID. [Teste inicial](ia/testes_primeira_execucao.txt) · [teste final](ia/testes_final.txt) · [integração](ia/integracao_frente3_integrados.txt) |
| 4 · B+ secundária e seleções | [Prompt](ia/frente4/prompt.txt) · [bruto e manifestos](ia/frente4/codigo_bruto_v1/) | A API aceitava `None` como limite e devolvia todos os registros. O mesmo reprodutor verificou a rejeição explícita após validar chave e operador antes de percorrer a árvore. A revisão registra outras falhas da primeira suíte e o estresse. [Antes](ia/frente4/falha_limite_none_antes.txt) · [depois](ia/frente4/falha_limite_none_depois.txt) · [revisão](ia/frente4/REVISAO.md) |
| 5 · Duas junções | [Prompt](ia/frente5/prompt.txt) · [bruto](ia/frente5/codigo_bruto_v1/) | O nested-loop contava registros em vez de páginas de lote. O sort-merge fazia merge desnecessário e usava heap como arquivo de corrida. Na revisão, o mesmo reprodutor passou de cinco falhas para zero. No grande–grande em heap, a revisão histórica baixou a E/S de 1.298 para 832. A auditoria final reservou uma página de escrita e mediu 874 na matriz atual. [Revisão](ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md) · [auditoria](AUDITORIA_FINAL.md) |
| 6 · PHJ e bancada | [Registro consolidado](ia/frente6/PROMPTS.md) · [referência do bruto versionado](ia/frente6/codigo_bruto_v1/README.md) | Partições de 70 e 65 registros empatavam em páginas. A política passou a desempatar por registros. A revisão acrescentou `max_build_records`, protegeu o workspace contra reentrância e corrigiu o acúmulo de nomes de temporários em mapas de contadores. [Revisão e resultados](ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md) |

## 3. Validação, estresse e correções da integração

As suítes isoladas cobriram overflow, negativos, chaves repetidas, ocupação mínima, splits, fusões, dirty e iteração lazy. A integração com arquivos reais verificou persistência, buffer frio, expulsão e a soma dos contadores. O estresse usou skew, pools pequenos, invalidade de entrada, remoção/reinserção e temporários. SQLite foi usado para conferência de tuplas nos testes e de contagem e checksum nas campanhas. [Notas da integração](ia/integracao_frente3_notas.txt) · [Validação final](ia/validacao_entrega.txt)

Na B+ primária, rodar o verificador de invariantes dentro da medição contaminou o cache e chegou a inflar leituras. Separar as rodadas de validação e medição tornou o resultado interpretável. Na integração, a expectativa de que todos os operadores reportariam apenas `scan` falhou no sort-merge, que também precisava ordenar no cenário testado. Um teste esperava ainda um único índice por configuração. Ambas as asserções foram atualizadas para o contrato observado. Na auditoria, a reserva adicional de uma página de escrita exigiu recalcular as corridas e atualizar as expectativas de custo. [Estresse B+](../arvore_b/review/RESULTADOS_FASE4.md) · [Falhas intermediárias](ia/integracao_frente3_suite_completa_primeira_execucao.txt) · [Notas da auditoria](ia/auditoria_notas.txt)

O fechamento registrou 155 testes, 1.680 seleções e 1.080 junções. A repetição de 324 cenários de execução com clustering reproduziu todos os campos da matriz, com variação apenas no relógio. Onde o material histórico não permite uma comparação direta de desempenho, a evidência fica restrita à correção ou à reprodução do caso observado. [Matriz e evidências](AUDITORIA_FINAL.md#verificação-final)

## 4. Análise crítica e conclusão

A IA acelerou a primeira implementação e a criação de baterias, mas propostas aparentemente corretas em entradas válidas revelaram problemas em exceções, páginas parciais, custo externo e metadados. A execução de sondas, o julgamento da equivalência dos experimentos e a revisão das conclusões exigiram conferência em código e em dados. O histórico também contém falhas de teste e de instrumentação. Preservar esses casos ajuda a explicar por que um resultado funcional correto pode coexistir com custo incorreto ou violação de contrato.

A contribuição humana que o registro permite demonstrar está nas decisões documentadas, na seleção dos casos de teste e na avaliação dos custos e limitações. Os registros disponíveis sustentam essas atribuições por frente. O [post-mortem do grupo](../POST_MORTEM.md) reúne os aprendizados e encaminhamentos.
