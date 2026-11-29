"""Oráculo NATURAL JOIN e classificação dos cinco cenários do enunciado."""
from collections import Counter
import sqlite3

from buffer_heap import registro
from .campaign import summary_of_pairs
from .phj import ADAPTERS


def access_case(organization, scenario):
    if scenario == 'secondary_secondary':
        return 'e'
    if scenario == 'primary_secondary':
        return 'd'
    count = sum(side != 'heap' for side in organization.split('-'))
    return ('a', 'b', 'c')[count]


def natural_multiset(data):
    """Mantém ambas as cópias da FK para respeitar a saída de pares do monitor.

    O esquema tem apenas aluno_id em comum. Remover a segunda cópia desse campo
    produz exatamente as cinco colunas do NATURAL JOIN, sem mudar os pares.
    """
    with sqlite3.connect(':memory:') as db:
        db.execute('create table Aluno(aluno_id integer,dre integer,faixa_cr integer)')
        db.execute('create table Inscricao(inscricao_id integer,aluno_id integer,turma_id integer)')
        db.executemany('insert into Aluno values(?,?,?)', data.master_rows)
        db.executemany('insert into Inscricao values(?,?,?)', data.detail_rows)
        return Counter(db.execute(
            'select a.aluno_id,a.dre,a.faixa_cr,i.inscricao_id,i.aluno_id,i.turma_id '
            'from Aluno a natural join Inscricao i'))


class NaturalJoinOracle:
    """Compara o multiconjunto completo, fora do tempo de medição."""
    def __init__(self, algorithm):
        self.factory = ADAPTERS[algorithm]
        self.references = {}
        self.validations = 0

    def __call__(self, request, data):
        key = (data.master_rows, data.detail_rows)
        if key not in self.references:
            self.references[key] = natural_multiset(data)
        expected = self.references[key]
        execution = self.factory().execute(request)
        try:
            actual = Counter((*registro.decode(left), *registro.decode(right))
                             for left, right in execution.pairs)
        finally:
            close = getattr(execution.pairs, 'close', None)
            if close is not None:
                close()
        if actual != expected:
            raise AssertionError('multiconjunto completo difere do NATURAL JOIN SQLite')
        if request.buffer.pinned_count() or any(
                kind == 'temp' for kind in request.buffer.fm.kind.values()):
            raise AssertionError('oráculo deixou pins ou arquivos temporários')
        self.validations += 1
        return summary_of_pairs(expected)
