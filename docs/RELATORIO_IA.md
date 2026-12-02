# Avaliação 2 · Relatório de uso de IA

**Universidade Federal do Rio de Janeiro · Construção de Banco de Dados · Grupo 1**

**Professor** Milton R. Ramirez

**Integrantes e DREs** Pedro Araújo Lima - DRE 123492138 · Dimitri Ramos Vidigal - DRE 122138668 · Cecilia Nogueira Rosa - DRE 123128323 · Nicollas Viellas Lee - DRE 123704789 · Gabriella Lima - DRE 123257839 · Giulia Cadorin - DRE 122105940

## 1. Método, colaboração e alcance do registro

Esta revisão acompanha a integração `32046ef` e diferencia três fontes: registros originais preservados, resumos escritos depois e execuções novas de validação. A distinção é necessária porque um resumo fiel não substitui uma transcrição integral, e a primeira versão salva no Git não prova, sozinha, que nunca houve uma edição anterior.

Os links do PDF usam a pasta `fontes` do pacote extraído. Os arquivos brutos continuam completos no repositório; os fragmentos deste relatório foram extraídos deles, com caminho, linhas e hash SHA-256 do conteúdo com finais de linha LF.

O grupo dividiu o problema em seis frentes e fixou contratos físicos e de consulta no [plano](../Plano_de_trabalho_CBD.docx). A IA ajudou a propor desenhos, produzir primeiras versões, criar sondas e organizar testes e documentação. As decisões de projeto foram confrontadas com o enunciado, com invariantes de páginas, com medições de E/S e com SQLite. A cronologia e a proveniência de cada registro estão no [TRACK_IA](TRACK_IA.md). A fidelidade do registro depende da evidência disponível em cada frente.

Os artefatos brutos ficam no caminho original. Os resultados de versões diferentes aparecem com sua fase, carga e fonte. Testes com dublês validam contratos, e as campanhas físicas rodam com o buffer real. Falhas de testes, integração e captura de saída são identificadas separadamente dos defeitos do operador.

### Perguntas de revisão por frente

As perguntas abaixo são exemplos retrospectivos simulados, redigidos para explicar o método de colaboração. Cada uma remete a um registro real do problema, da decisão ou do teste correspondente.

- **1 · Buffer e heap.** Se o pool estiver todo fixado, em que momento a alocação pode falhar? Como o teste detecta um bloco reservado sem frame, e como medimos o custo de procurar vagas no heap? [Revisão e medidas](ia/frente1/REVISAO_E_POST_MORTEM_FRENTE1.md)
- **2 · B+ primária.** O desenho mantém a ocupação mínima depois de uma carga ordenada? Como uma sonda pode revelar um pin retido quando a entrada é inválida? [Log de discussão](../arvore_b/prompts/frente2_prompts.md) · [Sondas e revisão](../arvore_b/review/REVIEW_FASE2.md)
- **3 · Hash externo.** Se várias chaves caírem no mesmo bucket, a busca ainda encontra um registro no fim do overflow após uma exclusão? Como repetimos o teste com o buffer real e conferimos os resultados com SQLite? [Testes de integração](ia/integracao_frente3_integrados.txt)
- **4 · B+ secundária e seleções.** O que acontece se o limite da faixa for `None`? Depois de reorganizar a tabela, como detectamos que o RID do índice já não aponta para a geração correta? [Falha de faixa](ia/frente4/falha_limite_none_antes.txt) · [Correção da integração](ia/frente4/integracao_main/origem_indice_depois.txt)
- **5 · Nested-loop e sort-merge.** Se exclusões deixarem páginas quase vazias, contar registros garante o limite de páginas do lote? Quanto custa reservar uma página de escrita na formação das corridas? [Reprodutor antes da correção](ia/frente5/casos_falhos/antes_v1.txt) · [Medições](../results/auditoria_juncoes.csv)
- **6 · PHJ e bancada.** Antes de codificar, como o operador deve materializar partições usando o contrato comum do buffer? Como conferimos o pico do build, a limpeza dos temporários e as multiplicidades das junções? [Pedido original de planejamento](ia/frente6/prompt_planejamento_original.txt) · [Revisão e testes](ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md)

## 2. Evidências e revisão das seis frentes

