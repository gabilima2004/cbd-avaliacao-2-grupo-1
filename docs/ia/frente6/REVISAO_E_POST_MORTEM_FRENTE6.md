# Revisão e post-mortem da frente 6

## Escopo

A frente 6 implementou o Partition Hash Join, sua validação e a preparação
inicial da bancada. O algoritmo usa Heap File e Buffer Pool reais, materializa
partições temporárias e produz a saída por um gerador.

## Evolução observada

### Escolha do lado de build

A primeira política comparava apenas o número de páginas. Um teste de skew usou
partições de 70 e 65 registros, ambas com três páginas, e mostrou que o lado de
70 registros era escolhido por empate. O resultado continuava correto, mas a
escolha contrariava a intenção de usar o menor lado.

A correção passou a comparar `(páginas, registros)`, escolhendo 65 registros no
empate. O teste permaneceu exigindo o menor build, sem ser enfraquecido.

### Observabilidade da memória

O limite `(B - 2) × 31` existia no fluxo, mas não havia uma métrica direta para
prová-lo. Foi adicionada `max_build_records`, atualizada no build normal e no
fallback. Os testes passaram a verificar explicitamente o pico lógico.

### Reentrância

A revisão identificou que dois geradores iniciados sobre a mesma instância
poderiam disputar o workspace interno. A instância agora rejeita uma segunda
execução ativa e libera o estado no `finally`.

### Temporários e métricas

Foi necessário adicionar expulsão seletiva de frames e remoção segura de
arquivos temporários. A primeira solução preservava cada nome removido nos mapas
do FileManager, o que faria esses mapas crescerem em campanhas longas. A versão
revisada agrega os contadores por tipo e remove os nomes aposentados.

### Cleanup do consumidor

A bancada fecha explicitamente o gerador mesmo se o cálculo do resumo da saída
falhar. Isso evita temporários e pins presos em adaptadores futuros.

## Validação

A bateria cobre correção como multiconjunto, SQLite, duplicatas, `NULL`, chaves
negativas, colisões, relações vazias, buffer mínimo, LRU, FIFO, skew,
reparticionamento, fallback, exceções, múltiplas execuções, métricas e cleanup.

A suíte final deve ser reproduzida com:

```powershell
python -W error::ResourceWarning -m unittest discover -s tests -v
```

## Bancada

A primeira campanha oficial executou 18 combinações e validou todas as saídas.
A E/S foi idêntica entre repetições equivalentes. O tempo de relógio, entretanto,
variou mais que 5%, mostrando que três repetições curtas não bastam para uma
conclusão temporal.

Em vez de ocultar essa variação, foi implementado um analisador que calcula
média, desvio padrão, coeficiente de variação, amplitude relativa, consistência
de E/S e diferença entre custo teórico e medido.

## Custo teórico

A referência base registrada é:

```text
3 × (blocos de R + blocos de S)
```

Ela não inclui cabeçalhos dos Heap Files temporários, atualizações de metadados,
expulsões dirty nem reparticionamento. Essas diferenças devem ser explicadas no
relatório, não tratadas automaticamente como defeito.

## Limitações assumidas

- memória limitada no modelo lógico de páginas, não no RSS do Python;
- ausência de transações, concorrência e recuperação de falha;
- saída consumida e resumida, mas não materializada;
- sem `fsync` e sem limpeza do cache do sistema operacional;
- PHJ usa scan mesmo quando outro acesso estiver disponível;
- integração com Block Nested Loop e Sort-Merge depende das implementações dos
  demais integrantes.

## Conclusão

O núcleo do PHJ está funcionalmente pronto. Os principais ganhos da revisão
foram tornar explícitos o limite de memória, o ciclo de vida dos temporários e a
reprodutibilidade da bancada. A etapa restante do grupo é conectar os outros
joins ao contrato comum e executar a matriz comparativa completa.

## Atualização: campanha integrada da Frente 6 (28/11/2026)

Esta seção substitui as conclusões quantitativas da campanha inicial acima.
Fonte: `results/phj_campanha_integrada.csv`,
`results/phj_campanha_integrada_resumo.csv`,
`results/phj_campanha_integrada_configs.json` e
`docs/RESULTADOS_PARTITION_HASH_JOIN.md`. Os 198 resultados cobrem 11
layouts/acessos, três pares de tamanhos, duas políticas e três repetições.
Houve 198 comparações por multiconjunto das seis colunas contra SQLite antes
da medição e 198 linhas `ok`; as 66 configurações tiveram E/S constante entre
as repetições, sem pins ou temporários remanescentes.

