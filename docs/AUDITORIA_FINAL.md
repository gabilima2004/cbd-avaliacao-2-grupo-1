# Nota de versão

Este documento preserva a auditoria histórica. Para o fechamento após o merge, consulte a seção 8 do relatório técnico e `results/pos_merge_2026_12_01/`. Pendências antigas de geração de PDFs e slides foram superadas; os limites técnicos continuam identificados.

# Auditoria final · CBD · Grupo 1

Referência: [enunciado do professor](../Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf), oito páginas, relido do PDF original. As linhas abaixo incluem as exigências de implementação, de avaliação e de entrega. As escolhas sugeridas pelo enunciado aparecem como tais.

## Requisitos e evidências

| Seção e requisito | Status | Evidência | Pendência ou limite |
|---|---|---|---|
| §1 · Gerar dados, configurar operações e emitir resultados tabulares | Implementado | [Carregador e gerador](../bancada/phj.py), [bancada comum](../bancada/core.py), `test_bancada_phj.py` e `test_bancada_contract.py` | Seleção e junção têm entradas próprias. |
| §1 · Escolha explícita do caminho e catálogo sugerido | Parcialmente implementado | [Mapa de índices e caminhos](../selecoes/core.py), [configuração e fontes](../bancada/phj.py) e [adaptadores](../bancada/sources.py) | Esquema e índices são resolvidos pelos carregadores e mapas em memória. Um catálogo unificado é uma sugestão de arquitetura. |
| §§1, 2.1 e 7.1 · Transferências de páginas centralizadas | Implementado | [FileManager](../buffer_heap/files.py), [BufferPool](../buffer_heap/buffer.py), `test_buffer_heap.py`, `test_integracao_hash_buffer.py`, `test_partition_hash_join_validation.py` | Na inspeção dos módulos de produção, as chamadas a `read_block` e `write_block` estão no buffer. Consultas partem com buffer frio e contadores zerados. |
| §2.1 · Blocos, alocação, cabeçalhos e reaproveitamento | Implementado | [Heap](../buffer_heap/heap.py), [hash](../hash_externo/core.py), [B+ primária](../arvore_b/bplustree.py) e [B+ secundária](../indice_bmais/core.py). Testes de reabertura, exclusão, fusão, reutilização e overflow. | Blocos de 4 KiB, extensão contígua, listas livres onde aplicáveis. O hash reutiliza slots mantendo as cadeias. |
| §§2.1 e 6.1 · Leituras e gravações físicas por arquivo e globais | Implementado | [Contadores](../buffer_heap/files.py), [agregação](../buffer_heap/buffer.py) e `test_partition_hash_join_validation.py` | Leituras e gravações são agregadas também por tipo de arquivo. |
| §§2.1 e 6.1 · Separação sequencial/aleatório e seeks | Ausente | O [FileManager](../buffer_heap/files.py) registra o total de blocos transferidos. | O §2.1 pede a decisão de modelagem. O indicador de seeks do §6.1 é condicional. |
| §§2.2 e 6.2 · Política, capacidade e métricas do pool | Implementado | [BufferPool](../buffer_heap/buffer.py), `test_buffer_heap.py`, [bancada de seleções](../tests/bench_frente4.py) e [matriz de junções](../bancada/campaign.py) | Pool compartilhado de 32 páginas nas campanhas, LRU/FIFO, pin/unpin, flush e expulsão dirty. MRU/Clock, prefetch, prioridades e toss-immediate são alternativas de projeto. |
| §§3, 3.1 e 3.2 · Heap, formato de registro e blocagem | Implementado | [Heap](../buffer_heap/heap.py), [codec](../buffer_heap/registro.py), `test_buffer_heap.py` e inventário de ocupação | Três int64 em registros fixos de 128 B, até 31 por página, com marca de ocupação e espaço reutilizável. |
| §§3 e 3.4 · B+ primária UNIQUE e NOT UNIQUE | Implementado | [B+ primária](../arvore_b/bplustree.py), [testes SQLite e estruturais](../arvore_b/tests/test_bplustree.py) e CSV de seleções | NOT UNIQUE usa uma chave de desempate. Cobertura de bulk load, splits, fusões, redistribuição, encadeamento, persistência e ocupação mínima. |
| §§3 e 3.5 · Hash estático UNIQUE e NOT UNIQUE | Implementado | [Hash](../hash_externo/core.py), `test_hash.py`, `test_integracao_hash_buffer.py` e CSVs de seleção e ocupação | Buckets estáticos, módulo, cadeias de overflow, busca/remoção/reutilização, carga e ocupação registradas. Uma exploração mais ampla do número de buckets é possível. |
| §3 · API de arquivo recomendada | Parcialmente implementado | `scan_pages`, buscas, inserção, exclusão e reabertura nos três formatos. A [B+ primária](../arvore_b/bplustree.py) também oferece cursor e reorganização. | Os nomes e as operações de cursor variam por módulo. A interface uniforme é recomendada. |
| §4.2 · Heap por varredura, hash secundário UNIQUE e B+ secundária NOT UNIQUE | Implementado | [Seleções](../selecoes/core.py), [hash secundário](../hash_externo/core.py), [B+ secundária](../indice_bmais/core.py), `test_frente4.py` e `test_secondary_scenarios.py` | Uma entrada por chave nas folhas da B+ secundária, com listas de RIDs. |
| §4.2 · Acesso direto via hash e B+ primários nas duas variantes | Implementado | `test_integracao_hash_buffer.py`, [testes da B+](../arvore_b/tests/test_bplustree.py) e CSV de seleções | Faixas em hash recorrem à varredura, identificada no acesso efetivo. |
| §4.2 · B+ secundária clustering NOT UNIQUE sobre B+ e hash | Implementado | [Cópia agrupada e índice](../indice_bmais/clustered.py), `test_clustered_rows_are_physically_grouped_and_persist` e CSVs de seleção, junção e ocupação | Por geração, um arquivo de dados adicional é carregado fisicamente na ordem secundária. As folhas guardam uma entrada por chave e resolvem RIDs nessa cópia. A primária continua disponível. A manutenção da cópia usa reconstrução em lote. O enunciado não especifica se aceita uma cópia adicional. |
| §5.1 · Junção PK/FK com os três algoritmos | Implementado | [Nested-loop](../juncoes/nested_loop.py), [sort-merge](../juncoes/sort_merge.py), [partition hash](../partition_hash_join/core.py), `test_frente5_bancada.py` e `test_phj_primary_integration.py` | Os equijoins adicionais são opcionais. O sort-merge sinaliza quando um grupo repetido da esquerda excede a memória disponível, caso fora da carga mestre-detalhe validada. |
| §5.1 · Cinco configurações de disponibilidade de índice | Implementado | [20 arranjos de arquivos e índices](../bancada/campaign.py) e CSV de junções | Heap–heap sem índice, primário–sem índice, dois primários, primário–secundário e dois secundários. Os CSVs distinguem disponibilidade de uso efetivo. Nested-loop e PHJ varrem páginas. Sort-merge aproveita a ordem de folhas primárias ou a cópia agrupada. |
| §§5.1 e 6.2 · Menor–menor, menor–maior e maior–maior | Implementado | [Matriz](../bancada/campaign.py), CSV de junções e `test_nested_loop_externa_e_a_menor` | 248 e 3.968 registros. A tabela menor cabe no orçamento de dados da configuração-base. Índices e cópias têm ocupação própria. |
| §§5.2 e 6.2 · Igualdade UNIQUE, quatro desigualdades NOT UNIQUE, acessos e seletividade | Implementado | [Bancada de seleções](../tests/bench_frente4.py), `test_frente4.py`, `test_integracao_hash_buffer.py` e CSV de seleções | Varredura, primário e secundário onde disponíveis. As faixas visam cerca de 1% e 50%. Uma igualdade UNIQUE retorna no máximo uma linha, logo sua seletividade depende do tamanho da tabela. |
| §§5.2 e 6 · Comparação contra uma referência independente | Implementado | SQLite na [seleção](../tests/bench_frente4.py), na [junção](../bancada/auditoria_juncoes.py) e no [pós-manutenção](../bancada/ocupacao.py) | As campanhas confrontam cardinalidade e checksum de multiconjunto. Os testes de integração também confrontam tuplas completas. |
| §6 · Repetições, controle de fatores e variação | Parcialmente implementado | Três repetições, semente 42, pool 32, memória de trabalho 16 nas junções e CSVs brutos | A estabilidade abaixo de 5% é aferida pela E/S. A variação do relógio é registrada separadamente. |
| §6.1 · Ocupação das estruturas antes e depois de manutenção | Implementado | [Inventário](../bancada/ocupacao.py) e [CSV por arquivo](../results/auditoria_ocupacao.csv) | O CSV separa cabeçalho, dados, diretório, overflow, folhas, internos, buckets de índice, listas de RIDs e livres. Blocos de diretório são zero porque o endereço do bucket é calculado diretamente. |
| §6.1 · Indicadores de E/S e custo estimado × medido | Implementado | [Medição](../bancada/core.py), [seleção](../tests/bench_frente4.py), CSVs e testes de custo | Estimativas usam páginas previstas e identificam diferenças de cache, cabeçalho, temporários e merges parciais. |
| §7.1 · Limite de memória e limpeza de temporários nas junções | Implementado | [Nested-loop](../juncoes/nested_loop.py), [sort-merge](../juncoes/sort_merge.py), [PHJ](../partition_hash_join/core.py), `test_frente5.py`, `test_partition_hash_join_validation.py` e `test_bancada_contract.py` | Limite em páginas lógicas de registros. Objetos, referências e metadados do Python ocupam memória adicional. |
| §6.4 · Base documentável para a avaliação | Implementado | [Gerador mestre-detalhe](../bancada/phj.py) e [bancada experimental](BANCADA_EXPERIMENTAL.md) | O esquema universitário completo é sugerido. A carga usa Aluno e Inscrição. |
| §7.2.1 · Repositório, código, geradores, scripts e resultados | Parcialmente implementado | Código integrado na base `32046ef`, com revisão documental e resultados novos no diretório de trabalho. | Registrar e publicar esta revisão antes da postagem. Conferir a vinculação ao repositório da turma. |
| §§7.2.2 e 7.3 · Relatório técnico final, gráficos, justificativas e recomendações | Parcialmente implementado | [Relatório consolidado em Markdown](RELATORIO_TECNICO.md) e [figuras](figuras/). | Folhas de rosto preenchidas; PDFs atualizados em output/pdf. Os prompts incompletos são identificados no relatório de IA. |
| §§7.2.3 e 7.3 · Relatório de IA, análise crítica, testes, código bruto e prompts | Parcialmente implementado | [Relatório de IA](RELATORIO_IA.md), [histórico colaborativo](TRACK_IA.md), [POST_MORTEM](../POST_MORTEM.md), [evidências históricas](ia/) e [notas](ia/auditoria_notas.txt). | Folhas de rosto preenchidas; PDFs atualizados em output/pdf. Os prompts incompletos são identificados no relatório de IA. |
| §7.3 · Apresentação oral, slides e postagem no AVA | Arquivos preparados; postagem pendente | [Checklist de entrega](CHECKLIST_ENTREGA.md) e output/slides. | Slides e identificação disponíveis; combinar apresentação e postagem. O enunciado prevê um integrante enviando os produtos e os demais enviando a folha de rosto. |

