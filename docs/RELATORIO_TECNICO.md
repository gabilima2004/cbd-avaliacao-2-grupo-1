# Avaliação 2 · Indexação e processamento de consultas

**Universidade Federal do Rio de Janeiro · Construção de Banco de Dados · Grupo 1**

**Professor** Milton R. Ramirez

**Integrantes e DREs** Pedro Araújo Lima - DRE 123492138 · Dimitri Ramos Vidigal - DRE 122138668 · Cecilia Nogueira Rosa - DRE 123128323 · Nicollas Viellas Lee - DRE 123704789 · Gabriella Lima - DRE 123257839 · Giulia Cadorin - DRE 122105940

## 1. Objetivo e versão analisada

O relatório distingue a validação histórica de 155 testes, a revalidação da integração de 168 testes e o fechamento local de 171 testes. A revalidação após a integração em `32046ef` está registrada em `results/pos_merge_2026_12_01/`. A base publicada era `193d832`, e as correções técnicas do fechamento continuavam na árvore local, sem commit.

Os links deste PDF apontam para a pasta `fontes` do pacote. Extraia o pacote completo antes de abri-los. Os mesmos documentos e resultados também estão disponíveis no repositório.

A bancada compara o custo em transferências de blocos de seleções e da junção mestre–detalhe sob diferentes organizações, índices e políticas de substituição. A pergunta é qual configuração reduz E/S para cada carga, considerando o espaço extra e o custo de manutenção. O [enunciado](../Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas.pdf) estabelece os cenários. O [plano do grupo](../Plano_de_trabalho_CBD.docx) define a carga-base e os contratos.

## 2. Arquitetura e decisões

1. **Bancada.** Gera os dados, instancia as configurações, carrega os arquivos, seleciona o operador e exporta CSVs. O controle mede a execução completa, incluindo o consumo do iterador, cleanup e flush aplicável. [Bancada](../bancada/phj.py) · [Medidor](../bancada/core.py)
2. **Execução.** A seleção recebe explicitamente o caminho de acesso. As junções recebem fontes reescaneáveis que entregam uma página de registros por vez. A bancada registra a diferença entre acesso disponível e efetivo. [Seleções](../selecoes/core.py) · [Adaptadores](../bancada/sources.py)
3. **Armazenamento.** As organizações e os índices mantêm seus descritores, e o carregador associa esquema, chaves e caminhos. [Configuração](../bancada/phj.py)
4. **Arquivos e buffer.** Arquivos do SO simulam disco de blocos de 4 KiB, com alocação ao fim. O pool compartilhado tem 32 páginas, uma por bloco. Operadores de junção usam até 16 páginas lógicas. LRU é a base e FIFO a comparação. Pin protege a página durante o acesso. Os blocos dirty são gravados em expulsão ou flush. [Arquivos](../buffer_heap/files.py) · [Buffer](../buffer_heap/buffer.py)

Blocos de 4 KiB e registros fixos de 128 B padronizam o custo entre estruturas. No heap e no hash, 128 B de cabeçalho e 31 slots completam o bloco. No heap e no hash, os três campos são int64. A B+ primária usa três int32 e preenchimento até os mesmos 128 B; seu adaptador converte as tuplas para o formato de intercâmbio int64. Os dados da bancada cabem nos dois domínios. Registros ficam inteiros em uma página. Essa diferença de codec precisa ser respeitada: interpretar diretamente os bytes de um formato como se fossem do outro produz valores incorretos. Marcas de ocupação permitem excluir e reutilizar slots. Prefetch, toss-immediate e prioridade de índice ficam desativados para manter o experimento simples e a política comparável. [Codec](../buffer_heap/registro.py) · [Plano](../Plano_de_trabalho_CBD.docx)

### Por que essas escolhas foram mantidas

As justificativas abaixo explicam o desenho implementado e seus limites. Não representam uma medição de alternativas que o grupo não executou. Os parâmetros comuns vieram do plano; a revisão explicita o efeito técnico de cada um.

