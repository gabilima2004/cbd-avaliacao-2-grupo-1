# Checklist de entrega - Avaliação 2 de CBD

## Base documental

Este checklist segue as seções 7.2 e 7.3 do PDF `Avaliacao_2_v2_Indexacao_e_Processamento_de_Consultas (3).pdf`.

O enunciado informa prazo de entrega em **22 de novembro de 2026**. Na data de preparação deste pacote, **1º de dezembro de 2026**, esse prazo já passou. Verifique no AVA ou com o professor se houve prorrogação.

## Arquivos que um integrante deve postar no AVA

- `pdf/Relatorio_Tecnico_Grupo_1.pdf`
  - contém folha de rosto com os seis integrantes e DREs;
  - documenta arquitetura, escolhas físicas, metodologia, indicadores, resultados, custos estimados e medidos, conclusões e recomendações.
- `pdf/Relatorio_IA_Grupo_1.pdf`
  - contém folha de rosto com os seis integrantes e DREs;
  - resume prompts e versões brutas preservadas, code review, falhas reproduzidas, refatorações, testes e post-mortem;
  - possui links clicáveis para as evidências no commit `5ee38a5`.
- `slides/CBD_Avaliacao_2_Grupo_1.pptx`
  - apresentação editável com 12 slides e identificação completa do grupo.
- `slides/CBD_Avaliacao_2_Grupo_1.pdf`
  - cópia em PDF exportada da apresentação editável; use como alternativa ou complemento se o AVA aceitar PDF para os slides.
- Link do repositório do grupo, após resolver a pendência de branch descrita abaixo.

## Arquivo que cada um dos demais integrantes deve postar

- `pdf/Folha_de_Rosto_Grupo_1.pdf`

O enunciado determina que os demais integrantes postem pelo menos a folha de rosto. O aluno que não postar nada pode ter redução da nota, inclusive nota zero.

## Repositório exigido pela seção 7.2

O pacote contém duas cópias auxiliares:

- `repositorio/Repositorio_Grupo_1_commit_5ee38a5.zip`: snapshot completo da entrega consolidada, com código, scripts, resultados e `POST_MORTEM.md`;
- `repositorio/Repositorio_Grupo_1_historico.bundle`: backup Git clonável com o histórico e as referências existentes no repositório local.

Essas cópias não substituem automaticamente a postagem do link do repositório exigida no enunciado.

## Validações realizadas

- Os três PDFs de relatório foram renderizados e inspecionados página a página.
- A apresentação foi exportada pelo PowerPoint e as 12 páginas foram inspecionadas visualmente.
- O snapshot do commit `5ee38a5` executou `python -m unittest discover -s tests -p "test*.py" -v`: **118 testes executados, 118 aprovados**.
- O repositório também preserva um log histórico de validação mais amplo que registra **155 testes aprovados**. São execuções de escopos diferentes; os números não foram combinados.

## Pendências antes da postagem

1. **Resolver a divergência de branches.** A branch padrão `main` está no commit `c5b55d1`. Os relatórios consolidados e os slides com nomes e DREs estão na branch remota `frente-3-hash-externo`, commit `5ee38a5`. Faça revisão e merge para a branch que será entregue antes de enviar o link do repositório.
2. **Confirmar o prazo.** O prazo escrito no PDF é 22/11/2026 e já passou na data deste pacote.
3. **Confirmar a interpretação do índice clustering.** O relatório técnico identifica que a implementação usa uma segunda cópia fisicamente ordenada e recomenda confirmar essa interpretação do item 4.2 com o professor.
4. **Escolher o integrante responsável pela postagem completa.** Os outros cinco devem postar a folha de rosto individualmente.
5. **Não usar o PDF antigo dos slides que está no histórico.** Ele ainda mostrava placeholders na capa. Use o PDF exportado neste pacote, que foi gerado a partir do PPTX atualizado do commit `5ee38a5`.

## Alternativa se o AVA estiver indisponível

O enunciado informa que, em caso de indisponibilidade do AVA no dia do prazo, serão considerados os PDFs e slides enviados dentro do prazo para `milton@matematica.ufrj.br`. Nenhum arquivo foi postado nem enviado durante a preparação deste pacote.
