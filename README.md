# Avaliação 2 de CBD — Grupo 1

Python 3.11 e biblioteca padrão. Módulos atuais: `buffer_heap` (frente 1),
`arvore_b` (frente 2), `hash_externo` (frente 3), `indice_bmais` e
`selecoes` (frente 4), `juncoes` (frente 5), `partition_hash_join` e
`bancada` (frente 6).

## Frente 4 — índice B+ secundário e seleções

Python 3.11, sem pacotes externos. Na raiz:

```powershell
python tests/validar_entrega.py --saida results/validacao_ultima_execucao
python tests/verificar_integracao_frente4.py
```

Procure `Ran 166 tests`, `OK`, `EXIT_CODE=0` e `HASHES=OK`.
São 1.440 medições de seleções nas cinco organizações primárias e 810 dos
três joins com os índices integrados. O executor registra stdout/stderr
e propaga as falhas; os resultados preservados ficam em
`docs/ia/frente4/auditoria_final/`.

A B+ secundária mantém uma entrada por valor e listas paginadas de RIDs,
com divisão, redistribuição/fusão e reuso de páginas.
`TabelaSelecao` oferece scan/primary/secondary. O adaptador `BMaisComRID`
usa a B+ primária real; gerações e origem impedem consultar RIDs obsoletos.

A implementação física de clustering no hash pertence à frente 3 e está
na branch `frente-3-hash-externo`. Ela não faz parte desta contribuição.
A integração desse recurso deve ser feita a partir da branch responsável.

Uso e apresentação: [docs/FRENTE4.md](docs/FRENTE4.md).
Bruto, prompts e revisão: [docs/ia/frente4/REVISAO.md](docs/ia/frente4/REVISAO.md).
Cobertura e limites: [docs/AUDITORIA_ENUNCIADO.md](docs/AUDITORIA_ENUNCIADO.md).

## Frente 3 — hash externo

Implementação em Python 3.11, somente biblioteca padrão. Fontes: enunciado da Avaliação 2 (seções 3.5, 4.2 e 7) e plano do grupo. O repositório recebido continha somente esses dois documentos, sem interfaces implementadas nem AGENTS.md.

Na raiz, execute:

```powershell
python tests/run.py
```

Os seis testes de hash agora executam junto com as demais frentes. As linhas UNIQUE, REPETIDA, SECUNDARIO e ESTRESSE descrevem suas verificações, feitas com asserts. A saída desse comando é salva em `docs/ia/testes_ultima_execucao.txt`. Para executar só o hash: `python -m unittest tests.test_hash -v`. Não é necessário instalar dependências. `pypdf` foi usado apenas para ler o enunciado, não faz parte da implementação.

## Uso e integração

```python
from hash_externo import HashPrimario, Registro, HashSecundario

h = HashPrimario(buffer, arquivo, allocate, buckets=4, campo=0, unique=True)
h.insert(Registro(1, 123456789, 50).encode())
registros = list(h.find_equal(0, 1, 'primary'))
# Abrir existente: omitir buckets; configuração é recuperada do bloco 0.
h = HashPrimario(buffer, arquivo, allocate)
```

`buffer.pin(arquivo, bloco)` deve devolver bytes mutáveis de 4096 bytes e `buffer.unpin(arquivo, bloco, dirty=False)` deve liberar a página. Não há I/O direto no hash. O adaptador `allocate(arquivo)` deve reservar um bloco zerado no fim e retornar seu número; criação exige arquivo vazio. Com a frente 1, abra o arquivo com `buffer.fm.open(arquivo, 'data')` (ou `'index'`) e forneça `buffer.allocate`. Arquivos de dados e índice devem ter identificadores distintos.

`Registro` é um codec provisório para três inteiros signed de 64 bits, little-endian, mais 104 bytes de preenchimento. Os campos 0/1/2 representam `aluno_id/dre/faixa_cr` ou `inscricao_id/aluno_id/turma_id`. As consultas devolvem iteradores de registros em `bytes`; `scan_pages()` entrega uma lista por página, sem manter páginas fixadas entre yields. `campo` usa posição, a tradução de nomes deve vir do catálogo.

`HashSecundario(HashPrimario(..., campo=0, unique=True), heap)` armazena entradas de 128 bytes `(chave, bloco, slot)`; `insert(chave, RID)`, `find_rid(chave)`, `find(chave)` e `delete(chave)` são explícitos. `heap.get(RID)` deve recuperar o registro pelo buffer. Exclusão do índice preserva o heap. Inserções, alterações e exclusões no heap precisam atualizar o índice pela camada de tabela; não há sincronização automática nem proteção contra RID obsoleto.

## Decisões físicas

Bloco 0: assinatura/versionamento, quantidade fixa de buckets, campo, unicidade e próximo bloco. Buckets ocupam os blocos 1 a B; overflow é alocado no fim. Cada página reserva 128 bytes para cabeçalho (ponteiro uint64 para o próximo bloco, zero no fim; 31 marcas de ocupação) e contém 31 registros de 128 bytes: `128 + 31*128 = 4096`. Exclusão desmarca o slot; inserção reutiliza o primeiro slot livre em toda a cadeia. Páginas vazias permanecem encadeadas e são reutilizadas, sem compactação ou truncamento.