| Escolha | Justificativa e alternativa considerada |
|---|---|
| Bloco de 4 KiB | Mantém uma unidade de transferência comum às seis frentes. Blocos de 2 ou 8 KiB mudariam blocagem, altura das árvores e pressão no buffer; não houve campanha para determinar um tamanho ótimo. |
| Registro fixo de 128 B, sem atravessar páginas | Permite localizar um slot por deslocamento e comparar estruturas com a mesma capacidade de 31 registros. Há desperdício de preenchimento, aceito para isolar o efeito das organizações. Registros variáveis exigiriam diretório de offsets, compactação e testes próprios. |
| Três campos inteiros | Aluno usa id, DRE único e CR em uma escala sintética de 0 a 99. Inscrição usa id, referência ao aluno e turma. Os dados são artificiais; DRE e CR da bancada não representam pessoas reais. As chaves cobrem igualdade única, repetição e junção mestre-detalhe. |
| 248 e 3.968 registros, semente 42 | Correspondem a 8 e 128 páginas de dados no heap: um conjunto cabe no pool e outro o ultrapassa. A semente facilita a reprodução; não demonstra robustez para toda distribuição possível. Skew e manutenção têm testes separados. |
| Pool de 32 páginas e trabalho de 16 | O primeiro limita páginas residentes no gerenciador; o segundo limita os registros mantidos pelos operadores. São orçamentos diferentes. A reserva deixa espaço para entradas, escrita e temporários; não mede o consumo total de memória do Python. |
| LRU e FIFO | LRU explora reuso recente; FIFO fornece uma comparação simples sem atualizar a ordem em cada acesso. MRU e Clock não foram implementadas nem medidas. Portanto, as recomendações comparam apenas as políticas disponíveis. |
| Sem prefetch ou prioridade por tipo | Evita introduzir diferenças de antecipação e retenção na comparação principal. Não implica que essas técnicas seriam piores; sua avaliação exigiria outra campanha. |
| Saída das junções em fluxo | A bancada consome todos os pares e calcula cardinalidade e checksum sem persistir uma tabela de saída. Materializar o resultado acrescentaria escritas proporcionais ao seu tamanho. A comparação usa a mesma regra nos três algoritmos. |

O esquema físico fixo não representa campos variáveis ou multivalorados nem armazena NULL. O PHJ aceita uma função de chave que devolva `None` e ignora esses registros, conforme a semântica de equijunção adotada; isso é testado à parte e não equivale a implementar NULL no formato de armazenamento.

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

### Layouts, ordenação e integridade

| Arquivo ou página | Layout implementado e motivo |
|---|---|
| Heap | Bloco 0 guarda assinatura, versão, tamanho de registro, slots e cabeça da lista de páginas com vaga. Cada página de dados reserva 128 B; o próximo livre ocupa 8 B e as 31 marcas indicam slots usados. A lista evita procurar vaga percorrendo todo o arquivo. |
| Hash primário | Bloco 0 registra assinatura, buckets, campo, unicidade e total de blocos. Páginas reservam 128 B para ligação de overflow e marcas. O bucket é calculado diretamente por módulo; não há arquivo de diretório. Hash estático simplifica persistência, mas crescimento e skew aumentam as cadeias. Hash extensível ou linear não foi avaliado. |
| B+ primária | `.dat` guarda metadados e folhas; `.idx` guarda internos, permitindo separar E/S de dados e índice. Folhas reservam 32 B e internos 16 B. Chaves UNIQUE usam 4 B; NOT UNIQUE usa o par de 8 B (chave, desempate), que preserva ordem determinística para repetidos. |
| Capacidades da B+ primária | `(4096-32)//128 = 31` registros por folha. Ponteiros de 4 B e chaves de 4/8 B permitem fan-out 510/340. A ocupação mínima não raiz é 16 registros por folha e 255/170 filhos por interno. Capacidades menores aparecem em testes para provocar splits e fusões com poucos registros; não são a configuração principal. |
| B+ secundária | Cabeçalho reservado de 128 B; entradas de folha de 48 B permitem 82 chaves distintas, pares separador/filho de 16 B permitem 247 chaves internas e 248 filhos. Listas guardam 248 RIDs de 16 B por página. Um RID fica inline por chave; repetições seguem em listas, evitando repetir a chave inteira. |
| Validade dos RIDs | A integração registra geração persistente da B+ primária e identificação do arquivo base no índice secundário. Um índice que aponta para posições reorganizadas ou para outra tabela é rejeitado e precisa ser reconstruído. Isso evita devolver um registro diferente sem sinalizar erro. |