## Ocupação após manutenção

Para cada organização, tamanho e política, a carga remove o primeiro quarto dos registros e acrescenta metade do volume inicial. São 128 linhas por arquivo e fase, reconciliadas com a soma das categorias e conferidas no SQLite. Primários são alterados em seus próprios arquivos. A cópia clustering e seu índice são reconstruídos a partir do primário depois do lote. O inventário contabiliza a geração ativa em cada fase. Durante a reconstrução, as duas gerações podem coexistir temporariamente.

| Arquivo ou estrutura, com 3.968 registros iniciais e LRU | Antes | Depois |
|---|---:|---:|
| Heap primário | 129 | 161 |
| Hash primário UNIQUE, total | 129 | 257 |
| Overflow do hash UNIQUE, incluído no total | 0 | 128 |
| Hash primário NOT UNIQUE, total | 222 | 231 |
| Overflow do hash NOT UNIQUE, incluído no total | 93 | 102 |
| B+ primária UNIQUE, dados e índice | 130 | 222 |
| B+ primária NOT UNIQUE, dados e índice | 130 | 245 |
| Cópia clustering de dados | 129 | 161 |
| B+ secundária clustering | 104 | 104 |

Ao final, há 4.960 registros nessa carga. Buckets fixos e inserções em valores crescentes podem criar overflow mesmo quando há vagas em outros buckets. A B+ primária começa com carga em massa e cresce por inserções individuais, que podem dividir folhas.

