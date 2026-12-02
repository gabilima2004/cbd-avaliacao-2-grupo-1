# CBD · Avaliação 2 · Grupo 1

Bancada em Python para comparar seleções e junções mestre–detalhe em heap, B+ e hash. A implementação integra seis frentes e mede transferências físicas de blocos por meio de um Buffer Pool compartilhado. A matriz final foi conferida com SQLite.

## Arquitetura

| Camada | Código | Responsabilidade |
|---|---|---|
| Bancada | [bancada/](bancada/) | Gerar Aluno e Inscrição, configurar os operadores, controlar a medição e exportar CSVs. |
| Execução | [selecoes/](selecoes/), [juncoes/](juncoes/), [partition_hash_join/](partition_hash_join/) | Seleções por caminho explícito, nested-loop em blocos, sort-merge e partition hash. |
| Armazenamento | [buffer_heap/](buffer_heap/), [arvore_b/](arvore_b/), [hash_externo/](hash_externo/), [indice_bmais/](indice_bmais/) | Heap, B+ e hash primários, índices secundários e cópia agrupada para acesso clustering. |
| Arquivos e páginas | [FileManager](buffer_heap/files.py), [BufferPool](buffer_heap/buffer.py) | Alocação e E/S de blocos de 4 KiB, pin/unpin, dirty, flush e LRU/FIFO. |

A configuração-base usa 32 páginas de buffer, até 16 de trabalho para junções e relações com 248 e 3.968 registros. A contagem física exclui a carga da base e a consulta de referência no SQLite. Os detalhes estão no [enunciado](Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf), no [plano](Plano_de_trabalho_CBD.docx) e no [relatório técnico](docs/RELATORIO_TECNICO.md).

## Executar e conferir

Python 3.11. Os testes e as bancadas usam a biblioteca padrão. A regeneração das figuras requer Matplotlib.

```powershell
python -m tests.todas_suites
python -m unittest -v tests.test_hash tests.test_integracao_hash_buffer
python tests/bench_frente4.py --saida "$env:TEMP/cbd-selecoes.csv"
python -m bancada.auditoria_juncoes --saida "$env:TEMP/cbd-juncoes.csv"
python -m bancada.ocupacao --saida "$env:TEMP/cbd-ocupacao.csv"
python docs/gerar_figuras.py
```

A regeneração das figuras lê os CSVs finais em `results/`. A suíte completa inclui testes isolados e de integração. A consolidação preservada registrou **155 testes aprovados** na [saída histórica](docs/ia/validacao_entrega.txt). Após integrar a linha mais recente da frente 4 com a entrega consolidada, `python -m tests.todas_suites` executou **168 testes, todos aprovados**, em 1º de dezembro de 2026.

## Fechamento após o merge

A revalidação anterior da integração registrou 168 testes, 1.440 seleções, 1.080 junções, 128 linhas de ocupação e 20 casos de manutenção em 60 estados. [Logs, CSVs e manifesto](results/pos_merge_2026_12_01/). Reproduza em um novo destino com `python tests/revalidar_pos_merge.py --saida results/nova_revalidacao`.

A base publicada era `193d832`. Após as correções técnicas locais, ainda sem commit, `python -m unittest discover` aprovou **171 testes**. Os totais das campanhas completas pertencem à revalidação anterior.

O fechamento sobre `193d832` exige um buffer compartilhado entre cada índice secundário e seus dados. Novas execuções distinguem E/S sequencial e aleatória em blocos do arquivo, com totais na bancada e detalhamento por arquivo em `BufferPool.stats()`. Os CSVs anteriores preservam o esquema e a proveniência da época.

Os PDFs atualizados estão em `output/pdf/` e o pacote em `output/Pacote_Entrega_Grupo_1.zip`. O pacote contém a cópia de trabalho revisada, inclusive arquivos ainda não commitados. Os links dos PDFs funcionam com a pasta `fontes` do pacote extraído. `docs/gerar_complementos.py` requer Matplotlib e `docs/gerar_relatorios.py` requer ReportLab.

## Documentos e resultados

- [Relatório técnico](docs/RELATORIO_TECNICO.md) · [relatório de IA](docs/RELATORIO_IA.md) · [histórico de uso de IA](docs/TRACK_IA.md) · [post-mortem](POST_MORTEM.md)
- [Checklist de postagem](output/CHECKLIST_AVA.md) · [Guia da bancada](docs/BANCADA_EXPERIMENTAL.md)
- [Seleções históricas, 1.680 medições](results/auditoria_selecoes_completa.csv) · [junções, 1.080 medições](results/auditoria_juncoes.csv) · [ocupação, 128 linhas por arquivo e fase](results/auditoria_ocupacao.csv)
- [Figuras finais](docs/figuras/) · [evidências e prompts](docs/ia/) · [testes](tests/)

O clustering usa uma cópia física adicional ordenada pelo campo secundário. A manutenção da cópia é feita por reconstrução em lote. A interpretação do §4.2 e as etapas finais de entrega estão no [checklist](output/CHECKLIST_AVA.md).