A ordem física é uma decisão por carga: a B+ UNIQUE ordena pelo campo único selecionado; a NOT UNIQUE ordena por CR e desempate nas seleções. Nas junções, a ordem só é aproveitada quando coincide com a chave de junção. Um índice existente em outro campo não torna a entrada automaticamente ordenada para o sort-merge.

O hash de armazenamento usa módulo porque suas chaves são inteiras e os buckets têm endereço direto. O PHJ usa BLAKE2b determinístico com variação por profundidade para repartir chaves e tentar novas divisões sob skew. São funções com papéis diferentes: endereçar uma organização persistente e distribuir partições temporárias. A segunda não elimina colisões nem garante partições uniformes; por isso há limite de profundidade e fallback em lotes.

Fontes: [layout do heap](../buffer_heap/heap.py), [hash externo](../hash_externo/core.py), [layout da B+ primária](../arvore_b/bplustree.py), [B+ secundária](../indice_bmais/core.py), [adaptadores](../selecoes/adaptadores.py) e [PHJ](../partition_hash_join/core.py).

## 4. Algoritmos e referências de custo

| Operação | Caminho e custo-base em blocos |
|---|---|
| Seleção | Scan percorre páginas de dados e metadados aplicáveis. Igualdade na B+ UNIQUE cruza a altura da árvore. Igualdade no hash percorre a cadeia do bucket. Faixa B+ considera internos da descida, folhas, listas de RIDs e páginas de dados distintas ou revisitadas. |
| Nested-loop em blocos | Externa menor, até `M-2` páginas por lote, uma página de entrada interna e uma de saída. Referência: `Bext + ceil(Bext/(M−2)) × Bint`. |
| Sort-merge | Reutiliza a ordem física quando compatível. Ordena os demais lados em corridas de até `M-1` páginas mais uma de escrita. A estimativa por lado é uma varredura se ordenado. Para `b` páginas desordenadas, a referência é `b × (2 × ceil(log_(M−1)(ceil(b/(M−1)))) + 1)`, com custo zero quando o lado é vazio. |
| Partition hash | Particiona ambos os lados em arquivos temporários e escolhe o menor para build, até `M-2` páginas. Reparticiona ou usa lotes de fallback para skew. A referência de um particionamento é `3 × (Br + Bs)`. |

Os custos de junção somam leituras e gravações, com saída em fluxo, e usam o número de páginas de dados da configuração. O custo da seleção é expresso em leituras. Retenção em cache, cabeçalhos, reparticionamentos e merges parciais explicam desvios de custos-base. [Fórmulas no código](../bancada/core.py)

## 5. Metodologia e indicadores

Os totais de 1.680 seleções e 1.080 junções abaixo descrevem a campanha histórica consolidada em `5ee38a5`. A revalidação de `32046ef` está na seção 8. As matrizes de seleção têm escopos diferentes e não devem ser somadas como se fossem uma única campanha.

- **Base.** Aluno contém id, DRE único e uma faixa de CR de 0 a 99. Inscrição contém id, FK do aluno e turma. As relações de 248 e 3.968 registros usam semente 42. O heap tem respectivamente 8 e 128 páginas de dados.
- **Seleções.** Igualdade pontual em DRE e quatro desigualdades de CR, com faixas próximas de 1% e 50%. As 560 configurações produzem 1.680 medições.
- **Junção.** Aluno.id = Inscrição.aluno_id nos três pares de tamanho e com cinco categorias de disponibilidade de índices. São 20 arranjos físicos, três algoritmos, duas políticas, três pares de tamanho e três repetições, totalizando 1.080 medições.
- **Controles.** Carga fora da medição, buffer frio, contadores zerados e SQLite como referência independente. A bancada compara cardinalidade e checksum do multiconjunto. Testes específicos comparam tuplas completas. O CSV traz E/S física, requisições, acertos, faltas, taxa de acerto e estimativas. Os testes exercitam dirty, pins e temporários.
- **Estabilidade.** Amplitude dividida pela média ficou abaixo de 5% em E/S para todas as configurações de seleção e junção. O relógio variou 5% ou mais em 324 das 360 configurações de junção. É uma observação, pois as campanhas dividiram a máquina com outras verificações.