## E/S e orçamento da junção

- **Nested-loop em blocos.** A menor relação por páginas é a externa. A estimativa é `Bext + ceil(Bext/(M-2)) × Bint`. O lote usa até `M-2` páginas e o operador progride página a página pela relação interna. O buffer pode reaproveitar páginas entre varreduras.
- **Sort-merge.** A formação de corridas agora usa até `M-1` páginas de registros com uma página reservada à escrita. O merge contabiliza entradas e espaço para o grupo repetido. O custo por lado ordenado é uma varredura. O custo-base dos demais lados depende do número de corridas e dos passos de merge. No caso heap–heap 3.968 × 3.968 com LRU, a base é 768 transferências e o total medido é 874, com um merge parcial de 53 páginas que acrescenta 106 transferências.
- **Partition hash.** A referência é `3 × (Br + Bs)` para particionamento e leitura. O build usa até `M-2` páginas. Reparticionamento, lotes sob skew e cabeçalhos de partição podem elevar as transferências. A auditoria testa o máximo de registros do build, soma de acertos/faltas, transferências, pins e limpeza.
- **Clustering.** O grupo persistido ocupa páginas próximas no arquivo de dados adicional. Em uma faixa com 29 respostas, a seleção clustering fez 3 leituras físicas, incluindo 1 página de dados. O teste de persistência exercita um grupo de 50 registros que atravessa 3 páginas reais, nos dois tipos de primário e nas duas políticas.

