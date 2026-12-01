# Avaliação 2 · Indexação e processamento de consultas

**Universidade Federal do Rio de Janeiro · Construção de Banco de Dados · Grupo 1**

**Professor** Milton R. Ramirez

**Integrantes e DREs** Pedro Araújo Lima - DRE 123492138 · Dimitri Ramos Vidigal - DRE 122138668 · Cecilia Nogueira Rosa - DRE 123128323 · Nicollas Viellas Lee - DRE 123704789 · Gabriella Lima - DRE 123257839 · Giulia Cadorin - DRE 122105940

## 1. Objetivo

A bancada compara o custo em transferências de blocos de seleções e da junção mestre–detalhe sob diferentes organizações, índices e políticas de substituição. A pergunta é qual configuração reduz E/S para cada carga, considerando o espaço extra e o custo de manutenção. O [enunciado](../Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf) estabelece os cenários. O [plano do grupo](../Plano_de_trabalho_CBD.docx) define a carga-base e os contratos.

## 2. Arquitetura e decisões

1. **Bancada.** Gera os dados, instancia as configurações, carrega os arquivos, seleciona o operador e exporta CSVs. O controle mede a execução completa, incluindo o consumo do iterador, cleanup e flush aplicável. [Bancada](../bancada/phj.py) · [Medidor](../bancada/core.py)
2. **Execução.** A seleção recebe explicitamente o caminho de acesso. As junções recebem fontes reescaneáveis que entregam uma página de registros por vez. A bancada registra a diferença entre acesso disponível e efetivo. [Seleções](../selecoes/core.py) · [Adaptadores](../bancada/sources.py)
3. **Armazenamento.** As organizações e os índices mantêm seus descritores, e o carregador associa esquema, chaves e caminhos. [Configuração](../bancada/phj.py)
4. **Arquivos e buffer.** Arquivos do SO simulam disco de blocos de 4 KiB, com alocação ao fim. O pool compartilhado tem 32 páginas, uma por bloco. Operadores de junção usam até 16 páginas lógicas. LRU é a base e FIFO a comparação. Pin protege a página durante o acesso. Os blocos dirty são gravados em expulsão ou flush. [Arquivos](../buffer_heap/files.py) · [Buffer](../buffer_heap/buffer.py)

Blocos de 4 KiB e registros fixos de 128 B padronizam o custo entre estruturas. No heap e no hash, 128 B de cabeçalho e 31 slots completam o bloco. Os registros contêm três int64 com preenchimento e ficam inteiros em uma página. Marcas de ocupação permitem excluir e reutilizar slots. Prefetch, toss-immediate e prioridade de índice ficam desativados para manter o experimento simples e a política comparável. [Codec](../buffer_heap/registro.py) · [Plano](../Plano_de_trabalho_CBD.docx)

## 3. Organizações primárias e índices

| Estrutura | Decisão física e efeito esperado |
|---|---|
| Heap | Inserção procura vaga pela lista de páginas, cuja cabeça persiste no cabeçalho. A varredura dá uma base sequencial com pouco overhead estrutural. |
| B+ UNIQUE e NOT UNIQUE | As folhas contêm os dados em ordem e estão encadeadas. A variante NOT UNIQUE ordena também pela chave de desempate. Folhas têm 31 registros e nós internos comportam fan-out 510 no formato das chaves UNIQUE e 340 no NOT UNIQUE. Splits, redistribuição e fusão mantêm as ocupações mínimas. A carga em massa compacta as folhas iniciais. |
| Hash UNIQUE e NOT UNIQUE | Hash estático com módulo e endereço direto do bucket. Na bancada, os buckets são dimensionados pela capacidade de 31 registros. O encadeamento acomoda colisões e skew. Igualdade visita a cadeia e faixa varre o arquivo. |
| Hash secundário UNIQUE | Um arquivo separado guarda chave e RID para localizar dados no heap. Uma busca pontual paga o acesso ao índice e à página de dados correspondente. |
| B+ secundária NOT UNIQUE | Uma entrada por valor distinto, com RID inline e listas de RIDs. A ordenação permite intervalos. Releituras de páginas de dados dispersas podem dominar em intervalos amplos. |
| B+ secundária clustering | Um arquivo adicional guarda os registros ordenados fisicamente pelo campo secundário. O índice resolve RIDs nessa cópia sobre organizações primárias B+ ou hash. A ordem secundária fica disponível sem trocar a organização do primário, ao custo de espaço e reconstrução em lote. |

