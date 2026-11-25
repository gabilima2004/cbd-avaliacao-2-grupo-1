"""Partes comuns às junções da Frente 5.

Contrato do plano do grupo:
    join(esquerda, direita, campo, buffer, paginas_trabalho)
devolve os pares (registro_esquerda, registro_direita) aos poucos.

- As tabelas oferecem scan_pages(): uma lista de registros (bytes) por página.
- `campo` é um inteiro (mesmo campo nas duas tabelas) ou uma dupla
  (campo_esquerda, campo_direita), porque na junção mestre-detalhe a chave
  está no campo 0 de Aluno e no campo 1 de Inscricao.
- A memória da junção é medida em páginas lógicas: nenhuma estrutura em Python
  guarda mais registros do que cabem em `paginas_trabalho` páginas.
"""
from buffer_heap import SLOTS, registro


def campos(campo):
    if isinstance(campo, int):
        return campo, campo
    esq, dir_ = campo
    return esq, dir_


def chave(campo):
    return lambda raw: registro.field(raw, campo)


def paginas(tabela):
    """Número de páginas de dados da tabela, para escolher a externa."""
    n = getattr(tabela, 'data_blocks', None)
    if n is None:
        n = sum(1 for _ in tabela.scan_pages())
    return n


def caminho_disponivel(tabela, campo):
    """'ordered' se a tabela entrega scan_pages() ordenado pelo campo, senão 'scan'."""
    return 'ordered' if getattr(tabela, 'ordem', None) == campo else 'scan'


REGISTROS_POR_PAGINA = SLOTS