## Verificação histórica anterior ao merge

| Bateria final | Resultado | Evidência |
|---|---|---|
| Suíte completa | 155 testes passaram | [Saída da suíte](ia/auditoria_testes.txt) |
| Seleções | 1.680 execuções em 560 cenários. SQLite, limites de custo, zero pins pendentes e zero gravações verificados. | [CSV](../results/auditoria_selecoes_completa.csv) · [saída](../results/auditoria_selecoes_completa.txt) |
| Junções | 1.080 execuções em 360 configurações, com os três algoritmos. SQLite, contadores e limpeza verificados. | [CSV](../results/auditoria_juncoes.csv) · [saída](ia/auditoria_juncoes.txt) |
| Reexecução dos cenários clustering | 324 execuções. Todos os campos coincidiram com a matriz completa, exceto o tempo de relógio. | [CSV](ia/auditoria_juncoes_clustering.csv) · [comparação](ia/auditoria_juncoes_comparacao.txt) |
| Ocupação | 128 linhas por arquivo e fase, com validação no SQLite. | [CSV](../results/auditoria_ocupacao.csv) · [saída](ia/auditoria_ocupacao.txt) |

A variação de E/S ficou abaixo de 5% nas 360 configurações de junção e nas 560 de seleção. Na matriz de junções, o relógio variou 5% ou mais em 324 configurações. Houve execuções concorrentes da suíte e das campanhas, de modo que esta auditoria usa tempo apenas como observação. O critério de variação foi a amplitude dividida pela média, com valor zero quando a média é zero.

## Reprodução sem substituir as evidências

Para a versão integrada, execute `python tests/revalidar_pos_merge.py --saida results/nova_revalidacao`, com um destino ainda inexistente. Os resultados desta revisão estão em `results/pos_merge_2026_12_01/`. A suíte, as seleções, as junções e a manutenção têm saídas próprias e um manifesto do código executado.

A matriz histórica de 1.680 seleções pertence à linha consolidada em `5ee38a5`; o roteiro atual produz 1.440 medições em outro conjunto de cenários. Para repetir a antiga, crie um checkout separado com `git worktree add --detach ../cbd-historico-5ee38a5 5ee38a5` e execute ali `python tests/bench_frente4.py --saida results/reexecucao_selecoes_5ee38a5.csv`.

O relatório técnico atualizado apresenta os resultados novos, a cobertura e as limitações. As tabelas e saídas históricas acima foram preservadas como evidência de sua etapa, sem mudar 155 para 168 retroativamente.