Implementações: [heap](../buffer_heap/heap.py), [B+ primária](../arvore_b/bplustree.py), [hash](../hash_externo/core.py), [B+ secundária](../indice_bmais/core.py), [clustering](../indice_bmais/clustered.py).

## 4. Algoritmos e referências de custo

| Operação | Caminho e custo-base em blocos |
|---|---|
| Seleção | Scan percorre páginas de dados e metadados aplicáveis. Igualdade na B+ UNIQUE cruza a altura da árvore. Igualdade no hash percorre a cadeia do bucket. Faixa B+ considera internos da descida, folhas, listas de RIDs e páginas de dados distintas ou revisitadas. |
| Nested-loop em blocos | Externa menor, até \(M-2\) páginas por lote, uma página de entrada interna e uma de saída. Referência: `Bext + ceil(Bext/(M−2)) × Bint`. |
| Sort-merge | Reutiliza a ordem física quando compatível. Ordena os demais lados em corridas de até \(M-1\) páginas mais uma de escrita. A estimativa por lado é uma varredura se ordenado. Para \(b\) páginas desordenadas, a referência é `b × (2 × ceil(log_(M−1)(ceil(b/(M−1)))) + 1)`, com custo zero quando o lado é vazio. |
| Partition hash | Particiona ambos os lados em arquivos temporários e escolhe o menor para build, até \(M-2\) páginas. Reparticiona ou usa lotes de fallback para skew. A referência de um particionamento é `3 × (Br + Bs)`. |

