# Entrega da Avaliação 2 de CBD - Grupo 1

Revisão de 01/12/2026, baseada no código integrado em `32046ef` e nos arquivos locais atualizados. O merge já foi concluído. Este pacote substitui a versão de entrega baseada em `5ee38a5`.

## Anexos de um integrante no AVA

1. `pdf/Relatorio_Tecnico_Grupo_1.pdf`.
2. `pdf/Relatorio_IA_Grupo_1.pdf`.
3. `slides/CBD_Avaliacao_2_Grupo_1.pptx` e/ou sua cópia PDF, conforme os formatos aceitos pelo AVA.
4. Link do repositório da turma com código, geradores, scripts de execução, resultados e `POST_MORTEM.md` na raiz.

Os dois relatórios contêm folha de rosto com os seis nomes e DREs. Os demais integrantes devem postar `pdf/Folha_de_Rosto_Grupo_1.pdf`, conforme §7.3. O enunciado exige também apresentação oral e postagem dos slides.

## Conteúdo do pacote

- `fontes/`: cópia dos arquivos de código, documentos e evidências da revisão. Os links relativos nos PDFs apontam para esta pasta. Extraia o pacote inteiro e preserve as pastas; alguns visualizadores podem pedir autorização para abrir arquivos locais.
- `repositorio/Repositorio_Grupo_1_atual.zip`: cópia de trabalho atualizada, sem dependências temporárias e sem duplicar os produtos de saída.
- `repositorio/Repositorio_Grupo_1_historico.bundle`: histórico Git dos commits existentes até a geração do pacote. Alterações locais ainda não commitadas estão em `fontes/` e no ZIP atual, não dentro dos commits do bundle.
- `MANIFESTO_ENTREGA.json`: hashes dos anexos e fontes para conferir integridade e versão.

O ZIP e o bundle são cópias auxiliares; não substituem automaticamente o link do repositório exigido pela disciplina. O arquivo antigo `Repositorio_Grupo_1_commit_5ee38a5.zip`, se ainda estiver no diretório local, é histórico e não integra este pacote atualizado.

## Validação

O fechamento atual está em `fontes/results/pos_merge_2026_12_01/`: 168 testes aprovados; 1.440 medições de seleções; 1.080 de junções; 128 linhas de ocupação; 20 casos de manutenção em 60 estados. As cinco etapas rodaram em sequência e terminaram com código de saída zero. Os logs registram comandos e o manifesto identifica o código usado.

As séries históricas permanecem separadas. Os painéis históricos dos slides identificam sua fonte; o slide de método e o fechamento da suíte apresentam a revalidação atual. Os relatórios distinguem as matrizes de seleção de 1.680 e 1.440 medições, que têm escopos diferentes.

## Pendências reais

- Confirmar a janela do AVA: o enunciado informa 22/11/2026; não há comprovação de prorrogação neste material.
- Confirmar a aceitação de clustering por cópia física adicional.
- Conferir as atribuições de revisão de cada integrante. Alguns prompts têm cortes, outros são resumos; o planejamento original da frente 6 foi recuperado, mas não sua conversa integral de desenvolvimento.
- Se disponíveis, recuperar o bruto e a saída anteriores ao desempate do PHJ. O primeiro commit já contém a solução; o relatório declara essa lacuna.
- Registrar e publicar esta revisão no repositório de entrega antes de postar seu link, conferir os anexos no AVA e escolher quem fará a postagem completa.

Nenhum arquivo foi postado no AVA, enviado por e-mail ou publicado remotamente nesta revisão.
