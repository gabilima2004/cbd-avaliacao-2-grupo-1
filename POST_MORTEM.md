# Revisão e evidências de IA

## Frente 3 — hash externo

Prompt integral em `docs/ia/prompt.txt`. Código bruto preservado em `docs/ia/core_v1.py` e `init_v1.py` antes da primeira execução e de qualquer refatoração. SHA-256 de `core_v1.py`: `01E8B3A4417A750C44F2F916380298AE97C733F491D20F0A7801B7D1D674F017`. A implementação atual é idêntica à versão inicial; não houve refatoração nem defeito funcional observado nesta bateria. Não se apresenta melhoria fictícia sobre uma versão deliberadamente defeituosa.

A revisão conferiu: busca e remoção percorrem a cadeia completa; unicidade considera overflow; slots removidos são reutilizados; leituras e escritas passam pelo buffer; `finally` libera pins; dirty acompanha escrita; um gerador suspenso não retém pin; layout cabe exatamente em 4096 bytes; configuração é armazenada no cabeçalho e recuperada na reabertura.

Os testes preservados em `tests/test_hash.py` cobrem, em ordem: chave única com overflow e ausente no mesmo bucket; valores repetidos em três blocos e exclusão em overflow; índice secundário com heap simulado; reabertura lógica/negativos/scan/faixa; estresse de 3.968 registros e 234 exclusões comparado ao SQLite; entradas inválidas e liberação de página durante iteração parcial. O simulado rejeita dirty omitido, pin duplo e unpin sem pin e a bateria exige no máximo uma página fixada simultaneamente.

A primeira execução passou os seis testes, mas o PowerShell tratou o stderr normal do unittest como `NativeCommandError` no pipeline com Tee-Object. A evidência original está em `docs/ia/testes_primeira_execucao.txt`. Isso foi um problema de captura, não falha do hash: o runner `tests/run.py` reúne stdout/stderr via subprocess, salva UTF-8 e propaga o código real. A execução final está em `docs/ia/testes_final.txt`, com `EXIT_CODE=0`. Não existe evidência antes/depois de correção funcional porque nenhum defeito funcional foi encontrado; estes testes não provam ausência de defeitos.

Limitações revisadas: o formato do registro e o adaptador de alocação são provisórios; índice secundário depende de manutenção explícita; páginas vazias não são desalocadas; módulo simples sofre com skew; cadeias longas aumentam custo de inserção (inclusive no hash não único). O simulado não verifica persistência real, substituição LRU/FIFO ou contadores de disco. As validações de integração estão listadas no README. A autoria e a análise final devem ser completadas pelo integrante após executar a bancada real e compreender os testes.

## Frente 5 — Nested-loop em blocos e sort-merge

As evidências, o código bruto da IA (`docs/ia/frente5/codigo_bruto_v1/`, com
SHA-256), o code review, as correções, os testes antes e depois e as limitações
da frente 5 estão em `docs/ia/frente5/REVISAO_E_POST_MORTEM_FRENTE5.md`. O
prompt está em `docs/ia/frente5/prompt.txt`.

## Frente 6 — Partition Hash Join e bancada

As evidências, referências do código bruto, problemas encontrados, correções,
testes e limitações da frente 6 estão documentados em
`docs/ia/frente6/REVISAO_E_POST_MORTEM_FRENTE6.md`. Os prompts consolidados
estão em `docs/ia/frente6/PROMPTS.md`, e o primeiro código versionado é
identificado de forma imutável em `docs/ia/frente6/codigo_bruto_v1/README.md`.