Os custos de junção somam leituras e gravações, com saída em fluxo, e usam o número de páginas de dados da configuração. O custo da seleção é expresso em leituras. Retenção em cache, cabeçalhos, reparticionamentos e merges parciais explicam desvios de custos-base. [Fórmulas no código](../bancada/core.py) · [Análise detalhada](AUDITORIA_FINAL.md#es-e-orçamento-da-junção)

## 5. Metodologia e indicadores

- **Base.** Aluno contém id, DRE único e uma faixa de CR de 0 a 99. Inscrição contém id, FK do aluno e turma. As relações de 248 e 3.968 registros usam semente 42. O heap tem respectivamente 8 e 128 páginas de dados.
- **Seleções.** Igualdade pontual em DRE e quatro desigualdades de CR, com faixas próximas de 1% e 50%. As 560 configurações produzem 1.680 medições.
- **Junção.** Aluno.id = Inscrição.aluno_id nos três pares de tamanho e com cinco categorias de disponibilidade de índices. São 20 arranjos físicos, três algoritmos, duas políticas, três pares de tamanho e três repetições, totalizando 1.080 medições.
- **Controles.** Carga fora da medição, buffer frio, contadores zerados e SQLite como referência independente. A bancada compara cardinalidade e checksum do multiconjunto. Testes específicos comparam tuplas completas. O CSV traz E/S física, requisições, acertos, faltas, taxa de acerto e estimativas. Os testes exercitam dirty, pins e temporários.
- **Estabilidade.** Amplitude dividida pela média ficou abaixo de 5% em E/S para todas as configurações de seleção e junção. O relógio variou 5% ou mais em 324 das 360 configurações de junção. É uma observação, pois as campanhas dividiram a máquina com outras verificações.

[CSV de seleção](../results/auditoria_selecoes_completa.csv) · [CSV de junção](../results/auditoria_juncoes.csv) · [Inventário](../results/auditoria_ocupacao.csv) · [Suíte](ia/validacao_entrega.txt)

## 6. Resultados e interpretação

### Seleções em 3.968 registros, LRU

| Caminho | DRE pontual | CR < 1, 29 linhas | CR < 50, 1.926 linhas |
|---|---:|---:|---:|
| Heap por varredura | 128 | 128 | 128 |
| Heap via índice secundário do campo | 2 | 29 | 1.606 |
| Hash primário UNIQUE | 1 | 129 | 129 |
| B+ primária pelo campo consultado | 2 | 1 | 63 |
| Hash ou B+ com índice clustering no CR | — | 3 | 115 |

Valores em leituras físicas. Na linha B+ primária, DRE usa a variante UNIQUE e CR a NOT UNIQUE. No hash primário, ambas as faixas usam scan, com 128 buckets e o cabeçalho. No heap, a faixa ampla revisita páginas de dados e expulsa páginas úteis. A B+ clustering reduz essas revisitas porque os RIDs resolvem registros fisicamente próximos. [CSV](../results/auditoria_selecoes_completa.csv)

![Leituras físicas em seleções por faixa](figuras/selecoes_faixa.png)

### Junção, LRU e 16 páginas de trabalho

| Organização e tamanho | Algoritmo | Estimativa | Lidas | Gravadas | Total |
|---|---|---:|---:|---:|---:|
| Heap × heap, 248 × 248 | Nested-loop | 16 | 16 | 0 | 16 |
| Heap × heap, 248 × 3.968 | Sort-merge | 392 | 269 | 136 | 405 |
| Heap × heap, 3.968 × 3.968 | Nested-loop | 1.408 | 1.408 | 0 | 1.408 |
| Heap × heap, 3.968 × 3.968 | Sort-merge | 768 | 565 | 309 | 874 |
| Heap × heap, 3.968 × 3.968 | Partition hash | 768 | 748 | 516 | 1.264 |
| B+ × B+, 3.968 × 3.968 | Sort-merge | 256 | 256 | 0 | 256 |
| Hash × hash, 3.968 × 3.968 | Nested-loop | 1.988 | 1.999 | 0 | 1.999 |

Com heap grande nos dois lados, o sort-merge formou nove corridas por lado. Um merge parcial de 53 páginas acrescentou 106 transferências ao custo-base. Com ambas as B+ organizadas pelo campo da junção, o sort-merge lê as folhas em ordem e evita as corridas. O PHJ grande paga temporários, metadados e o tratamento de partições que ultrapassam o build. No hash, as varreduras também leem o cabeçalho, ausente da fórmula básica do nested-loop. [CSV](../results/auditoria_juncoes.csv) · [Verificação dos custos](AUDITORIA_FINAL.md)

![Transferências previstas e medidas na junção](figuras/juncoes_custo.png)

### Espaço e manutenção

A carga removeu o primeiro quarto e inseriu metade do volume inicial. Com 3.968 registros iniciais, os 4.960 registros finais ocuparam 161 blocos no heap primário. O hash UNIQUE passou de 129 a 257 blocos, incluindo 128 de overflow ao final. O número de buckets permaneceu fixo. A B+ UNIQUE passou de 130 a 222 blocos, somando dados e índice. Adicionar a cópia agrupada nesse cenário reuniu 161 blocos de dados e 104 de índice secundário ao final. O inventário identifica os buckets, as páginas livres e as listas de RIDs. O diretório do hash é implícito no cálculo do bucket e ocupa zero páginas separadas. [Inventário](../results/auditoria_ocupacao.csv)

![Ocupação antes e depois da manutenção](figuras/ocupacao_manutencao.png)

## 7. Recomendações e conclusão

- **Igualdade dominante.** Adotar hash primário para igualdade em sua chave ou heap com hash secundário para igualdade em outro campo único. Dimensionar buckets para o volume após manutenção e verificar skew.
- **Faixas recorrentes.** Usar B+ primária quando a ordem é compatível com o campo. Para outro campo, testar B+ secundária em faixas pequenas e varredura em faixas grandes. A cópia agrupada é uma alternativa quando a redução de E/S compensa armazenar e reconstruir os dados adicionais.
- **Junções.** Usar nested-loop em blocos quando a relação externa pequena cabe em um lote. Com dados já ordenados pela chave, preferir sort-merge. Em dados grandes e desordenados, comparar sort-merge e PHJ com os tamanhos, a memória e o skew reais.
- **Buffer.** LRU é uma base razoável para cargas com reuso. No microexperimento da frente 1, a varredura com páginas quentes e pool de 32 fez 128 leituras com LRU e 160 com FIFO, enquanto a varredura cíclica ampla empatou. A vantagem depende da localidade da carga. [Experimento de políticas](ia/frente1/lru_vs_fifo.md)

O projeto mede páginas lógicas transferidas entre o gerenciador de arquivos e o pool. O cache do SO, seeks e a memória total do interpretador ficam fora desse modelo. Os índices demandam manutenção explícita. O clustering usa uma segunda cópia de dados, interpretação do §4.2 a confirmar com o professor. Os resultados sustentam decisões para as cargas medidas, com extrapolação condicionada à seletividade, à ocupação e à localidade.

## Referências do trabalho

- [Enunciado da Avaliação 2](../Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf)
- [Plano de trabalho do Grupo 1](../Plano_de_trabalho_CBD.docx)
- [Derivação das referências de custo na Frente 5](ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md)
- [Metodologia e referências de custo da Frente 6](ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md)