| Frente | Prompts e código inicial | Problema confirmado, correção e evidência |
|---|---|---|
| 1 · Buffer e heap | [bruto](ia/frente1/codigo_bruto_v1/) | Inserções buscavam vagas com scans repetidos. Foi usada uma lista persistente de páginas com vaga. Também se passou a abrir espaço no pool antes de reservar um bloco ou ler do arquivo. Na carga de 3.968 registros, as leituras passaram de 239.440 para 0. Na varredura fria, ficaram em 128 nas duas versões. [Revisão e medição](ia/frente1/REVISAO_E_POST_MORTEM_FRENTE1.md) |
| 2 · B+ primária | [Log](../arvore_b/prompts/frente2_prompts.md) · [bruto](../arvore_b/ia_bruto/bplustree.py) | Entrada inválida podia prender uma página e deixar registro fantasma. O código passou a validar antes de alterar páginas e a liberar pins em contexto. Sondas também encontraram ocupação abaixo do mínimo no bulk load e falta de reuso dos blocos livres. No estresse com entradas inválidas, a versão bruta parou de trabalhar após saturar o pool e a refatorada terminou com zero pins pendentes. [Antes/depois](../arvore_b/review/ANTES_DEPOIS_FASE3.md) · [estresse](../arvore_b/review/RESULTADOS_FASE4.md) |
| 3 · Hash externo | [Prompt](ia/prompt.txt) · [bruto](ia/core_v1.py) · [init original](ia/init_v1.py) | Os seis testes iniciais passaram, incluindo busca e exclusão em overflow e 3.968 inserções com comparação SQLite. A falha observada na primeira execução era a captura de stderr pelo PowerShell. O runner passou a preservar a saída e o código real. A integração posterior acrescentou uso do buffer real e leitura por RID. [Teste inicial](ia/testes_primeira_execucao.txt) · [teste final](ia/testes_final.txt) · [integração](ia/integracao_frente3_integrados.txt) |
| 4 · B+ secundária e seleções | [Prompt](ia/frente4/prompt.txt) · [bruto e manifestos](ia/frente4/codigo_bruto_v1/) | A API aceitava `None` como limite e devolvia todos os registros. O mesmo reprodutor verificou a rejeição explícita após validar chave e operador antes de percorrer a árvore. A revisão registra outras falhas da primeira suíte e o estresse. [Antes](ia/frente4/falha_limite_none_antes.txt) · [depois](ia/frente4/falha_limite_none_depois.txt) · [revisão](ia/frente4/REVISAO.md) |
| 5 · Duas junções | [Prompt](ia/frente5/prompt.txt) · [bruto](ia/frente5/codigo_bruto_v1/) | O nested-loop contava registros em vez de páginas de lote. O sort-merge fazia merge desnecessário e usava heap como arquivo de corrida. Na revisão, o mesmo reprodutor passou de cinco falhas para zero. No grande–grande em heap, a revisão histórica baixou a E/S de 1.298 para 832. A auditoria final reservou uma página de escrita e mediu 874 na matriz histórica consolidada. [Revisão](ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md) · [medições históricas](../results/auditoria_juncoes.csv) |
| 6 · PHJ e bancada | [Registro consolidado](ia/frente6/PROMPTS.md) · [referência do bruto versionado](ia/frente6/codigo_bruto_v1/README.md) | O relato da frente descreve empate entre partições de 70 e 65 registros e a adoção de desempate por registros. O primeiro commit preservado já contém essa correção; não há, nesse material, o código anterior nem sua saída falha. A revisão acrescentou `max_build_records`, protegeu o workspace contra reentrância e corrigiu o acúmulo de nomes de temporários em mapas de contadores. [Revisão e resultados](ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md) |

## 3. Validação, estresse e correções da integração

As suítes isoladas cobriram overflow, negativos, chaves repetidas, ocupação mínima, splits, fusões, dirty e iteração lazy. A integração com arquivos reais verificou persistência, buffer frio, expulsão e a soma dos contadores. O estresse usou skew, pools pequenos, invalidade de entrada, remoção/reinserção e temporários. SQLite foi usado para conferência de tuplas nos testes e de contagem e checksum nas campanhas. [Notas da integração](ia/integracao_frente3_notas.txt) · [Validação final](ia/validacao_entrega.txt)

