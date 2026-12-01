# Campanha PHJ: organizações e acessos disponíveis

Comando: `python -m bancada.campaign` (raiz do repositório).
Arquivos: `results/phj_campanha_integrada.csv`, `results/phj_campanha_integrada_resumo.csv`, `results\phj_campanha_integrada_configs.json`.

Parâmetros: 248 × 248, 248 × 3.968 e 3.968 × 3.968; seed 42; Buffer Pool 32; memória de trabalho 16; LRU e FIFO.
Cobertura: 11 layouts/acessos × 3 tamanhos × 2 políticas = 66 configurações; 198 execuções; 198 comparações de multiconjuntos com SQLite, fora do cronômetro.
Validação: 198 execuções válidas; 20 configurações com CV acima de 5% ou menos de três válidas.

A carga e o oráculo SQLite ocorrem fora da medição. Cada medição reinicia o Buffer Pool e os contadores, consome o gerador e faz flush. O PHJ varre as fontes mesmo quando há acesso primário ou secundário. O custo estimado 3 × (páginas de dados R + S) é uma referência base; a E/S medida inclui temporários e overhead.

## Cobertura executada

| R | S | Índice secundário de R | Acesso |
|---|---|---|---|
| heap | heap | none | full_scan |
| bplus | heap | none | full_scan |
| bplus | bplus | none | full_scan |
| heap | hash | none | full_scan |
| bplus | hash | none | full_scan |
| heap | bplus | none | full_scan |
| hash | heap | none | full_scan |
| hash | bplus | none | full_scan |
| hash | hash | none | full_scan |
| heap | bplus | hash_unique | primary_secondary |
| heap | hash | hash_unique | primary_secondary |

## Configurações acima de 5% de CV

| R | S | Índices disponíveis | Tamanho | Política | CV % | Válidas |
|---|---|---|---|---|---:|---:|
| bplus | heap | bplus_primary; heap_scan | 248 × 248 | FIFO | 9.39 | 3/3 |
| hash | heap | hash_primary; heap_scan | 248 × 248 | FIFO | 16.43 | 3/3 |
| heap | bplus | heap_scan; bplus_primary | 248 × 248 | FIFO | 12.16 | 3/3 |
| heap | heap | heap_scan; heap_scan | 248 × 248 | FIFO | 14.47 | 3/3 |
| hash | hash | hash_primary; hash_primary | 248 × 248 | LRU | 20.69 | 3/3 |
| hash | heap | hash_primary; heap_scan | 248 × 248 | LRU | 13.82 | 3/3 |
| heap | bplus | heap_scan; bplus_primary | 248 × 248 | LRU | 15.43 | 3/3 |
| heap | hash | heap_scan; hash_primary | 248 × 248 | LRU | 6.36 | 3/3 |
| heap | bplus | heap_scan+hash_secondary_unique; bplus_primary | 248 × 248 | LRU | 12.55 | 3/3 |
| heap | hash | heap_scan+hash_secondary_unique; hash_primary | 248 × 248 | LRU | 6.39 | 3/3 |
| hash | bplus | hash_primary; bplus_primary | 248 × 3968 | FIFO | 5.52 | 3/3 |
| heap | hash | heap_scan+hash_secondary_unique; hash_primary | 248 × 3968 | FIFO | 14.97 | 3/3 |
| hash | heap | hash_primary; heap_scan | 248 × 3968 | LRU | 7.24 | 3/3 |
| heap | hash | heap_scan+hash_secondary_unique; hash_primary | 248 × 3968 | LRU | 12.80 | 3/3 |
| bplus | heap | bplus_primary; heap_scan | 3968 × 3968 | FIFO | 24.09 | 3/3 |
| heap | bplus | heap_scan+hash_secondary_unique; bplus_primary | 3968 × 3968 | FIFO | 54.14 | 3/3 |
| bplus | bplus | bplus_primary; bplus_primary | 3968 × 3968 | LRU | 7.41 | 3/3 |
| bplus | heap | bplus_primary; heap_scan | 3968 × 3968 | LRU | 28.78 | 3/3 |
| hash | heap | hash_primary; heap_scan | 3968 × 3968 | LRU | 15.33 | 3/3 |
| heap | bplus | heap_scan+hash_secondary_unique; bplus_primary | 3968 × 3968 | LRU | 7.35 | 3/3 |

## Pendências de integração

| Combinação | Componente necessário |
|---|---|
| bplus-heap + B+ secundária em Inscrição | B+ secundária NOT UNIQUE com uma chave por folha e lista de RIDs |
| hash-heap + B+ secundária em Inscrição | B+ secundária NOT UNIQUE e confirmação de clustering |
| heap-heap com secundários em ambos | B+ secundária NOT UNIQUE de Inscrição; Hash UNIQUE de Aluno já disponível |
| B+/Hash com índice secundário clustering | índice B+ secundário e confirmação da semântica de clustering |
| Block Nested Loop e Sort-Merge | entrega dos algoritmos e adaptadores pelo outro integrante |

Resultados brutos e CV de todas as configurações estão nos CSVs.
