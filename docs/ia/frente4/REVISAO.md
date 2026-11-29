# Frente 4 — revisão e evidências de IA

## Escopo

B+ secundária, seleções e integração com os módulos reais. A organização
física do hash é responsabilidade da frente 3, que já tem implementação na
branch `frente-3-hash-externo`. O complemento duplicado foi retirado desta
contribuição, inclusive dos commits e das campanhas. A branch da colega
não foi alterada. A integração desse recurso continua separada.

## Validação atual

166 testes, 1.440 medições de seleções, 810 dos três joins e
20 casos/60 estados de ocupação antes/depois de manutenção.
Saídas e CSVs em `auditoria_final/`.

```powershell
python tests/validar_entrega.py --saida results/validacao_ultima_execucao
python tests/verificar_integracao_frente4.py
```

As campanhas usam módulos reais, seed 42, blocos de 4 KiB, pool 32,
trabalho até 16, LRU/FIFO e três repetições frias. Pequena=248 e grande=3.968,
com classificação pelos blocos físicos. Os quatro operadores de faixa têm
respostas próximas de 1%/50%. Igualdade UNIQUE é busca pontual.
SQLite verifica os resultados fora do intervalo medido.

## Bruto e casos preservados

| Etapa | Bruto | Evidência antes/depois |
|---|---|---|
| B+ secundária e seleções | `codigo_bruto_v1/`: sete arquivos completos com hashes originais | `falha_limite_none_antes.txt` / `falha_limite_none_depois.txt`: validar limite na entrada. |
| B+ primária real | `integracao_main/antes_vinculo_core.py` | `integracao_main/regressoes_antes.txt` / `regressoes_depois.txt`: codec/campos e RIDs obsoletos após manutenção. |
| Origem do índice | mesma etapa | `integracao_main/origem_indice_antes.txt` / `origem_indice_depois.txt`: conferir identificador do arquivo além da geração. |
| Diagnóstico de custos | fragmento exato `auditoria_final/casos_falhos/custo_altura_v1.txt` | `auditoria_final/selecoes_v1.txt` / `selecoes_execucao.txt`: atributo height inexistente substituído pela profundidade real. |
| Auditoria de ocupação | fragmento exato `auditoria_final/casos_falhos/retorno_delete_v1.txt` | `auditoria_final/auxiliares/ocupacao_manutencao_v1.txt` / `ocupacao_manutencao.txt`: respeitar retorno None do heap e conferir estado completo. |

O prompt original da frente 4 está em `docs/ia/frente4/prompt.txt`. O código bruto e as evidências de revisão estão preservados.

O estresse cobre 11 mil chaves, divisão até a raiz, redistribuição/fusão,
ocupação mínima, listas de RIDs, reuso, 5 mil operações intercaladas,
2.560 manutenções em oito sementes, persistência e buffer de três páginas.
Os simulados ficam nos testes unitários históricos, identificados em
[FRENTE4.md](../../FRENTE4.md); não produzem medidas de desempenho.

`bench_v1.csv` é a primeira campanha, anterior à B+ primária real.
Os 594 resultados e estresses das demais frentes ficam separados em
`auditoria_final/legadas/` e `auxiliares/`, como regressão da integração.
Um manifesto unificado confere o código atual e as evidências retidas.