### O que a campanha revelou sobre o modelo de custo

O adaptador PHJ registra `3 × (páginas de dados R + S)` como custo **base**,
independentemente da organização. Em Heap × Heap com 248 × 248, a estimativa
foi 48 e a E/S medida 50. Para 248 × 3.968, a estimativa foi 408 e as
medições 410 (LRU) e 424 (FIFO); o último caso teve 143 leituras e 145
escritas temporárias, contra 136/138 em LRU. Em 3.968 × 3.968, a estimativa
foi 768, mas a E/S foi 1.264 (LRU) e 1.200 (FIFO), com uma repartição em
cada execução. O fallback não foi acionado em nenhuma das 198 medições:
o ramo continua coberto por testes específicos, não por esta campanha.

O desvio positivo tem evidência de materialização e releitura dos Heap Files
temporários e, no caso maior, de reparticionamento. Cabeçalhos dos
temporários e gravações de metadados entram na medida, mas não na fórmula
base. Não é possível atribuir uma parcela numérica exata a cada causa apenas
com os contadores agregados atuais. Desvio negativo também ocorreu: no caso
Heap × Hash 248 × 3.968, estimativa 606 e medidas 477 (LRU) e 495 (FIFO),
com 4.490 e 4.481 acertos no buffer, respectivamente, em 4.829 requisições.
A fórmula base não modela retenção em cache e seus acessos físicos poupados.
As comparações de E/S são válidas para as organizações medidas e a política
de buffer usada; não permitem inferir a melhor organização para outras cargas.

### Variação temporal e decisões de revisão

Vinte dos 66 grupos excederam CV de 5% com três repetições válidas;
o maior CV foi 54,14%. Mantivemos todos no CSV, no mapa de CV e nas tabelas,
marcados como instáveis para comparação temporal. A E/S foi consistente, mas
não há base para ordenar tempos entre as políticas ou organizações quando a
variação é dessa magnitude. Para maior estabilidade serão necessárias mais
repetições e controle do ambiente; não se aplicou filtro para ocultar os
resultados instáveis. Não há `fsync` nem esvaziamento do cache do SO.

O contrato `JoinRequest → JoinExecution` mantém o operador separado da
bancada: o primeiro contém relações, chaves, Buffer Pool e orçamento de
páginas; o segundo contém o gerador de pares de bytes e a função de métricas
específicas. `measure_join()` inicia com buffer frio e contadores zerados,
mede criação/consumo/fechamento/flush e calcula o mesmo checksum de saída
para todos os adaptadores. Carga, índice, SQLite e escrita do CSV ficam fora
do cronômetro. O PHJ varre as duas fontes; índices disponíveis são registrados
no CSV, mas não são descritos como caminho efetivo quando não são usados.

### Reproduzir as evidências

```powershell
python -m unittest discover -v *> docs/ia/frente6/testes_campanha_integrada.txt
python -m bancada.campaign
python -m bancada.campaign_report
```

A saída salva em `testes_campanha_integrada.txt` registra 103 testes `OK`.
O relatório técnico contém gráficos por tamanho, organização e política,
detalhes de E/S medida/estimada e as pendências.

### Checklist de conclusão e próximas integrações

- [x] PHJ, adaptador e cenário Heap/Árvore B+/Hash primários.
- [x] Hash secundário UNIQUE de Aluno disponível; recuperação por RID testada.
- [x] Três tamanhos, LRU/FIFO, três repetições válidas, validação SQLite,
  CSV bruto, resumo estatístico, gráficos e saída da suíte.
- [ ] B+ secundária NOT UNIQUE de Inscrição: necessária para secundário +
  secundário e para primário + secundário no sentido oposto.
- [ ] Implementação e confirmação de clustering para os demais caminhos
  secundários.
- [ ] Quando chegarem Block Nested Loop e Sort-Merge, conferir suas assinaturas
  reais e fornecer adaptadores `JoinRequest → JoinExecution` sem alterar os
  algoritmos dos colegas.
- [ ] Reutilizar a seed 42, os dados lógicos de Aluno/Inscrição, os mesmos
  três tamanhos, orçamento 16, Buffer Pool 32, LRU/FIFO, SQLite e política de
  checksum/flush; validar o multiconjunto e os temporários antes de executar
  uma nova campanha comparativa em CSVs separados.
