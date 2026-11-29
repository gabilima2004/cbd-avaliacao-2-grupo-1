# Mapa da documentação e das versões

## Fontes vigentes

| Assunto | Fonte atual |
|---|---|
| Como executar e navegar | [README](../README.md) |
| Requisitos, escopo validado e lacunas | [Auditoria final](AUDITORIA_FINAL.md) |
| Projeto, método, medidas e interpretação | [Relatório técnico](RELATORIO_TECNICO.md) |
| Procedência da assistência, comparação e revisão | [Relatório de IA](RELATORIO_IA.md), [TRACK_IA](TRACK_IA.md) e [POST_MORTEM](../POST_MORTEM.md) |
| Preparação e revisão da entrega | [Checklist](CHECKLIST_ENTREGA.md) |
| Dados finais e figuras | [Resultados](../results/) · [figuras](figuras/) · [gerador](gerar_figuras.py) |

## Fontes por frente e histórico

| Frente | Documentação individual | Evidência e uso |
|---|---|---|
| 1 · Arquivos, buffer e heap | [README](../buffer_heap/README.md), [seção técnica](relatorio/secao_tecnica_frente1.md) | [Prompt, bruto, testes, revisão e comparação LRU/FIFO](ia/frente1/). O microexperimento de localidade é independente da campanha final. |
| 2 · B+ primária | [Seção técnica](../arvore_b/RELATORIO_TECNICO_FRENTE2.md), [post-mortem](../arvore_b/POST_MORTEM_FRENTE2.md) | [Prompts](../arvore_b/prompts/), [código bruto](../arvore_b/ia_bruto/), [sondas e estresse](../arvore_b/review/) e [CSVs da frente](../arvore_b/resultados/). |
| 3 · Hash externo | README inicial em `git show 7322f9a:README.md`, [código atual](../hash_externo/) | [Prompt](ia/prompt.txt), [bruto](ia/core_v1.py), [testes iniciais](ia/testes_final.txt) e [integração](ia/integracao_frente3_notas.txt). |
| 4 · B+ secundária e seleções | [Documento original da frente](FRENTE4.md) | [Prompts, testes, bruto e primeira bancada](ia/frente4/). O documento registra limitações anteriores à integração. |
| 5 · Nested-loop e sort-merge | [Seção técnica original](relatorio/secao_tecnica_frente5.md) | [Prompts, bruto, reprodutores e resultados](ia/frente5/). O fechamento corrigiu a reserva de página no sort-merge. Os custos atuais ficam no relatório técnico. |
| 6 · PHJ e bancada | [Operador](PARTITION_HASH_JOIN.md), [bancada experimental](BANCADA_EXPERIMENTAL.md), [resultados iniciais](RESULTADOS_PARTITION_HASH_JOIN.md) e [campanha intermediária](RELATORIO_CAMPANHA_PHJ.md) | [Prompts consolidados, bruto versionado e revisão](ia/frente6/). Contagens e cenários desses documentos descrevem as respectivas etapas. |

Os rascunhos de `docs/relatorio/`, documentos por frente, figuras antigas e CSVs intermediários ficam arquivados logicamente em seus caminhos originais. Scripts e links históricos continuam podendo apontar para esses arquivos. As figuras finais usam os três CSVs com prefixo `auditoria_` em `results/`. Os CSVs das campanhas intermediárias continuam disponíveis para comparações históricas.

## Higiene da árvore de trabalho

`.tools/`, `__pycache__/` e `*.pyc` são ignorados pelo Git. As bancadas usam diretórios temporários para dados e corridas. Evidências repetidas ou parciais, como a primeira campanha de seleção e a repetição dos cenários clustering, preservam comparações de fases e seguem em `docs/ia/`.
