Os slides registram a revalidação anterior da integração, com 168 testes, 1.440 seleções e 1.080 junções. A validação histórica teve 155 testes. O fechamento posterior aprovou 171 testes com correções técnicas locais, sem commit, sobre a base publicada `193d832`. A variação de tempo atingiu pelo menos 5% em 285/360 configurações da revalidação e em 324/360 no painel histórico.

# Roteiro · Avaliação 2 de CBD · Grupo 1

**Duração sugerida:** 10–12 minutos, além das perguntas. Cada integrante apresenta dois slides. Preencham os nomes e DREs na capa do PowerPoint e exportem o PDF atualizado antes de entregar.

| Integrante | Slides | Tempo sugerido | Passagem |
|---|---|---:|---|
| 1 | 1–2 · Abertura e objetivo | 1min15 | “Para responder à pergunta, separamos a bancada em quatro camadas.” |
| 2 | 3–4 · Arquitetura e armazenamento | 1min45 | “Com essas estruturas disponíveis, escolhemos explicitamente como executar cada operação.” |
| 3 | 5–6 · Algoritmos e metodologia | 1min45 | “Com os dados e o buffer controlados, podemos comparar os caminhos.” |
| 4 | 7–8 · Resultados de seleção e junção | 2min | “Agora vamos olhar os casos em que a medição se afastou da estimativa.” |
| 5 | 9–10 · Custos e impacto da manutenção | 2min | “Além dos experimentos, revisamos as versões geradas com ajuda de IA.” |
| 6 | 11–12 · Revisão com IA e conclusões | 1min45 | “A configuração depende da carga, da ordem dos dados e do custo de manutenção.” |

## O que dizer em cada slide

1. **Capa.** Apresente o grupo. Diga que o trabalho avalia o custo em blocos de seleções e da junção entre Aluno e Inscrição.
2. **Objetivo.** Explique que a mesma consulta pode exigir quantidades diferentes de leituras e gravações conforme a organização física, o índice e o operador.
3. **Arquitetura.** Siga o diagrama de cima para baixo. A bancada configura, o monitor executa, o armazenamento oferece os caminhos e o Buffer Pool concentra o acesso aos blocos. O SQLite é uma referência externa à janela de medição.
4. **Organizações e índices.** Use a diferença principal de cada organização: heap para varredura, B+ para ordem e faixa, hash para igualdade. Diga que o clustering mantém uma cópia física agrupada pelo campo secundário. A cópia é reconstruída em lote e sua aceitação como interpretação do §4.2 deve ser confirmada com o professor.
5. **Algoritmos.** Explique o nested-loop como um lote de uma relação contra varreduras da outra. O sort-merge usa ordem física ou ordena primeiro. O partition hash divide os lados em partições e monta a estrutura de busca sobre a menor de cada par.
6. **Método.** Destaque os 248 ou 3.968 registros por relação, 32 páginas de buffer e até 16 de trabalho nas junções. A carga fica fora do intervalo medido. São três repetições por cenário, com buffer frio e contadores zerados. A campanha compara cardinalidade e checksum do multiconjunto com SQLite. Testes específicos comparam tuplas completas.
7. **Seleções.** Leia os números, pois os dois painéis têm escalas diferentes. No heap, a B+ secundária fez 29 leituras na faixa estreita e 1.606 na ampla, enquanto o scan ficou em 128 nas duas. Na busca pontual de DRE, o hash secundário fez duas leituras. Aplique a conclusão à distribuição e ao buffer medidos.
8. **Junções.** Nos heaps, nested-loop e sort-merge empataram em 16 transferências no caso pequeno–pequeno. No grande–grande, sort-merge custou 874, partition hash 1.264 e nested-loop 1.408. Com as duas B+ ordenadas pelo campo da junção, o sort-merge fez 256 transferências. Compare os valores pelas etiquetas, pois as escalas dos painéis são diferentes.
9. **Estimado e medido.** No grande–grande em heap, explique as 106 transferências extras do sort-merge: um merge parcial de 53 páginas, com leitura e gravação. O custo-base do PHJ não inclui todos os efeitos do reparticionamento e dos temporários. E/S foi estável, enquanto o tempo de relógio variou mais.
10. **Manutenção e ocupação.** A carga removeu um quarto e inseriu metade do volume inicial. O hash UNIQUE cresceu de 129 para 257 blocos, dos quais 128 eram overflow ao final. No exemplo com B+ primária, o clustering adicionou 161 blocos da cópia e 104 do índice secundário.
11. **Uso de IA.** Escolha um defeito para contar em detalhe. Por exemplo, a B+ primária aceitava uma inserção inválida que podia prender uma página e deixar um registro fantasma. A revisão validou a entrada antes de gravar e passou a liberar pins em contexto. Prompts, versão bruta e testes estão preservados.
12. **Conclusões.** Recomende hash para igualdade, B+ para faixas e sort-merge quando a ordem já existe. Considere nested-loop quando a externa pequena cabe em um lote. Mencione que a unidade é o bloco transferido no modelo da bancada, e que o clustering tem custo de espaço e reconstrução.

## Perguntas para ensaiar

- **Por que um índice pode ler mais que um scan?** Uma faixa ampla pode apontar para linhas espalhadas. Quando o buffer é pequeno para o conjunto de páginas de dados, o índice pode revisitar páginas já expulsas.
- **Por que o PHJ não ganhou neste caso?** O resultado depende da memória e da distribuição. A implementação escreve partições temporárias e pode repartir de novo quando o build excede o orçamento.
- **O que exatamente foi medido?** Leituras e gravações de blocos pelo gerenciador de arquivos, observadas pelo Buffer Pool. O modelo não mede seeks, cache do sistema operacional nem consumo total de RAM do Python.
- **Os números vieram de onde?** Dos três CSVs de auditoria, para configurações identificadas nos rodapés. Os detalhes das fórmulas e os casos completos estão no relatório técnico.

[Relatório técnico](../RELATORIO_TECNICO.md) · [Relatório de IA](../RELATORIO_IA.md) · [Checklist de postagem](../../output/CHECKLIST_AVA.md) · [Resultados](../../results/)