Na B+ primária, rodar o verificador de invariantes dentro da medição contaminou o cache e chegou a inflar leituras. Separar as rodadas de validação e medição tornou o resultado interpretável. Na integração, a expectativa de que todos os operadores reportariam apenas `scan` falhou no sort-merge, que também precisava ordenar no cenário testado. Um teste esperava ainda um único índice por configuração. Ambas as asserções foram atualizadas para o contrato observado. Na auditoria, a reserva adicional de uma página de escrita exigiu recalcular as corridas e atualizar as expectativas de custo. [Estresse B+](../arvore_b/review/RESULTADOS_FASE4.md) · [Falhas intermediárias](ia/integracao_frente3_suite_completa_primeira_execucao.txt) · [Notas da auditoria](ia/auditoria_notas.txt)

O fechamento anterior ao merge registrou 155 testes, 1.680 seleções e 1.080 junções. Esses números são históricos e seus logs não foram alterados; a revalidação da integração está na seção 5. A repetição de 324 cenários de execução com clustering reproduziu todos os campos da matriz, com variação apenas no relógio. Onde o material histórico não permite uma comparação direta de desempenho, a evidência fica restrita à correção ou à reprodução do caso observado. [Suíte histórica](ia/auditoria_testes.txt) · [Seleções](../results/auditoria_selecoes_completa.csv) · [Junções](../results/auditoria_juncoes.csv) · [Comparação do clustering](ia/auditoria_juncoes_comparacao.txt)

## 4. Análise crítica e conclusão

A IA acelerou a primeira implementação e a criação de baterias, mas propostas aparentemente corretas em entradas válidas revelaram problemas em exceções, páginas parciais, custo externo e metadados. A execução de sondas, o julgamento da equivalência dos experimentos e a revisão das conclusões exigiram conferência em código e em dados. O histórico também contém falhas de teste e de instrumentação. Preservar esses casos ajuda a explicar por que um resultado funcional correto pode coexistir com custo incorreto ou violação de contrato.

A principal lição é que uma resposta plausível da IA precisa ser confrontada com o contrato físico do projeto. Contar registros no lugar de páginas, ignorar uma exceção entre pin e unpin ou interpretar o codec errado pode produzir uma implementação convincente e, ainda assim, inválida. O trabalho de revisão está em explicar o defeito, manter o caso que o revela e mostrar o efeito da correção. Quando o registro não comprova uma falha ou uma autoria, este relatório declara o limite em vez de completar a história.

Os registros sustentam a atribuição por frente quando documentam pedidos, decisões ou resultados. A autoria de um commit, isoladamente, identifica seu registro no Git. O [post-mortem do grupo](../POST_MORTEM.md) reúne as correções e suas evidências.

Sobre a base publicada `193d832`, o fechamento reproduziu uma leitura em cada pool ao vincular um índice secundário ao heap de outro pool, tanto na B+ quanto no hash. Medir apenas o pool do índice omitiria a leitura do heap. Os construtores passaram a rejeitar essa configuração. Com as correções técnicas ainda locais e sem commit, `python -m unittest discover` aprovou 171 testes, incluindo as duas regressões. As campanhas completas pertencem à revalidação anterior, que já usava um pool compartilhado. [Testes de regressão](../tests/test_secondary_scenarios.py)

## 5. O que mudou após a consolidação

A frente 4 passou a trabalhar com a B+ primária real, convertendo corretamente seu codec e identificando RIDs obsoletos pela geração persistente e pelo arquivo de origem. A consolidação preservou essas mudanças. Em seguida, o commit `32046ef` corrigiu incompatibilidades entre as frentes: atribuição a uma propriedade de acesso sem setter, campo opcional do hash no catálogo, montagem de índices secundários sobre os primários e desempacotamento do novo retorno de quatro elementos.

Esses problemas de integração podiam aparecer mesmo quando cada parte passava em sua bateria isolada. A revalidação anterior executou a suíte e as campanhas em sequência. Seu log registra 168 testes aprovados, incluindo 2.560 operações de manutenção em oito sementes e cenários de persistência, invariantes e comparação com SQLite. O manifesto vincula essa execução ao código utilizado.

<!-- VALIDACAO_ATUAL -->
A revalidação anterior da integração registrou **168 testes aprovados**, **1.440 medições de seleção**, **1.080 medições de junção**, **128 linhas de ocupação por arquivo/fase** e **20 casos de manutenção em 60 estados**. Todas as etapas terminaram com código de saída zero. As campanhas conferiram os resultados com SQLite, além de contadores e pins. Os cenários de junção também verificaram a limpeza de temporários e o limite lógico de build.