[CSV de seleção](../results/auditoria_selecoes_completa.csv) · [CSV de junção](../results/auditoria_juncoes.csv) · [Inventário](../results/auditoria_ocupacao.csv) · [Suíte](ia/validacao_entrega.txt)

## 6. Resultados históricos e interpretação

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

Com heap grande nos dois lados, o sort-merge formou nove corridas por lado. Um merge parcial de 53 páginas acrescentou 106 transferências ao custo-base. Com ambas as B+ organizadas pelo campo da junção, o sort-merge lê as folhas em ordem e evita as corridas. O PHJ grande paga temporários, metadados e o tratamento de partições que ultrapassam o build. No hash, as varreduras também leem o cabeçalho, ausente da fórmula básica do nested-loop. [CSV](../results/auditoria_juncoes.csv)

![Transferências previstas e medidas na junção](figuras/juncoes_custo.png)

### Espaço e manutenção

A carga removeu o primeiro quarto e inseriu metade do volume inicial. Com 3.968 registros iniciais, os 4.960 registros finais ocuparam 161 blocos no heap primário. O hash UNIQUE passou de 129 a 257 blocos, incluindo 128 de overflow ao final. O número de buckets permaneceu fixo. A B+ UNIQUE passou de 130 a 222 blocos, somando dados e índice. Adicionar a cópia agrupada nesse cenário reuniu 161 blocos de dados e 104 de índice secundário ao final. O inventário identifica os buckets, as páginas livres e as listas de RIDs. O diretório do hash é implícito no cálculo do bucket e ocupa zero páginas separadas. [Inventário](../results/auditoria_ocupacao.csv)

![Ocupação antes e depois da manutenção](figuras/ocupacao_manutencao.png)

## 7. Recomendações e conclusão

- **Igualdade dominante.** Adotar hash primário para igualdade em sua chave ou heap com hash secundário para igualdade em outro campo único. Dimensionar buckets para o volume após manutenção e verificar skew.
- **Faixas recorrentes.** Usar B+ primária quando a ordem é compatível com o campo. Para outro campo, testar B+ secundária em faixas pequenas e varredura em faixas grandes. A cópia agrupada é uma alternativa quando a redução de E/S compensa armazenar e reconstruir os dados adicionais.
- **Junções.** Usar nested-loop em blocos quando a relação externa pequena cabe em um lote. Com dados já ordenados pela chave, preferir sort-merge. Em dados grandes e desordenados, comparar sort-merge e PHJ com os tamanhos, a memória e o skew reais.
- **Buffer.** LRU é uma base razoável para cargas com reuso. No microexperimento da frente 1, a varredura com páginas quentes e pool de 32 fez 128 leituras com LRU e 160 com FIFO, enquanto a varredura cíclica ampla empatou. A vantagem depende da localidade da carga. [Experimento de políticas](ia/frente1/lru_vs_fifo.md)

O projeto mede páginas lógicas transferidas entre o gerenciador de arquivos e o pool. A implementação de fechamento também separa leituras e gravações sequenciais e aleatórias, por arquivo e no total. Um acesso é sequencial quando segue imediatamente o bloco anterior do mesmo arquivo na ordem global de E/S. O primeiro acesso, mudanças de arquivo e saltos entram como aleatórios. Acertos de buffer não contam. As séries publicadas de seleção e junção antecedem essa separação. O cache do SO, seeks do dispositivo e a memória total do interpretador ficam fora desse modelo. Os índices demandam manutenção explícita. O clustering usa uma segunda cópia de dados, interpretação do §4.2 a confirmar com o professor. Os resultados sustentam decisões para as cargas medidas, com extrapolação condicionada à seletividade, à ocupação e à localidade.

## 8. Revalidação e comparação de toda a matriz

<!-- RESULTADOS_ATUAIS -->
### Cobertura e validação da versão integrada

