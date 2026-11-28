# Evidências de IA da frente 6

Esta pasta reúne as evidências do desenvolvimento do Partition Hash Join e da
bancada inicial sob responsabilidade da frente 6.

## Conteúdo

- `PROMPTS.md`: sequência dos pedidos feitos à IA e objetivos de cada etapa;
- `codigo_bruto_v1/README.md`: referências imutáveis para o primeiro código;
- `REVISAO_E_POST_MORTEM_FRENTE6.md`: revisão crítica e decisões tomadas;
- `testes_finais.txt`: saída reproduzível da suíte completa;
- `bancada_10_repeticoes.csv`: campanha ampliada, gerada pela bancada;
- `bancada_resumo.csv`: consolidação estatística por configuração.
- `testes_campanha_integrada.txt`: saída da suíte completa após a campanha
  integrada (103 testes, `OK`).

Os resultados e gráficos também ficam em `results/`, enquanto a documentação
de uso está em `docs/PARTITION_HASH_JOIN.md` e
`docs/BANCADA_EXPERIMENTAL.md`.

Os resultados atuais da Frente 6 estão em
`results/phj_campanha_integrada.csv` (bruto),
`results/phj_campanha_integrada_resumo.csv` (estatística),
`results/phj_campanha_integrada_configs.json` (parâmetros) e
`results/charts/phj_integrado/` (gráficos SVG). O relatório técnico atualizado
é `docs/RESULTADOS_PARTITION_HASH_JOIN.md`. Os arquivos anteriores de dez
repetições foram preservados como evidência histórica.