[Saída completa da suíte](../results/pos_merge_2026_12_01/suite_execucao.txt) · [Seleções](../results/pos_merge_2026_12_01/selecoes_execucao.txt) · [Junções](../results/pos_merge_2026_12_01/juncoes_execucao.txt) · [Manutenção](../results/pos_merge_2026_12_01/manutencao_execucao.txt) · [Manifesto](../results/pos_merge_2026_12_01/manifesto.json).

Para repetir, use `python tests/revalidar_pos_merge.py --saida results/nova_revalidacao`. O destino deve ser novo. Essa validação do código integrado não reexecuta todas as versões brutas históricas: os resultados de antes/depois das seis frentes continuam associados às suas próprias cargas e logs.
<!-- FIM_VALIDACAO_ATUAL -->

Os manifestos antigos continuam como registros de suas versões. Um hash antigo do código ativo pode deixar de conferir após uma integração legítima; isso não autoriza alterar o manifesto para fazê-lo parecer atual. O novo fechamento tem manifesto próprio. Diferenças de CRLF e LF são tratadas explicitamente na conferência de conteúdo, sem reescrever as versões brutas.

## 6. Prompts-chave e limites de proveniência

| Frente | O que está preservado | Limitação que deve acompanhar a leitura |
|---|---|---|
| 1 | Código bruto da primeira versão, com hash, e os resultados antes e depois da revisão | Os pedidos feitos à IA não são reproduzidos neste relatório; a condução do trabalho está resumida na seção seguinte. |
| 2 | Log ordenado com prompts apresentados como transcrições e respostas resumidas | A classificação segue o documento da frente; não houve acesso independente à conversa original. |
| 3 | Pedido de implementação, critérios de teste e preservação da primeira versão | O arquivo comprova esse pedido, não necessariamente todas as interações posteriores. |
| 4 | Prompt inicial, bruto com hashes, prompts e reprodutores das etapas de integração | Os registros distinguem simulados históricos de módulos reais. |
| 5 | Pedidos e decisões com cortes explícitos | Os `[...]` foram mantidos; o texto ausente não foi reconstruído. |
| 6 | Prompt de planejamento recuperado da conversa original e registro consolidado das etapas seguintes | Só o planejamento foi recuperado literalmente; os demais itens continuam sendo resumos. O bruto é o primeiro estado versionado identificado, sem prova independente de que antecede toda edição. |

O prompt da frente 6 foi recuperado da conversa `6afce8a9-3958-83e9-875f-d7429444c857`, intitulada “Planejar Partition Hash Join”, mensagem `c59b0e4f-0a1a-4f2f-ae43-f6427633ef71`. A transcrição integral está em [prompt original](ia/frente6/prompt_planejamento_original.txt). O pedido coletivo que deu origem ao plano continua indeterminado. A atualização documental atual também tem seu pedido preservado em [registro desta revisão](ia/revisao_pos_merge/pedidos.txt).

### Trechos literais dos pedidos preservados

Frente 1: o trabalho foi conduzido com a IA em etapas curtas, partindo do plano do grupo: escolha da frente, primeira versão do arquivo em blocos, do buffer e do heap, revisão do código bruto com medições, refatoração, testes de integração com o hash, experimento LRU × FIFO e redação da documentação. A integrante definiu o escopo e aprovou cada etapa. O código bruto e os resultados antes e depois estão preservados; os pedidos não são reproduzidos aqui.

Frente 2: “Faça um prompt para eu enviar para você de forma otimizada para eu resolver esse trabalho:”. Fonte: [log da frente 2](../arvore_b/prompts/frente2_prompts.md). O log completo registra o encadeamento das fases; esta frase é apenas um recorte.

Frente 3: “Antes de refatorar, preserve este prompt e uma cópia exata da primeira versão do código para o relatório de IA.” Fonte: [prompt da frente 3](ia/prompt.txt).

Frente 4: “Guarde a evidência para o relatório de IA. Salve este prompt e uma cópia exata da primeira versão do código antes da revisão, em uma pasta própria dentro de docs/ia/.” Fonte: [prompt da frente 4](ia/frente4/prompt.txt).

Frente 5: “Então, realmente, agora dá uma olhada em tudo com calma,”. O recorte literal começa depois de uma omissão já presente no arquivo. Fonte: [prompt da frente 5](ia/frente5/prompt.txt).

Frente 6: “Não presuma que métodos como `scan_pages()`, `flush()` ou `get_stats()` existem. Verifique suas assinaturas reais.” Fonte: [planejamento recuperado](ia/frente6/prompt_planejamento_original.txt).