A revalidação anterior da integração aprovou 168 testes e concluiu as cinco etapas com código de saída zero. Nessa execução, as 1.440 seleções abrangeram 480 cenários e as 1.080 junções abrangeram 360 configurações, com três repetições e buffer frio. A ocupação produziu 128 linhas por arquivo e fase. A manutenção verificou 20 casos em 60 estados, com SQLite e zero pins pendentes. O fechamento local aprovou 171 testes com `python -m unittest discover`. Os totais das campanhas completas permanecem associados à revalidação de 168 testes.

[Seleções](../results/pos_merge_2026_12_01/selecoes.csv), [junções](../results/pos_merge_2026_12_01/juncoes.csv), [ocupação](../results/pos_merge_2026_12_01/ocupacao.csv), [manutenção](../results/pos_merge_2026_12_01/manutencao.csv) e [manifesto](../results/pos_merge_2026_12_01/manifesto.json).

A matriz atual de seleções inclui igualdade e as quatro desigualdades em duas faixas de seletividade, sobre cinco organizações. A matriz histórica de 1.680 inclui também duas configurações com cópia agrupada, mas usa outro conjunto de consultas. A diferença de totais não representa perda de 240 testes nem uma comparação direta de cobertura.

| Registros | Política | Cenários | Leituras: min a max | Requisições: min a max | Acertos: min a max |
| --- | --- | --- | --- | --- | --- |
| 248 | LRU | 120 | 1 a 52 | 1 a 288 | 0 a 240 |
| 248 | FIFO | 120 | 1 a 62 | 1 a 288 | 0 a 231 |
| 3968 | LRU | 120 | 1 a 1753 | 1 a 4138 | 0 a 3986 |
| 3968 | FIFO | 120 | 1 a 1730 | 1 a 4138 | 0 a 3982 |

Os intervalos cobrem todos os cenários de cada linha; seus extremos podem vir de consultas diferentes. Todas as seleções ficaram dentro dos limites estimados, com zero gravações. Requisições = acertos + faltas foi conferido linha a linha. Os CSVs preservam taxa de acerto, leituras de dados e índices, expulsão e flush, permitindo examinar cada configuração sem misturar os extremos.

### Custos previstos e medidos nas seleções

| Cenário: 3.968, LRU | Estimativa: leituras | Medido | Requisições | Acertos |
| --- | --- | --- | --- | --- |
| Heap scan, CR < 1 | 128 a 128 | 128 | 128 | 0 |
| Heap B+ sec., CR < 1 | 29 a 31 | 29 | 31 | 2 |
| Heap scan, CR < 50 | 128 a 128 | 128 | 128 | 0 |
| Heap B+ sec., CR < 50 | 180 a 1978 | 1606 | 1978 | 372 |
| B+ prim., CR < 50 | 63 a 63 | 63 | 63 | 0 |
| B+ sec. sobre B+, CR < 50 | 115 a 1978 | 115 | 1978 | 1863 |

A estimativa é um intervalo, não uma previsão pontual. Ele considera o percurso no índice e o acesso aos dados, desde o reaproveitamento de páginas até as revisitas. No heap, CR < 50 fez 1.606 leituras e 1.978 requisições: os 372 acertos não compensam a dispersão dos registros. Na B+ primária, a mesma faixa segue folhas contíguas e faz 63 leituras. Acrescentar um índice secundário sobre essa ordem pode ser redundante: o caminho secundário paga suas próprias páginas e fez 115 leituras.

![Seleções: intervalo estimado e leituras medidas, 3.968 registros e LRU](figuras/selecoes_estimativas_atual.png)

### Comparação de todos os predicados

