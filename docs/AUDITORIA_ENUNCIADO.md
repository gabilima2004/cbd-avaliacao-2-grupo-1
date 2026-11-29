# Auditoria do enunciado — contribuição da frente 4

Esta conferência delimita B+ secundária, seleções e suas integrações.
Não atribui à frente 4 a implementação de todas as organizações do grupo.

| Requisito | Cobertura retida |
|---|---|
| §4.2 — B+ secundária NOT UNIQUE | Uma chave por valor e listas paginadas de RIDs; divisão, redistribuição/fusão e reuso. Heap e hash normais reais, além do adaptador para B+ primária. |
| §4.2 — clustering | B+ primária no mesmo campo mantém ordem física. Organização física do hash pertence à frente 3, implementada em sua branch; falta integrar essa solução à main. Esta contribuição recusa o cenário em hash explicitamente. |
| §5.2 — seleções | Igualdade UNIQUE e quatro desigualdades NOT UNIQUE, scan/primary/secondary onde disponíveis: 480 cenários/1.440 medições. Faixa no hash primário registra scan efetivo. |
| §5.2 — seletividade | Cerca de 1%/50% nas quatro faixas, com percentual real no CSV. Igualdade UNIQUE retorna no máximo uma linha. |
| §5.1 — integração dos joins | 15 layouts, cinco acessos a..e, três algoritmos, três tamanhos e LRU/FIFO: 810 medições. Algoritmos das frentes 5/6 são reutilizados. |
| §5.1 — referência | SQLite com NATURAL JOIN literal, preservando multiplicidades. O monitor retorna pares; retirar a segunda cópia da FK produz as cinco colunas da junção natural. |
| §6 — método | Seed 42, 4 KiB, pool 32, trabalho até 16, três repetições frias. Pequena=248 e grande=3.968; classificação conferida pelos blocos físicos. |
| §6.1 — indicadores | E/S, requests, hits/misses, ocupação e custos estimados nos CSVs. Ocupação após carga/exclusão/reinserção: 20 casos/60 estados nas cinco organizações. Secundário reconstruído após o lote. |
| §7 — IA | Prompts, sete arquivos brutos originais, casos falhos antes/depois, revisão e POST_MORTEM. 166 testes incluem os 37 nativos da B+ primária. |

Código do buffer, heap, B+ primária, hash e joins é das frentes responsáveis.
Os testes de integração utilizam esses módulos reais. Os simulados históricos
são identificados na revisão e não sustentam os números físicos.
As 594 medições anteriores e estresses das outras frentes são preservados
como regressão, sem atribuição de autoria à frente 4.

```powershell
python tests/validar_entrega.py --saida results/validacao_ultima_execucao
python tests/verificar_integracao_frente4.py
```

Procure `Ran 166 tests`, `MEDICOES=1440`, `MEDICOES=810`,
`CLASSIFICACAO_FISICA=OK` e `HASHES=OK`.
Custos e apresentação: `docs/FRENTE4.md`. E/S é a referência; tempo de relógio
é informativo. Faixas amplas com RIDs espalhados podem custar mais que scan.

## Integração e entrega do grupo

Clustering no hash deve vir da branch `frente-3-hash-externo`. Sua proposta
usa uma cópia adicional ordenada; a própria documentação dela registra
a interpretação a confirmar com o professor. Essa implementação não foi
substituída nem importada nesta revisão.
PDFs finais, capa com nomes/DRE, slides e postagem no AVA dependem do grupo.
Os testes sustentam os casos executados, não ausência absoluta de defeitos.
Não há transações, recuperação de falhas ou escrita concorrente.