## 7. Code review com fragmentos brutos

Os fragmentos a seguir mostram o que foi efetivamente preservado antes da revisão de cada frente, ou no primeiro commit disponível quando essa é a única origem comprovada. Não foram reescritos para ilustrar um erro. As explicações e os recortes desta seção foram organizados com auxílio de IA nesta revisão documental.

<!-- FRAGMENTOS_BRUTOS -->
### Frente 1: procurar vaga a cada inserção

Fonte: [docs/ia/frente1/codigo_bruto_v1/heap.py](ia/frente1/codigo_bruto_v1/heap.py), linhas 53 a 60. SHA-256 (LF): `46847ba6e40cbedd098faa0a6ac8c3b473bd29f47bbfddc979a6c37d72216b57`.

```python
        for blk in range(1, b.fm.nblocks(self.arquivo)):
            page = b.pin(self.arquivo, blk)
            try:
                for s in range(SLOTS):
                    if not page[MARKS + s]:
                        self._put(page, s, raw)
                        b.unpin(self.arquivo, blk, dirty=True)
                        return RID(blk, s)
```

Esse laço começa no primeiro bloco para cada inserção. Com o arquivo crescendo, a busca pode visitar muitas páginas já cheias; a carga acumulada tende ao comportamento quadrático em número de páginas. A lista persistente de páginas com vaga elimina essa procura na versão revisada. A medição de 239.440 para 0 leituras se refere à carga descrita na seção 8, não a qualquer operação do heap.

### Frente 2: escrita sem validar todo o domínio

Fonte: [arvore_b/ia_bruto/bplustree.py](../arvore_b/ia_bruto/bplustree.py), linhas 408 a 413. SHA-256 (LF): `062665ead2a2aba6f660bda113644b07045a7741e7fae769b29003a88f475283`.

```python
        recs.insert(pos, rec)
        self.n_records += 1
        if len(recs) <= self.leaf_cap:
            self._write_leaf(page, recs, nxt)
            self.buffer.unpin(self.path, leaf, dirty=True)
            return
```

O contador e a lista local mudam antes da serialização, e a liberação do pin ocorre depois da escrita. Uma falha de serialização nesse ponto pode impedir o unpin e deixar metadados inconsistentes. A revisão passou a validar tipo e faixa antes de alterar páginas e a usar contexto que libera o pin mesmo em exceções. O caso de estresse com entradas inválidas é a evidência; este recorte isolado não substitui a leitura do método inteiro.

### Frente 3: percorrer a cadeia de overflow

Fonte: [docs/ia/core_v1.py](ia/core_v1.py), linhas 92 a 97. SHA-256 (LF): `01e8b3a4417a750c44f2f916380298ae97c733f491d20f0a7801b7d1d674f017`.

```python
    def _chain(self, key):
        block = self.bucket(key)
        while block:
            nxt, rows = self._read(block)
            yield block, rows
            block = nxt
```

O bruto já percorre o próximo bloco até o fim da cadeia. Busca e remoção em overflow foram exercitadas nos seis testes iniciais. Aqui a revisão confirma um comportamento correto, sem inventar um defeito inicial para produzir uma comparação favorável. A integração posterior testa o contrato com buffer e arquivos reais.

### Frente 4: None contorna a validação

Fonte: [docs/ia/frente4/codigo_bruto_v1/indice_bmais/core.py](ia/frente4/codigo_bruto_v1/indice_bmais/core.py), linhas 362 a 369. SHA-256 (LF): `ac58b0c07bd829941b44d65c78b3b362028cbc984594a61aea96a96f2a830645`.

```python
    def _entries(self, limite=None, operador=None):
        if limite is not None:
            check_key(limite)
            if operador not in OPS:
                raise ValueError('operador deve ser <, <=, > ou >=')
        block = self.first_leaf
        if limite is not None and operador in ('>', '>='):
            block, _, _ = self._descend(limite)
```

Quando limite era None, a validação era pulada e o percurso podia devolver todos os registros. O reprodutor preservado registra duas falhas de ValueError não lançado. A versão atual exige limite e operador, valida a chave e rejeita None. O mesmo reprodutor passou; os logs antes e depois estão vinculados na seção 2.

### Frente 5: confundir registros com páginas