| Consulta | Heap | Hash U | Hash NU | B+ U | B+ NU |
| --- | --- | --- | --- | --- | --- |
| DRE = | 2 (sec.) | 1 (prim.) | 222 (scan) | 2 (prim.) | 128 (scan) |
| lt_1 | 29 (sec.) | 29 (sec.) | 4 (sec.) | 29 (sec.) | 1 (prim.) |
| lt_50 | 128 (scan) | 129 (scan/prim.) | 148 (sec.) | 128 (scan/prim.) | 63 (prim.) |
| le_0 | 29 (sec.) | 29 (sec.) | 4 (sec.) | 29 (sec.) | 1 (prim.) |
| le_49 | 128 (scan) | 129 (scan/prim.) | 148 (sec.) | 128 (scan/prim.) | 63 (prim.) |
| gt_98 | 36 (sec.) | 39 (sec.) | 6 (sec.) | 36 (sec.) | 3 (prim.) |
| gt_49 | 128 (scan) | 129 (scan/prim.) | 151 (sec.) | 128 (scan/prim.) | 67 (prim.) |
| ge_99 | 36 (sec.) | 39 (sec.) | 6 (sec.) | 36 (sec.) | 3 (prim.) |
| ge_50 | 128 (scan) | 129 (scan/prim.) | 151 (sec.) | 128 (scan/prim.) | 67 (prim.) |

Cada célula mostra a menor leitura medida entre os caminhos disponíveis naquela organização, em 3.968 registros e LRU. U significa UNIQUE; NU, NOT UNIQUE. “lt”, “le”, “gt” e “ge” correspondem a <, <=, > e >=. Igualdades nas duas variantes NU podem ter apenas scan porque a chave primária é CR e não DRE. A tabela compara custo de consulta com índices já construídos; não inclui o custo de criá-los ou mantê-los.

### Efeito das políticas em toda a matriz

| Bateria, pares equivalentes | LRU menor E/S | Empate | FIFO menor E/S |
| --- | --- | --- | --- |
| Seleções | 24 | 206 | 10 |
| Junções | 23 | 137 | 20 |

A comparação mantém tamanho, consulta/algoritmo, organização e índices fixos e usa a primeira repetição; as demais confirmam estabilidade de E/S. A política não substitui a escolha do caminho de acesso. O microexperimento com páginas quentes da frente 1 continua útil para mostrar reuso, mas não é uma medição de todas as cargas desta matriz.

### Custos de todos os algoritmos e tamanhos

| Registros R x S | Política | Algoritmo | Estimativa: min a max | Medido: min a max |
| --- | --- | --- | --- | --- |
| 248 x 248 | LRU | Nested-loop | 16 a 20 | 16 a 22 |
| 248 x 248 | LRU | Sort-merge | 16 a 20 | 16 a 22 |
| 248 x 248 | LRU | PHJ | 48 a 60 | 50 a 56 |
| 248 x 248 | FIFO | Nested-loop | 16 a 20 | 16 a 22 |
| 248 x 248 | FIFO | Sort-merge | 16 a 20 | 16 a 22 |
| 248 x 248 | FIFO | PHJ | 48 a 60 | 50 a 56 |
| 248 x 3968 | LRU | Nested-loop | 136 a 202 | 136 a 204 |
| 248 x 3968 | LRU | Sort-merge | 136 a 590 | 136 a 486 |
| 248 x 3968 | LRU | PHJ | 408 a 606 | 410 a 478 |
| 248 x 3968 | FIFO | Nested-loop | 136 a 202 | 136 a 204 |
| 248 x 3968 | FIFO | Sort-merge | 136 a 590 | 136 a 485 |
| 248 x 3968 | FIFO | PHJ | 408 a 606 | 424 a 496 |
| 3968 x 3968 | LRU | Nested-loop | 1408 a 1988 | 1408 a 1999 |
| 3968 x 3968 | LRU | Sort-merge | 256 a 942 | 256 a 958 |
| 3968 x 3968 | LRU | PHJ | 768 a 942 | 1264 a 1334 |
| 3968 x 3968 | FIFO | Nested-loop | 1408 a 1988 | 1408 a 1999 |
| 3968 x 3968 | FIFO | Sort-merge | 256 a 942 | 256 a 958 |
| 3968 x 3968 | FIFO | PHJ | 768 a 942 | 1171 a 1353 |

Cada linha resume 20 arranjos físicos, com três repetições por arranjo. Os intervalos não são barras de erro: mostram configurações diferentes. A previsão exata e a diferença medida de cada caso estão no CSV. A E/S inclui leituras e escritas e exclui materialização da saída.