Função `chave % B`, determinística inclusive com negativos. Módulo tem custo baixo para inteiros; distribuições enviesadas ou múltiplos de B podem gerar cadeias longas, deliberadamente exercitadas nos testes. Dimensionar B antes da carga a partir de `ceil(N/(31*fator_alvo))`, avaliando distribuição e colisões. Não há crescimento dinâmico. Uma busca custa até o comprimento da cadeia; unicidade é verificada na cadeia inteira antes da escrita, inclusive quando há um slot livre anterior. Memória auxiliar é limitada a uma página por leitura, sem dicionário global de chaves.

Faixa sempre percorre todos os blocos de dados e overflow. `last_access='scan'` informa esse caminho efetivo à bancada. Igualdade em outro campo também usa scan. `stats()` inclui cabeçalho, buckets, overflow, registros, ocupação física e fator de carga sobre buckets-base (pode exceder 1). As métricas de E/S devem vir do buffer, não de `stats()`, que também gera requisições e deve ser chamado fora da medição.

## Apresentação do overflow — aproximadamente 30 segundos

“O hash tem quatro buckets e cada bloco comporta 31 registros. Inserimos 32 chaves múltiplas de quatro, que caem no mesmo bucket. A última vai para o bloco de overflow 5. A busca pela chave 124 segue o encadeamento e encontra esse registro. A chave 128 cai no mesmo bucket, percorre a cadeia e retorna vazio. Com valores repetidos, percorremos todos os blocos; também testamos remover um registro do overflow e reutilizar seu espaço.”

## Pendências com o grupo

- Adaptar alocação, identificadores de arquivo, tipo de página e codec de registros às implementações reais; alinhar RID e `heap.get` com a frente 1.
- Validar persistência após flush, fechamento e reabertura de arquivos reais, expulsão de páginas dirty, buffer de 32 páginas, LRU/FIFO e contadores físicos. O simulado guarda o disco em RAM, copia cada página no pin e grava no unpin dirty; não simula cache, disco persistente ou custos reais.
- Integrar índice secundário à interface de consultas da tabela heap e à manutenção de registros; validar nomes de campos no catálogo.
- Rodar bancada integrada com 248/3.968 registros, semente 42, buffer frio, contadores zerados, três repetições e variação menor que 5%; comparar resultados com SQLite e medir custos, não só correção. Não usar os contadores do simulado como resultados de desempenho.
- Confirmar clustering com o professor, conforme ressalva do plano; índice B+ secundário pertence à outra frente.

Não há transações, recuperação de falhas, concorrência, detecção de corrupção de cadeias ou reorganização. Exclusões não devolvem blocos ao sistema operacional.

## Partition Hash Join

O pacote `partition_hash_join` implementa INNER equijoin externo sobre qualquer
fonte reescaneável que ofereça `scan_pages()`. O exemplo abaixo junta o campo 0
do heap esquerdo ao campo 1 do direito:

```python
from partition_hash_join import PartitionHashJoin, RelationInput

operator = PartitionHashJoin(pool, memory_pages=8)
left = RelationInput.from_source(heap_left, 0)
right = RelationInput.from_source(heap_right, 1)

for left_raw, right_raw in operator.join(left, right):
    # processa o par sem modificar os registros originais
    pass

print(operator.stats)
```

O orçamento mínimo é de três páginas. Na fase de build, `B - 2` páginas de
registros podem permanecer na tabela hash; as demais representam a leitura do
probe e a produção lazy do resultado. As partições usam Heap Files classificados
como `temp`, são materializadas e relidas pelo Buffer Pool e são removidas ao
terminar, inclusive em exceções ou quando o gerador é fechado explicitamente.

O hash de particionamento usa BLAKE2b determinístico. Partições grandes são
reparticionadas com outra seed. Se uma nova rodada não reduzir a maior partição,
o operador usa build em lotes de no máximo `B - 2` páginas e reescaneia o probe.
Duplicatas produzem o produto cartesiano esperado. Um extrator que devolva
`None` representa NULL: esses registros não correspondem entre si, como em um
INNER JOIN SQL por igualdade.

O limite é expresso no modelo lógico de páginas e não inclui o overhead de
objetos do interpretador Python. O resultado não é materializado; quem abandonar
a iteração antes do fim deve chamar `close()` no gerador para antecipar a
remoção dos temporários. Uma instância de `PartitionHashJoin` aceita apenas uma
execução ativa por vez.

## Bancada inicial do Partition Hash Join

A matriz inicial Heap File + PHJ pode ser executada com:

```powershell
python -m bancada.phj --output results/partition_hash_join_initial.csv
```

O procedimento, a fronteira da medição, o formato do CSV e os comandos de
verificação estão documentados em `docs/BANCADA_EXPERIMENTAL.md`.

Para consolidar dez repetições e gerar relatório e gráficos:

```powershell
python -m bancada.analysis `
  --input results/partition_hash_join_10_repeticoes.csv `
  --summary results/partition_hash_join_10_repeticoes_resumo.csv `
  --report docs/RESULTADOS_PARTITION_HASH_JOIN.md `
  --charts-dir results/charts
```
