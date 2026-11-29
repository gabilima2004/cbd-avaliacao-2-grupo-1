"""Adaptação do codec e das referências físicas da B+ primária real."""
from buffer_heap import registro
from indice_bmais import BMaisSecundario
from indice_bmais.core import check_field, check_key, check_rid


class BMaisComRID:
    """Mantém int32 nos arquivos da frente 2 e fornece bytes int64 ao monitor.

    Os RIDs são físicos. Uma manutenção muda rid_generation e invalida os índices
    secundários antigos, que devem ser reconstruídos fora da medição.
    """
    def __init__(self, tree):
        if len(tree.fields) != 3:
            raise ValueError('o codec do monitor requer exatamente três campos')
        self.tree = tree
        self.buffer, self.arquivo = tree.buffer, tree.dat
        self.arquivos_base = (tree.dat, tree.idx)
        self.campo = tree.key_idx
        self.last_access = self.last_access_detail = None

    @property
    def data_blocks(self):
        return self.tree.n_leaves

    @property
    def rid_generation(self):
        return self.tree.rid_generation

    def scan_pages(self):
        for rows in self.tree.scan_pages():
            yield [registro.encode(*row) for row in rows]

    def scan_rids(self):
        for rid, row in self.tree.scan_rids():
            yield rid, registro.encode(*row)

    def get(self, rid):
        rid = check_rid(rid)
        if rid.bloco >= self.tree.fm.nblocks(self.tree.dat):
            raise IndexError('RID fora do arquivo B+')
        row = self.tree.get_by_rid(rid.bloco, rid.slot)
        return registro.encode(*row) if row is not None else None

    def _access(self, campo, valor, acesso):
        check_field(campo)
        check_key(valor)
        if acesso not in ('scan', 'primary'):
            raise ValueError('a fonte primária oferece scan ou primary')
        return 'primary' if acesso == 'primary' and campo == self.campo else 'scan'

    def _rows(self, rows):
        for row in rows:
            yield registro.encode(*row)

    def _record_access(self):
        self.last_access_detail = self.tree.ultimo_acesso
        self.last_access = 'primary' if self.last_access_detail.startswith('primary:') else 'scan'

    def find_equal(self, campo, valor, acesso='primary'):
        path = self._access(campo, valor, acesso)
        rows = self.tree.find_equal(self.tree.fields[campo], valor, path)
        self._record_access()
        return self._rows(rows)

    def find_range(self, campo, limite, operador, acesso='primary'):
        path = self._access(campo, limite, acesso)
        rows = self.tree.find_range(self.tree.fields[campo], limite, operador, path)
        self._record_access()
        return self._rows(rows)


def construir_indice_bmais(tabela, arquivo, campo):
    """Constrói em arquivo NOVO, após a carga, com os RIDs físicos atuais."""
    check_field(campo)
    index = BMaisSecundario(tabela.buffer, arquivo, tabela, campo=campo)
    for rid, raw in tabela.scan_rids():
        index.insert(registro.field(raw, campo), rid)
    return index
