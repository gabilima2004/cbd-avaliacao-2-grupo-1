# Bancada experimental do Partition Hash Join

Este guia registra as etapas da bancada do PHJ. As listas de integrações futuras descrevem o estado de cada etapa. A [campanha integrada de referência](../results/pos_merge_2026_12_01/) já inclui os três operadores e as cinco categorias de acesso. Consulte também os [comandos atuais](../README.md#executar-e-conferir).

## Atualização: integração dos três joins (29/11/2026)

As implementações recebidas em `juncoes/nested_loop.py` e
`juncoes/sort_merge.py` foram integradas pelo módulo `bancada/frente5.py`.
Os adaptadores `block_nested_loop_join` e `sort_merge_join` seguem
`JoinRequest → JoinExecution`; agora também estão no registro da CLI geral
`bancada.phj`. O comando antigo sem JSON continua a executar PHJ + Heap/Heap.
O primeiro calcula `B_externo + ceil(B_externo/(M-2)) × B_interno` (menor lado
externo); o segundo estima ordenação e merge conforme os lados já ordenados.
Em B+ primária pela chave do join, usa as folhas em ordem sem gerar corridas.

```powershell
python -m unittest discover -v
python -m bancada.comparar_campanhas
python -m bancada.campaign_frente5
python -m bancada.graficos_frente5
python -m bancada.phj --configurations results/frente5_campanha_configs.json --output results/joins_cli_reproducao.csv
```

O comando `campaign_frente5` recria seus próprios quatro arquivos
`results/frente5_campanha*` (CSV bruto, métricas, resumo e configurações), sem
alterar os resultados PHJ. Para comparação reproduzível dos três operadores,
execute também `python -m bancada.campaign` e então
`python -m bancada.comparar_campanhas`. A CLI geral aceita uma lista JSON com
qualquer um dos três `algorithm`; o último comando acima é uma demonstração
opcional e reexecuta as 396 configurações do colega em arquivo separado.

No estado verificado, os dois CSVs de campanha contêm 594 medições `ok`:
66 configurações comuns, três operadores e três repetições por operador.
As 594 saídas têm o mesmo par (contagem, checksum) por configuração; cada
campanha valida separadamente o multiconjunto completo das seis colunas com
SQLite fora do cronômetro. Não sobraram pins ou arquivos temporários e todas
as linhas registraram flush. A suíte completa passou: 137 testes.
Os testes de bancada cobrem os 11 layouts disponíveis em LRU/FIFO para os
dois novos joins, incluindo B+ e Hash reais, e exercitam a CLI com os três.

Uma execução independente na branch atual foi salva em
`results/frente5_integracao_validada.csv`, com seus arquivos `_metricas.csv`,
`_resumo.csv` e `_configs.json` homônimos. Foram 396/396 medições válidas e
396 validações SQLite; os 132 grupos mantiveram a mesma E/S medida e estimada
da campanha anterior. Comparada ao PHJ, essa nova execução também passou nas
66 configurações comuns e 594 linhas. O novo resumo registrou CV > 5% em
54 grupos BNL e 45 SMJ (99/132); o resumo antigo registrava 30 e 37.
Comando exato para refazer a execução independente:

```powershell
python -m bancada.campaign_frente5 --output results/frente5_integracao_validada.csv --metrics results/frente5_integracao_validada_metricas.csv --summary results/frente5_integracao_validada_resumo.csv --configs results/frente5_integracao_validada_configs.json
python -c "from bancada.comparar_campanhas import check; print(check(['results/phj_campanha_integrada.csv','results/frente5_integracao_validada.csv']))"
```

O CSV distingue organização física, acesso disponível e efetivo. BNL varre
os dois lados; SMJ usa `bplus_ordered_scan` na B+ primária pertinente ou
`scan+sort`/`hash_full_scan+sort` nos outros lados. Hash secundário UNIQUE
de Aluno continua registrado como disponível, mesmo quando não é consultado.
O contrato de temporários, buffer frio, cronômetro, checksum e flush é o de
`measure_join()` para todos. As seções históricas abaixo descrevem o estado
anterior à entrega dos joins. A B+ secundária NOT UNIQUE de Inscrição e os
casos dependentes de clustering permanecem pendentes.

## Campanha integrada do PHJ (28/11/2026)

Execute na raiz do repositório:

```powershell
python -m unittest discover -q
python -m unittest tests.test_phj_campaign -v
python -m bancada.campaign
```

O último comando escreve arquivos novos, sem substituir os CSVs históricos:
`results/phj_campanha_integrada.csv` (198 medições),
`results/phj_campanha_integrada_resumo.csv` (66 grupos e CV de cada um),
`results/phj_campanha_integrada_configs.json` (configurações executadas) e
`docs/RELATORIO_CAMPANHA_PHJ.md` (cobertura, 20 grupos acima de 5% e pendências).
O oráculo SQLite compara o multiconjunto completo das seis colunas antes de
cada medição. O checksum de referência usado por `measure_join()` deriva do
resultado SQLite. Buffer frio, contadores e flush seguem o contrato da bancada.
As três repetições foram válidas em cada um dos 66 grupos; as 20 configurações
com CV acima de 5% permanecem visíveis para análise, sem serem descartadas.

## Cenários com índice secundário

O enunciado exige Hash secundário para o campo UNIQUE de Aluno e B+ secundária
sem repetição de chave nas folhas para o campo NOT UNIQUE de Inscrição. Na
branch atual, `HashSecundario(HashPrimario, HeapFile)` permite guardar a chave
e o RID de Aluno: a carga ocorre fora da medição, `find_rid()` recupera o RID e
`find()` lê o registro pelo Buffer Pool. `SecondaryHashHeapSource` preserva a
varredura do Heap para o PHJ e expõe a busca pelo índice separadamente.

| Organização e predicado | Estado | Acesso efetivo do PHJ |
|---|---|---|
| Aluno Heap + Hash secundário UNIQUE; Inscrição B+ primária em `aluno_id` | executável (`primary_secondary`) | scan do Heap + folhas B+ |
| Aluno B+ primária; Inscrição Heap + B+ secundária NOT UNIQUE | pendente: B+ secundária com lista de RIDs por chave repetida | indisponível |
| Aluno Heap + Hash secundário UNIQUE; Inscrição Heap + B+ secundária NOT UNIQUE | pendente: mesma B+ secundária (`secondary_secondary`) | indisponível |
| Aluno ou Inscrição organizados em B+/Hash com B+ secundária clustering | pendente: implementação e confirmação da semântica de clustering | indisponível |

O PHJ sempre particiona a partir de `scan_pages()`; ele não executa buscas
pontuais pelo Hash secundário. O CSV distingue `physical_organization_r/s`,
`available_access_r/s` (inclui `+hash_secondary_unique`) e
`effective_access_r/s` (varredura). A E/S da carga e da verificação por RID não
entra na medição do join. Configurações sem índice secundário implementado
falham explicitamente antes da medição, em vez de produzir linhas que sugiram
uso de índice. A B+ primária para `aluno_id` repetido usa o desempate por
`inscricao_id` e não substitui a B+ secundária exigida no enunciado.

Exemplo de configuração JSON para o caso disponível:

```json
[{"algorithm":"partition_hash_join","organization":"heap-bplus","access_scenario":"primary_secondary","secondary_r":"hash_unique","scenario":"small-large","seed":42,"policy":"LRU","buffer_pages":32,"memory_pages":16}]
```

`python -m unittest tests.test_secondary_scenarios -v` verifica RIDs, chaves
repetidas, E/S de dados e índice pelo Buffer Pool, a equivalência com SQLite,
os metadados da bancada e os bloqueios explícitos das combinações pendentes.

## Disponibilidade de joins e índices na branch `frente-6-hashjoin`

Na revisão de integração, apenas `partition_hash_join/core.py` oferece um
algoritmo de junção executável. Não há implementação de Block Nested Loop Join
nem Sort-Merge Join nesta branch ou na árvore local de `origin/main`. Suas
assinaturas e fórmulas de custo reais ainda não podem ser verificadas; por isso
não foram criados adaptadores que simulassem os algoritmos dos colegas. Quando
os módulos forem incorporados, seus adaptadores deverão implementar
`execute(JoinRequest) -> JoinExecution`, `access_paths()` e `estimate_io()` com
base nas interfaces e no acesso efetivo de cada implementação.

`hash_externo.HashSecundario` oferece busca por RID sobre Heap, mas não é um
algoritmo de join. A Árvore B+ primária expõe `scan_pages()`; o acesso
`secondary` em `BPlusTree.find_equal/find_range` ainda lança
`NotImplementedError`. O Hash secundário de Aluno pode estar disponível na
configuração, mas o PHJ não consulta esse índice durante o join: os cenários
disponíveis do PHJ usam varredura integral das fontes.

`python -m unittest tests.test_phj_primary_integration -v` validou em SQLite
Heap × Heap, B+ × Heap, B+ × B+ e B+ × Hash, inclusive o cenário pequeno de
35 alunos × 100 inscrições em LRU e FIFO. Os pares foram comparados como
multiconjuntos das seis colunas; a suíte completa passou com 99 testes.

## Revisão de comparabilidade

`run_configurations()` prepara os dados lógicos, constrói as relações e os
índices e chama `pool.flush()` antes de `measure_join()`. Para cada repetição,
`measure_join()` aplica `drop_all()` e `reset_stats()` antes de iniciar o
cronômetro. O tempo cobre `adapter.execute()`, consumo integral do iterador,
checksum independente de ordem, fechamento do iterador e flush final. A
referência esperada é produzida fora do trecho cronometrado. O CSV é escrito
depois que a execução termina. Não há limpeza do cache do sistema operacional
nem `fsync`, como indicado nas limitações da bancada.

O contrato de `JoinExecution` é igual para cada adaptador. Se a saída diverge
em contagem ou checksum, a linha recebe `mismatch`; uma exceção durante a
execução, fechamento ou flush recebe `error` e aparece com `error_message`.
O flush agora também roda após falha do adaptador. `pending_writes_flushed`,
`temporary_files_cleaned` e `pinned_pages_after` indicam a condição final;
temporários esquecidos ou páginas ainda fixadas invalidam a execução. O
adaptador é responsável por remover os seus próprios temporários, e o executor
fecha o Buffer Pool depois de colher as métricas.

O teste `python -m unittest tests.test_bancada_contract -v` usa um adaptador
simples sobre Heap real e confirma cache frio em repetições consecutivas,
consumo completo, checksum, `mismatch` e `error` no CSV, flush após exceção e
detecção de temporários não removidos. A correção feita nesta revisão foi
mover o flush para um bloco `finally`: anteriormente uma exceção do adaptador
pulava o flush, mas a linha ainda declarava escritas pendentes descarregadas.

## Executor configurável

`run_configurations(output, configurations, adapters=...)` recebe uma lista de
`ExperimentConfig`. Cada item seleciona algoritmo, par de organizações,
cenário de cardinalidade, cenário de acesso, seed, política LRU/FIFO, páginas
do buffer e orçamento de memória. O executor gera os dados lógicos e carrega
as relações fora da medição; `measure_join()` centraliza buffer frio,
contadores, cronômetro, consumo completo, validação e flush. A exportação do
CSV ocorre ao fim da matriz. Pela CLI, o PHJ é o adaptador disponível; novos
joins podem ser registrados via argumento `adapters` na API Python.

Para escolher configurações individuais na CLI, salve uma lista JSON, por
exemplo `configs.json`:

```json
[
  {"algorithm":"partition_hash_join","organization":"heap-heap","scenario":"small-large","access_scenario":"full_scan","seed":42,"policy":"LRU","buffer_pages":32,"memory_pages":16},
  {"algorithm":"partition_hash_join","organization":"bplus-hash","scenario":"small-large","access_scenario":"full_scan","seed":43,"policy":"FIFO","buffer_pages":32,"memory_pages":8}
]
```

Execute `python -m bancada.phj --configurations configs.json --output results/configurados.csv`.
O comando sem `--configurations` mantém a matriz anterior. Para outro
adaptador, registre seu nome na API e implemente `execute(request)`. Ele pode
fornecer `estimate_io(request, spec)` e `access_paths(request, scenario)`; sem
fórmula, `theoretical_base_io`, `io_difference` e `io_ratio` ficam vazios no
CSV, e o relatório exibe “indisponível”. O PHJ fornece sua referência simples
`3 × (páginas R + páginas S)`; somente `full_scan` é aplicável a ele.

Cada linha nova registra `physical_organization_r/s`, `available_access_r/s`,
`effective_access_r/s` e `access_scenario`. `read_results()` preenche os campos
ausentes nos CSVs históricos, inferindo a organização a partir do acesso
disponível e usando `full_scan` como cenário padrão.

## Organizações primárias no PHJ

Os adaptadores em `bancada/sources.py` apresentam a mesma interface de páginas
ao `RelationInput`. A B+ devolve tuplas de inteiros nas folhas; cada página é
convertida para registros de 128 bytes com `buffer_heap.registro.encode` antes
de entrar no PHJ. `r_data_pages`/`s_data_pages` usam `n_leaves` para B+, sem
incluir cabeçalho nem nós internos. Para Hash, usam todos os buckets mais as
páginas de overflow, inclusive buckets vazios, tal como `scan_pages()` os
percorre. A organização primária de Aluno é pela chave `aluno_id`; a de
Inscrição no Hash é por `aluno_id`, com duplicatas. A B+ recebe carga em massa;
o Hash recebe carga por inserção. Ambas as cargas ficam fora da medição.

As quatro comparações principais usam a mesma geração lógica de Aluno e
Inscrição para cada tamanho e seed:

| Cenário | Organização de Aluno | Organização de Inscrição | Caminho efetivo do PHJ |
|---|---|---|---|
| `heap-heap` | Heap | Heap | scans de Heap |
| `bplus-heap` | B+ primária | Heap | folhas B+ e scan de Heap |
| `bplus-bplus` | B+ primária | B+ primária | folhas de ambas as árvores |
| `bplus-hash` | B+ primária | Hash primário | folhas B+ e scan completo de Hash |

Também está disponível `heap-hash` para isolar o efeito do Hash em um lado.
`physical_organization_r/s` descreve a organização gravada;
`available_access_r/s` descreve o acesso oferecido por ela;
`effective_access_r/s` registra a varredura efetiva. O PHJ sempre particiona ambas as entradas, portanto
não executa busca pontual pelo índice. `theoretical_base_io` mantém a estimativa
simples `3 * (páginas R + páginas S)`; as contagens medidas vêm do Buffer Pool e
incluem temporários. Consulte `validation_status` e `result_checksum` para
confirmar que cada organização produziu os mesmos pares.

Na raiz do repositório, execute os quatro cenários separadamente:

```powershell
python -m bancada.phj --organizations heap-heap --output results/phj_heap_heap.csv
python -m bancada.phj --organizations bplus-heap --output results/phj_bplus_heap.csv
python -m bancada.phj --organizations bplus-bplus --output results/phj_bplus_bplus.csv
python -m bancada.phj --organizations bplus-hash --output results/phj_bplus_hash.csv
```

Ou gere um CSV comparativo com a mesma seed e os mesmos tamanhos:

```powershell
python -m bancada.phj --organizations heap-heap bplus-heap bplus-bplus bplus-hash --output results/phj_organizacoes.csv
```

O comando original `python -m bancada.phj --output results/partition_hash_join_initial.csv`
continua executando apenas Heap + Heap.

### Validação com SQLite (28/11/2026)

Execute `python -m unittest tests.test_phj_primary_integration -v` para conferir
Heap × Heap, B+ × Heap, B+ × B+ e B+ × Hash em LRU e FIFO, tanto com 35 × 100
como com 248 × 3.968 registros. Cada caso usa FileManager e BufferPool reais,
carrega os mesmos dados antes da execução, decodifica as duas tuplas do PHJ e
compara um `Counter` das seis colunas `(Aluno.*, Inscrição.*)` com o `INNER JOIN`
do SQLite. Chaves de aluno repetidas nas inscrições testam a multiplicidade dos
pares. Os IDs únicos de ambas as tabelas impedem duplicatas idênticas das seis
colunas, mas o `Counter` preserva qualquer multiplicidade que apareça. O teste
também confirma contagem de folhas, buckets com overflow, ausência de arquivos
temporários no diretório e no catálogo e nenhuma página fixada após consumir o
iterador.

Durante esta validação, faltava `bplus-bplus` nas escolhas do comando da bancada;
foi acrescentado. O primeiro teste emitiu `ResourceWarning` porque o contexto
do SQLite encerrava a transação sem fechar a conexão; a função de referência
passou a fechá-la explicitamente. Não houve diferença entre os multiconjuntos.
Para executar toda a suíte, inclusive os testes da Árvore B+:
`python -m unittest discover -v`. Nesta execução, os 99 testes passaram.

## Objetivo e escopo

Esta bancada prepara o Partition Hash Join para uma comparação futura com Block
Nested Loop Join e Sort-Merge Join. A matriz inicial executa:

- relações armazenadas em Heap File;
- Partition Hash Join;
- tamanhos pequeno–pequeno, pequeno–grande e grande–grande;
- políticas LRU e FIFO;
- três repetições por configuração.

A matriz completa com os outros algoritmos ainda não foi
implementada. O objetivo desta etapa é estabelecer um contrato comum, uma
fronteira de medição clara e um CSV que possa ser reutilizado posteriormente.

## Arquivos da bancada

| Arquivo | Responsabilidade |
|---|---|
| `bancada/core.py` | Contrato comum, adaptador do PHJ, medição, validação e CSV |
| `bancada/phj.py` | Geração das relações e matriz inicial do PHJ |
| `bancada/__init__.py` | Interface pública da bancada |
| `tests/test_bancada_phj.py` | Testes do contrato, geração, métricas e exportação |
| `results/partition_hash_join_initial.csv` | Resultado real da primeira matriz oficial |

## Interface padronizada

Os algoritmos de join devem receber uma `JoinRequest`:

```python
JoinRequest(
    relation_r=relation_r,
    relation_s=relation_s,
    key_r=0,
    key_s=1,
    buffer=pool,
    memory_pages=16,
    options={'max_depth': 3},
)
```

Campos:

- `relation_r`: relação esquerda;
- `relation_s`: relação direita;
- `key_r`: campo ou extrator da chave de R;
- `key_s`: campo ou extrator da chave de S;
- `buffer`: Buffer Pool compartilhado;
- `memory_pages`: páginas de trabalho reservadas ao algoritmo;
- `options`: parâmetros que pertencem somente ao algoritmo.

Um adaptador implementa:

```python
class JoinAdapter:
    name: str

    def execute(self, request: JoinRequest) -> JoinExecution:
        ...
```

`JoinExecution` contém:

- `pairs`: iterador de pares `(registro_r, registro_s)`;
- `specific_metrics()`: função consultada depois do consumo do iterador.

O `PartitionHashJoinAdapter` converte a requisição comum para `RelationInput` e
`PartitionHashJoin`. Block Nested Loop e Sort-Merge poderão implementar novos
adaptadores sem alterar o núcleo do PHJ ou a função de medição.

## Dados usados

O gerador representa uma relação mestre–detalhe:

```text
Aluno(aluno_id, dre, faixa_cr)
Inscricao(inscricao_id, aluno_id, turma_id)
```

Predicado da junção:

```text
Aluno.aluno_id = Inscricao.aluno_id
```

Propriedades:

- `aluno_id` é único em Aluno;
- toda inscrição referencia um aluno existente;
- uma inscrição produz exatamente um par no resultado;
- a semente padrão é 42;
- pequena: 248 registros, equivalentes a 8 páginas de dados cheias;
- grande: 3.968 registros, equivalentes a 128 páginas de dados cheias.

Os mesmos dados lógicos são usados em todas as políticas e repetições de um
cenário. A geração ocorre antes do cronômetro.

## Configuração inicial

| Parâmetro | Valor padrão |
|---|---:|
| Registros da relação pequena | 248 |
| Registros da relação grande | 3.968 |
| Páginas do Buffer Pool | 32 |
| Páginas de trabalho do join | 16 |
| Seed | 42 |
| Repetições | 3 |
| Políticas | LRU e FIFO |
| Cenários | pequena–pequena, pequena–grande e grande–grande |

Isso gera 18 linhas:

```text
3 cenários × 2 políticas × 3 repetições = 18 execuções
```

## Fronteira da medição

### Fora do cronômetro

- geração das tuplas;
- criação e carga dos Heap Files de entrada;
- flush inicial das entradas;
- cálculo do resultado de referência;
- criação do identificador do experimento;
- escrita do CSV;
- fechamento final do pool depois de todas as repetições.

### Dentro do cronômetro

- criação do operador pelo adaptador;
- particionamento;
- build e probe;
- reparticionamento ou fallback, quando necessários;
- consumo completo do gerador;
- cálculo do checksum da saída;
- cleanup executado ao terminar o gerador;
- `buffer.flush()` para incluir escritas ainda pendentes.

Antes de iniciar o cronômetro, a bancada chama:

```python
buffer.drop_all()
buffer.reset_stats()
```

Assim, cada repetição começa com Buffer Pool frio e contadores zerados. O cache
do sistema operacional não é descartado; portanto, “buffer frio” refere-se ao
Buffer Pool implementado pelo projeto.

## Política de saída

A saída não é gravada em outro Heap File. Todos os pares são consumidos e cada
par contribui para:

- uma contagem total;
- um checksum BLAKE2b de 128 bits acumulado de forma independente da ordem.

Essa política evita que a ordem física escolhida por um algoritmo altere a
validação. Ela também preserva multiplicidade: pares repetidos contribuem
repetidamente para o acumulador.

O tempo inclui a contagem e o checksum. Os outros algoritmos deverão usar a
mesma função `measure_join`, garantindo o mesmo custo de consumo da saída.

Não há materialização da saída e não há chamada a `fsync`. As escritas passam
pelo `FileManager` sem buffering Python e o `BufferPool.flush()` é chamado, mas
o instante em que o sistema operacional persiste os bytes no dispositivo físico
não faz parte do modelo.

## Validação

O gerador conhece a chave primária de cada aluno e calcula antecipadamente o
resultado mestre–detalhe esperado, fora do cronômetro.

Depois da execução, a bancada compara:

- quantidade observada e esperada de pares;
- checksum observado e esperado;
- contador `output_pairs` do PHJ e quantidade consumida.

O campo `validation_status` assume:

- `ok`: contagem, checksum e contador interno concordam;
- `mismatch`: a execução terminou, mas o resultado está incorreto;
- `error`: uma exceção ocorreu; a mensagem fica em `error_message`.

Uma linha com erro ainda pode ser exportada, o que evita perder a identificação
da configuração que falhou. O comando termina com código diferente de zero se
qualquer linha não estiver com status `ok`.

## Métricas gerais

Estas métricas vêm diretamente do Buffer Pool:

- `physical_reads`;
- `physical_writes`;
- `cache_hits`;
- `cache_misses`;
- `buffer_requests`;
- `hit_rate`;
- `evictions`.

A bancada não cria contadores paralelos de leitura ou escrita.

## Métricas específicas do PHJ

- `partitions_created`;
- `repartition_passes`;
- `fallback_partitions`;
- `max_depth`;
- `build_records`;
- `max_build_records`;
- `probe_records`;
- `null_records`;
- `temp_reads`;
- `temp_writes`.

Esses campos podem ficar zerados para outros algoritmos. Quando Block Nested
Loop e Sort-Merge forem adicionados, suas métricas próprias devem usar novas
colunas ou um conjunto comum definido pelo grupo, sem alterar o significado das
colunas existentes.

## Estrutura do CSV

Cada linha possui 45 campos. Os principais são:

| Grupo | Campos |
|---|---|
| Identificação | `experiment_id`, `algorithm`, `seed`, `repetition` |
| Dados | `r_size`, `s_size`, `r_data_pages`, `s_data_pages` |
| Memória | `buffer_pages`, `memory_pages`, `replacement_policy` |
| Tempo | `elapsed_seconds` |
| Buffer | `physical_reads`, `physical_writes`, `cache_hits`, `cache_misses`, `buffer_requests`, `hit_rate`, `evictions` |
| Custo | `theoretical_base_io`, `measured_io`, `io_difference`, `io_ratio` |
| Resultado | `result_count`, `result_checksum`, `validation_status`, `error_message` |
| Acesso | `available_access_r`, `available_access_s`, `effective_access_r`, `effective_access_s` |
| PHJ | `partitions_created`, `repartition_passes`, `fallback_partitions`, `max_depth`, `build_records`, `max_build_records`, `probe_records`, `null_records`, `temp_reads`, `temp_writes` |
| Política de medição | `output_policy`, `output_materialized`, `pending_writes_flushed`, `os_fsync` |

O formato é plano e pode ser aberto diretamente por Python, Excel, LibreOffice,
R ou ferramentas de gráficos.

## Passo a passo para executar

### 1. Abrir o diretório do projeto

No PowerShell:

```powershell
cd D:\Code\Trab\cbd-avaliacao-2-grupo-1
```

### 2. Executar todos os testes

```powershell
python -m unittest discover -s tests -v
```

O resultado esperado é `OK`. Não prossiga para a campanha oficial se houver
falha.

### 3. Executar somente os testes da bancada

```powershell
python -m unittest tests.test_bancada_phj -v
```

Esses testes usam tamanhos reduzidos e verificam contrato, reprodutibilidade,
métricas e CSV.

### 4. Fazer uma execução curta de verificação

```powershell
python -m bancada.phj `
  --output results/phj_smoke.csv `
  --small-size 8 `
  --large-size 40 `
  --buffer-pages 4 `
  --memory-pages 3 `
  --seed 7 `
  --repetitions 1
```

Devem ser produzidas seis linhas: três cenários vezes duas políticas.

### 5. Executar a matriz inicial oficial

Todos os valores oficiais já são os padrões:

```powershell
python -m bancada.phj `
  --output results/partition_hash_join_initial.csv
```

Forma explícita equivalente:

```powershell
python -m bancada.phj `
  --output results/partition_hash_join_initial.csv `
  --small-size 248 `
  --large-size 3968 `
  --buffer-pages 32 `
  --memory-pages 16 `
  --seed 42 `
  --repetitions 3 `
  --policies LRU FIFO `
  --scenarios small-small small-large large-large `
  --max-depth 3
```

### 6. Executar somente uma parte da matriz

Exemplo: grande–grande com LRU e cinco repetições:

```powershell
python -m bancada.phj `
  --output results/phj_large_large_lru.csv `
  --scenarios large-large `
  --policies LRU `
  --repetitions 5
```

### 7. Conferir falhas no PowerShell

```powershell
Import-Csv results/partition_hash_join_initial.csv |
  Group-Object validation_status |
  Select-Object Name, Count
```

O esperado é somente o grupo `ok`.

### 8. Conferir leituras e escritas

```powershell
Import-Csv results/partition_hash_join_initial.csv |
  Select-Object experiment_id, physical_reads, physical_writes, `
    cache_hits, cache_misses, result_count, validation_status |
  Format-Table -AutoSize
```

### 9. Avaliar estabilidade do tempo

```powershell
Import-Csv results/partition_hash_join_initial.csv |
  Group-Object r_size, s_size, replacement_policy |
  ForEach-Object {
    $times = $_.Group.elapsed_seconds | ForEach-Object { [double]$_ }
    [pscustomobject]@{
      Configuracao = $_.Name
      Minimo = ($times | Measure-Object -Minimum).Minimum
      Maximo = ($times | Measure-Object -Maximum).Maximum
      Media = ($times | Measure-Object -Average).Average
    }
  } | Format-Table -AutoSize
```

Se a variação continuar acima de 5%, execute mais repetições e investigue
interferência do sistema. A contagem de E/S é o indicador principal do trabalho;
tempo de relógio é complementar.

### 10. Gerar resumo estatístico, relatório e gráficos

```powershell
python -m bancada.analysis `
  --input results/partition_hash_join_10_repeticoes.csv `
  --summary results/partition_hash_join_10_repeticoes_resumo.csv `
  --report docs/RESULTADOS_PARTITION_HASH_JOIN.md `
  --charts-dir results/charts `
  --threshold-percent 5
```

O analisador usa o coeficiente de variação, isto é, desvio padrão amostral
dividido pela média. A opção `--fail-unstable` faz o comando terminar com código
2 quando alguma configuração ultrapassa o limite; sem essa opção, a
instabilidade é registrada no relatório sem impedir a geração dos artefatos.

## Evidência da primeira execução oficial

O comando padrão foi executado com sucesso e produziu 18 linhas válidas.

| R | S | Política | Tempo médio inicial | Leituras | Escritas | Hits | Misses | Partições | Repartições | Fallback |
|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 248 | 248 | LRU | 0,011791 s | 32 | 18 | 530 | 32 | 2 | 0 | 0 |
| 248 | 248 | FIFO | 0,006859 s | 32 | 18 | 530 | 32 | 2 | 0 | 0 |
| 248 | 3.968 | LRU | 0,035072 s | 272 | 138 | 4.490 | 272 | 2 | 0 | 0 |
| 248 | 3.968 | FIFO | 0,048265 s | 279 | 145 | 4.483 | 279 | 2 | 0 | 0 |
| 3.968 | 3.968 | LRU | 0,102108 s | 748 | 516 | 9.225 | 748 | 24 | 1 | 0 |
| 3.968 | 3.968 | FIFO | 0,108907 s | 716 | 484 | 9.257 | 716 | 24 | 1 | 0 |

Todas as execuções retornaram a quantidade esperada de pares:

- pequena–pequena: 248;
- pequena–grande: 3.968;
- grande–grande: 3.968.

As métricas de E/S foram estáveis entre as três repetições de cada configuração.
Os tempos não ficaram dentro de uma faixa de 5% nesta primeira rodada. A maior
variação ocorreu em execuções muito curtas e em algumas primeiras repetições.
Portanto, esses tempos servem como evidência de funcionamento, não como conclusão
estatística final.

O caso grande–grande realizou um reparticionamento. Nenhum caso precisou usar o
fallback.

Uma campanha posterior com dez repetições por configuração também validou todas
as 60 execuções e manteve a E/S constante. Nenhuma das seis configurações ficou
abaixo de 5% de coeficiente de variação temporal. O resultado consolidado está
em `docs/RESULTADOS_PARTITION_HASH_JOIN.md`; por isso, a análise final prioriza
E/S e trata tempo como indicador complementar sensível ao ambiente.

## Interpretação inicial

O cenário pequeno–pequeno usa uma partição por lado e tem custo próximo do
modelo clássico de leitura, escrita e releitura. Os cabeçalhos temporários
explicam parte das operações adicionais.

No cenário pequeno–grande, LRU e FIFO já apresentam contagens diferentes porque
o conjunto ativo de páginas supera o espaço disponível durante partes do
particionamento.

No cenário grande–grande, uma das partições ficou acima do limite do build e foi
reparticionada. Por isso o custo ultrapassa a fórmula simples:

```text
3 × (blocos de R + blocos de S)
```

Também há custo dos cabeçalhos dos Heap Files temporários e atualizações da
lista de páginas livres. A comparação teórica final deve declarar se inclui ou
exclui esses metadados.

## Limites da medição

- O cronômetro inclui checksum da saída; isso é intencional e deve ser igual
  para todos os joins.
- A saída não é materializada em disco.
- `BufferPool.flush()` está dentro do tempo, mas não há `fsync`.
- O cache do sistema operacional não é esvaziado.
- O limite de memória do PHJ é lógico em páginas e não mede o RSS do Python.
- A primeira matriz tem exatamente três repetições e ainda não satisfaz o alvo
  de variação temporal inferior a 5%.
- Somente Heap File e PHJ estão incluídos nesta etapa.
- O tempo de criação de índices não é medido porque este cenário não usa índice.

## Como integrar os outros joins

### Block Nested Loop Join

Criar `BlockNestedLoopJoinAdapter` com:

```python
name = 'block_nested_loop_join'

def execute(self, request):
    return JoinExecution(pairs=..., specific_metrics=...)
```

O adaptador deve usar `request.memory_pages`, respeitar a ordem R/S e não
executar `drop_all()` ou `reset_stats()`. Esse controle pertence à bancada.

Métricas específicas possíveis:

- blocos carregados por lote externo;
- número de rescans da relação interna.

### Sort-Merge Join

Criar `SortMergeJoinAdapter` com o mesmo contrato. Arquivos das corridas e do
merge devem passar pelo Buffer Pool e usar `kind='temp'`.

Métricas específicas possíveis:

- corridas iniciais;
- passes de merge;
- páginas temporárias lidas e escritas.

### Regras comuns

Os novos adaptadores não devem:

- gerar dados;
- limpar ou zerar o Buffer Pool;
- iniciar cronômetros próprios;
- escrever CSV;
- materializar a saída com política diferente;
- contar leituras e escritas fora do Buffer Pool.

Devem apenas receber `JoinRequest` e devolver `JoinExecution`. Assim,
`measure_join` garante dados, consumo, validação, cronômetro e exportação
comparáveis.

## Critérios registrados para a integração dos operadores

1. Executar toda a suíte de testes.
2. Confirmar que os outros joins usam `JoinRequest` e `JoinExecution`.
3. Gerar uma única base lógica por cenário e seed.
4. Carregar dados e índices fora do cronômetro.
5. Começar cada repetição com Buffer Pool frio.
6. Consumir toda a saída com a mesma política de checksum.
7. Incluir flush pendente dentro do tempo de todos os algoritmos.
8. Exportar uma linha por execução.
9. Rejeitar linhas com `error` ou `mismatch`.
10. Repetir até obter estabilidade ou justificar a variação.
11. Comparar custo medido com custo teórico.
12. Preservar CSV bruto, comandos e ambiente usados no relatório.
