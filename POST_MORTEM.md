# Post-mortem do Grupo 1

O [histórico colaborativo](docs/TRACK_IA.md) registra as interações e o [relatório de IA](docs/RELATORIO_IA.md) consolida prompts, código bruto, revisão e ensaios por frente. Este arquivo reúne os problemas que mais influenciaram os resultados e as decisões de integração.

| Frente | Achado e reação | Evidência |
|---|---|---|
| 1 · Arquivos, buffer, heap | A busca de vagas por scan dominava a carga. A lista persistente reduziu as leituras na carga histórica, enquanto o scan frio manteve o mesmo custo. A revisão corrigiu também a reserva de blocos quando o pool estava todo fixado. | [Revisão, bruto e antes/depois](docs/ia/frente1/REVISAO_E_POST_MORTEM_FRENTE1.md) |
| 2 · B+ primária | Entradas inválidas podiam prender pins e deixar registros fantasmas. A refatoração passou a validar antes de escrever e a liberar páginas em contexto. O reaproveitamento de livres economizou blocos, com algum custo de leitura na carga de manutenção. | [Sondas](arvore_b/review/REVIEW_FASE2.md) · [correções](arvore_b/review/ANTES_DEPOIS_FASE3.md) · [estresse](arvore_b/review/RESULTADOS_FASE4.md) |
| 3 · Hash externo | O teste inicial exercitou cadeias de overflow, unicidade, remoção e iteração sem pins retidos. Os seis testes funcionais passaram. O incidente foi o tratamento de stderr pelo PowerShell. O runner preservou o código de saída e a integração posterior validou persistência e E/S reais. | [Primeira saída](docs/ia/testes_primeira_execucao.txt) · [saída final](docs/ia/testes_final.txt) · [integração](docs/ia/integracao_frente3_integrados.txt) |
| 4 · B+ secundária e seleções | Um limite inválido `None` acidentalmente devolvia todos os registros. A revisão antecipou a validação e repetiu o mesmo reprodutor. Também ajustou testes que pressupunham igualdade entre tipos de RID e ocupação idêntica em ordens de inserção distintas. | [Revisão e reprodutores](docs/ia/frente4/REVISAO.md) |
| 5 · Nested-loop e sort-merge | O lote do nested-loop passou a contar páginas. A ordenação substituiu o heap por corridas sequenciais e limitou merges desnecessários. Na auditoria, foi reservada uma página de escrita, o que alterou o custo de corridas. | [Bruto e correções](docs/ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md) · [auditoria](docs/AUDITORIA_FINAL.md) |
| 6 · PHJ e bancada | O relato registra a adoção de desempate por registros; o primeiro commit preservado já contém a correção, sem o estado anterior. A métrica de pico lógico tornou o limite testável. A rejeição de reentrância e o cleanup de temporários protegeram o workspace e os contadores. | [Revisão, prompts e referência do bruto](docs/ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md) |

## O que mudou na integração

A integração passou de dublês para arquivos reais nos cenários físicos e registrou caminhos efetivos diferentes conforme o operador. Os testes de configuração passaram a aceitar índices dos dois lados e o rótulo `scan+sort`. O inventário registrou o custo em espaço da cópia agrupada. As expectativas de custo do sort-merge foram atualizadas para o orçamento corrigido. [Falhas da integração](docs/ia/integracao_frente3_notas.txt) · [auditoria](docs/ia/auditoria_notas.txt)

## Lições e limites

Comparar tuplas com SQLite testa correção funcional. Sondas de erro, invariantes de página e contadores de transferências revelam problemas diferentes. As validações do oráculo e o percurso de diagnóstico foram separados da janela de medição porque podem alterar o estado do buffer. Comparações históricas mantêm o contexto de cada versão. Um ganho observado no heap ou na B+ de uma frente depende de sua carga, e a auditoria final explicita o custo de manter o orçamento dos operadores.

O grupo deve confirmar a interpretação do clustering com cópia adicional e revisar a narrativa experimental antes da entrega. O [checklist](docs/CHECKLIST_ENTREGA.md) concentra esses encaminhamentos.

## Validação mais recente da frente 4 antes da consolidação

A linha mais recente da frente 4 substituiu os dublês pela B+ primária real e
passou a detectar RIDs obsoletos por geração persistente e identificação do
arquivo base. Sua suíte registrou 166 testes aprovados, 1.440 medições de
seleções, 810 medições dos três algoritmos de junção e 20 casos de manutenção
com 60 estados auditados. As evidências continuam preservadas em
`docs/ia/frente4/auditoria_final/` e são descritas em
[`docs/ia/frente4/REVISAO.md`](docs/ia/frente4/REVISAO.md).

Na consolidação, essa implementação mais recente da B+ secundária e das
seleções foi mantida. A cópia fisicamente ordenada para clustering veio da
linha de integração das demais frentes e permanece sujeita à ressalva de
interpretação indicada no relatório técnico.

## Fechamento após o merge e revisão dos relatórios

O commit `32046ef` corrigiu incompatibilidades de integração que não apareciam nas suítes isoladas: propriedade de acesso sem setter, campo opcional no catálogo de hash, criação de índices sobre outros primários e retorno de layout com quatro elementos. A validação atual está em `results/pos_merge_2026_12_01/`, separada dos registros de 155 e 166 testes.

Os relatórios passaram a distinguir justificativa de projeto de alternativa efetivamente medida, corrigiram a descrição int32/int64 e incorporaram recortes literais de prompts e código bruto. O planejamento original da frente 6 foi recuperado, mas isso não preenche as omissões dos outros logs. Essa limitação é documental e não pode ser resolvida inventando uma conversa.

O fechamento também mostrou que preservar resultados não basta: é preciso identificar qual roteiro e versão os produziram. A matriz antiga de 1.680 seleções não deve ser sobrescrita pelo roteiro atual de 1.440. A reprodução agora usa pastas novas e registra o código executado. Os integrantes ainda devem conferir suas atribuições e conseguir explicar os casos de revisão; este texto não substitui essa participação.