| R x S | Política | Nested-loop: mínimos | Sort-merge: mínimos | PHJ: mínimos |
| --- | --- | --- | --- | --- |
| 248 x 248 | LRU | 20 | 20 | 0 |
| 248 x 248 | FIFO | 20 | 20 | 0 |
| 248 x 3968 | LRU | 20 | 10 | 0 |
| 248 x 3968 | FIFO | 20 | 10 | 0 |
| 3968 x 3968 | LRU | 0 | 20 | 0 |
| 3968 x 3968 | FIFO | 0 | 20 | 0 |

As contagens incluem empates; por isso uma linha pode somar mais de 20. Elas não são uma probabilidade de um algoritmo vencer fora da amostra. Para relações pequenas, o nested-loop evita preparar temporários. Quando as duas entradas oferecem a ordem da junção, sort-merge evita a ordenação. PHJ permanece sensível ao tamanho das partições e ao skew; sua escolha deve ser sustentada pelo cenário, não só pelo custo-base 3 x (Br + Bs).

Não houve configuração com variação de E/S de 5% ou mais nas repetições. O tempo variou pelo menos 5% em 285 das 360 configurações de junção, mesmo com execução sequencial. Portanto, a conclusão privilegia blocos transferidos; os tempos são observações e não sustentam um ranking estável.

### Síntese para configuração física

Para igualdade única, hash primário ou hash secundário no heap evita a varredura. Para faixas pequenas, B+ pode compensar mesmo com dados dispersos. Para faixas amplas, o heap com índice secundário pode fazer mais leituras que um scan; a B+ primária pelo campo mantém vantagem por localidade. Manter uma segunda cópia agrupada exige contabilizar espaço e reconstrução, não apenas o ganho de leitura. Os ensaios de manutenção mostram por que dimensionar o hash só para a carga inicial pode provocar overflow depois de inserções.

No buffer, 32 páginas é a configuração avaliada, não um tamanho universalmente ótimo. Use o comparativo LRU/FIFO acima junto com o padrão de reuso. Nas junções, a relação menor, a ordem disponível e a memória de trabalho orientam a escolha. Os testes funcionais e de estresse sustentam os contratos nos casos exercitados; não substituem a comparação de custos nem autorizam extrapolar desempenho para bases maiores sem nova medição.
<!-- FIM_RESULTADOS_ATUAIS -->

## 9. Como reproduzir e interpretar os limites

Execute `python tests/revalidar_pos_merge.py --saida results/nova_revalidacao` a partir da raiz. O destino deve ser novo: o script recusa substituir uma execução anterior. Ele roda a suíte, seleções, junções, ocupação e manutenção em sequência; registra comando, saída e código de retorno por etapa, além da revisão Git e dos hashes do código. Não depende de pacotes externos para os experimentos.

Para refazer especificamente a matriz histórica de 1.680 seleções, use um checkout separado: `git worktree add --detach ../cbd-historico-5ee38a5 5ee38a5`. Nesse diretório, execute `python tests/bench_frente4.py --saida results/reexecucao_selecoes_5ee38a5.csv`. Executar o roteiro da versão atual sobre o CSV antigo produziria outra matriz e apagaria a referência histórica.

O script `docs/gerar_complementos.py` resume todas as linhas das campanhas atuais e produz as tabelas e o gráfico de estimativas da seção 8. Os CSVs completos permitem conferir cada cenário, inclusive aqueles não destacados na discussão. A geração dos PDFs usa `python docs/gerar_relatorios.py` e requer ReportLab.

O uso de uma cópia ordenada adicional como clustering continua sendo uma interpretação a confirmar com o professor. A seleção clustering dessa cópia possui evidência histórica; as junções e a ocupação são revalidadas na campanha atual. Não se deve confundir essa cópia com o agrupamento já existente nas folhas da B+ primária NOT UNIQUE.

O sort-merge declara erro se um grupo de chaves repetidas exceder a memória disponível. A carga mestre-detalhe medida não exige manter um grupo grande dos dois lados. Não há suporte geral a transações, recuperação de falhas ou concorrência. A E/S mede transferências do gerenciador de arquivos; cache do SO, latência real do disco e memória total do processo não estão modelados.