Fonte: [docs/ia/frente5/codigo_bruto_v1/juncoes/nested_loop.py](ia/frente5/codigo_bruto_v1/juncoes/nested_loop.py), linhas 42 a 49. SHA-256 (LF): `0b828b2b0b2126b2b74644fd67690e39057589fcec28bce9d62a4fa6f80aaf76`.

```python
        limite = (self.M - 2) * REGISTROS_POR_PAGINA

        lote = []
        for page in ext.scan_pages():
            lote.extend(page)
            if len(lote) >= limite:
                yield from self._processa_lote(lote, inn, k_ext, k_inn, externa_esq)
                lote = []
```

O limite assume páginas cheias. Depois de exclusões, juntar poucos registros pode exigir guardar referências de muitas páginas, excedendo a área reservada. A revisão conta páginas do lote e usa max_paginas_lote para verificar o orçamento. Os casos também avaliam corridas desnecessárias, temporários e custo teórico; cinco falhas passaram a zero no mesmo reprodutor.

### Frente 6: primeiro estado preservado no Git

Fonte: [docs/ia/revisao_pos_merge/phj_primeiro_commit.py.txt](ia/revisao_pos_merge/phj_primeiro_commit.py.txt), linhas 322 a 324. SHA-256 (LF): `e2e968a3e9319cd0e38736deb2b8731be9f7a5cbc113af681686f4ec45afde1c`.

```python
    def _smaller(left, right):
        """Compara páginas e usa registros para desempatar a última página."""
        return left if (left.pages, left.records) <= (right.pages, right.records) else right
```

Este fragmento vem do commit 4b70881, blob 7dc3615a4e94707e8615f2931e852f5d446628c5, e já contém o desempate por registros. O relato da frente descreve uma política anterior que escolhia 70 em vez de 65 registros quando as partições empatavam em páginas. Essa versão anterior e sua saída falha não estão preservadas neste commit. Portanto, o trecho comprova a solução versionada, mas não serve como código bruto defeituoso nem como evidência executável de antes/depois desse caso. Essa lacuna permanece explícita.
<!-- FIM_FRAGMENTOS_BRUTOS -->

## 8. Testes de estresse, ganhos e limites

As fontes completas e os comandos de reprodução estão na tabela da seção 2. O arquivo [POST_MORTEM.md](../POST_MORTEM.md) reúne as lições do grupo na raiz, como exige o enunciado. Os testes não demonstram ausência de todo vazamento de memória, acesso inválido ou defeito possível; demonstram o comportamento observado nos casos registrados.

| Frente | Evidência observada | O que ela permite concluir |
|---|---|---|
| 1 | Carga de 3.968 registros: 239.440 leituras no bruto e 0 na versão com lista de vagas; scan frio: 128 em ambas | A lista elimina a procura repetida de vagas nessa carga. Zero leituras não significa zero escritas nem custo total nulo. |
| 2 | Entradas inválidas saturavam o pool no bruto; a refatorada concluiu sem pins presos. Na manutenção E1, espaço caiu de 755 para 202 blocos e leituras subiram de 9.845 para 9.954 | A correção melhora integridade e espaço; não melhora todas as métricas. O review separa verificações de invariantes da janela de medição para evitar aquecer o cache. |
| 3 | Seis testes iniciais passaram; estresse de 3.968 inserções, overflow e SQLite preservado | Há evidência de correção nos casos exercitados. Não há defeito funcional inicial confirmado que sustente uma comparação de ganho; a falha de captura do PowerShell não era um erro do hash. |
| 4 | O reprodutor de limite None tinha duas falhas e passou após a validação; estresse inclui 11 mil chaves, 5 mil operações intercaladas e 2.560 manutenções integradas | A validação rejeita a entrada inválida; os demais testes exercitam divisão, fusão, reuso, persistência e RIDs obsoletos. São baterias distintas, não um único ensaio de desempenho. |
| 5 | Mesmo reprodutor: cinco falhas antes e zero depois; E/S histórica grande-grande de 1.298 para 832, revista para 874 com a reserva correta de escrita | Corrigir o orçamento pode aumentar uma medição anterior. O ganho de uma versão não deve ser comparado sem informar o orçamento que ela usou. |
| 6 | O relato de revisão descreve o caso de 70/65 registros; o primeiro commit já contém o desempate. Logs posteriores cobrem limite de build e cleanup | Há evidência da solução e dos testes posteriores. Falta o registro executável anterior ao desempate; não se pode apresentar esse caso como uma comparação antes/depois integralmente preservada. |
