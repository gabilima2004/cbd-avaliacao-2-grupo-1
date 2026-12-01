"""
bplustree.py -- Frente 2: arquivo de dados com organizacao primaria em Arvore B+.

VERSAO BRUTA (gerada pela IA na Fase 1, sem correcoes manuais).

Decisoes (ver Fase 0):
  * Bloco 4096 B; bloco 0 = cabecalho; registros fixos de 128 B (inteiros '<i').
  * Folha: cabecalho 32 B + ate 31 registros ordenados e contiguos; so next_leaf.
  * No interno: cabecalho 16 B + area de ponteiros (4 B) + area de chaves.
      UNIQUE     -> chave de 4 B  -> fan-out 510
      NOT UNIQUE -> chave composta (chave, PK) de 8 B -> fan-out 340
  * Sem ponteiro para o pai: o caminho da descida fica numa pilha.
  * Insercao: divisao 50/50 propagada ate a raiz.
  * Remocao: redistribuicao com irmao (esquerdo primeiro) ou fusao, propagada.
  * Blocos liberados viram tipo 'F' (nao sao reaproveitados); Reorganize compacta.
  * Todo acesso a bloco passa por buffer.pin / buffer.unpin.
"""
import bisect
import operator
import os
import struct

BLOCK_SIZE = 4096
RECORD_SIZE = 128
LEAF_HDR = 32
INT_HDR = 16
INT_MIN = -(2 ** 31)
INT_MAX = 2 ** 31 - 1

T_LEAF = b"L"
T_INT = b"I"
T_FREE = b"F"

MAGIC = b"BPT+"
VERSION = 1
HDR_FMT = "<4sHBBBBHIiIIIIIiHHHHI"
HDR_SIZE = struct.calcsize(HDR_FMT)  # 56
SCHEMA_OFF = 56
NAME_LEN = 16
MAX_FIELDS = 8
UNIQ_OFF = SCHEMA_OFF + NAME_LEN * MAX_FIELDS  # 184

LEAF_HDR_FMT = "<cBHi"   # tipo, flags, n, next_leaf
INT_HDR_FMT = "<cBH"     # tipo, pad, n_chaves

OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


class DuplicateKeyError(Exception):
    pass


class BPlusTree:
    # ================================================================== criacao / abertura
    def __init__(self, path, buffer):
        self.path = path
        self.buffer = buffer
        self.is_open = False
        self._cursor = None
        self._find_key = None

    @classmethod
    def create(cls, path, buffer, campos, campo_chave, unique=True,
               campo_desempate=None, campos_unicos=(), leaf_capacity=None,
               fanout=None):
        if len(campos) > MAX_FIELDS:
            raise ValueError("no maximo %d campos" % MAX_FIELDS)
        if os.path.exists(path):
            os.remove(path)
        t = cls(path, buffer)
        t.fields = list(campos)
        t.key_idx = t.fields.index(campo_chave)
        t.unique = unique
        if unique:
            t.tb_idx = None
        else:
            if campo_desempate is None:
                raise ValueError("variante NOT UNIQUE exige campo_desempate (PK)")
            t.tb_idx = t.fields.index(campo_desempate)
        t.unique_fields = set(t.fields.index(c) for c in campos_unicos)
        if unique:
            t.unique_fields.add(t.key_idx)
        t.ksize = 4 if unique else 8
        max_leaf = (BLOCK_SIZE - LEAF_HDR) // RECORD_SIZE
        max_fan = (BLOCK_SIZE - INT_HDR + t.ksize) // (4 + t.ksize)
        t.leaf_cap = leaf_capacity or max_leaf
        t.fanout = fanout or max_fan
        if not (3 <= t.leaf_cap <= max_leaf):
            raise ValueError("leaf_capacity fora da faixa 3..%d" % max_leaf)
        if not (3 <= t.fanout <= max_fan):
            raise ValueError("fanout fora da faixa 3..%d" % max_fan)
        t.leaf_min = (t.leaf_cap + 1) // 2
        t.int_min = (t.fanout + 1) // 2
        t.rec_struct = struct.Struct("<" + "i" * len(t.fields))

        t.root = 1
        t.height = 1
        t.n_records = 0
        t.n_blocks = 2
        t.n_leaves = 1
        t.n_internal = 0
        t.first_leaf = 1
        t.n_free = 0

        page = buffer.pin_new(path, 0)
        buffer.unpin(path, 0, dirty=True)
        page = buffer.pin_new(path, 1)
        t._write_leaf(page, [], -1)
        buffer.unpin(path, 1, dirty=True)
        t.is_open = True
        t._write_header()
        return t

    def _write_header(self):
        page = self.buffer.pin(self.path, 0)
        struct.pack_into(
            HDR_FMT, page, 0,
            MAGIC, VERSION, 0 if self.unique else 1, self.key_idx,
            0xFF if self.tb_idx is None else self.tb_idx, len(self.fields),
            RECORD_SIZE, BLOCK_SIZE, self.root, self.height, self.n_records,
            self.n_blocks, self.n_leaves, self.n_internal, self.first_leaf,
            self.leaf_cap, self.fanout, self.leaf_min, self.int_min, self.n_free,
        )
        for i in range(MAX_FIELDS):
            name = self.fields[i].encode()[:NAME_LEN] if i < len(self.fields) else b""
            page[SCHEMA_OFF + i * NAME_LEN: SCHEMA_OFF + (i + 1) * NAME_LEN] = name.ljust(NAME_LEN, b"\0")
        mask = 0
        for i in self.unique_fields:
            mask |= 1 << i
        page[UNIQ_OFF] = mask
        self.buffer.unpin(self.path, 0, dirty=True)

    def Open(self):
        page = self.buffer.pin(self.path, 0)
        (magic, version, variant, key_idx, tb_idx, nf, rec_size, blk_size,
         root, height, n_records, n_blocks, n_leaves, n_internal, first_leaf,
         leaf_cap, fanout, leaf_min, int_min, n_free) = struct.unpack_from(HDR_FMT, page, 0)
        names = []
        for i in range(nf):
            raw = bytes(page[SCHEMA_OFF + i * NAME_LEN: SCHEMA_OFF + (i + 1) * NAME_LEN])
            names.append(raw.rstrip(b"\0").decode())
        mask = page[UNIQ_OFF]
        self.buffer.unpin(self.path, 0)
        if magic != MAGIC:
            raise ValueError("arquivo nao e uma B+ (%r)" % magic)
        self.fields = names
        self.key_idx = key_idx
        self.unique = variant == 0
        self.tb_idx = None if tb_idx == 0xFF else tb_idx
        self.unique_fields = set(i for i in range(nf) if mask & (1 << i))
        self.ksize = 4 if self.unique else 8
        self.root, self.height = root, height
        self.n_records, self.n_blocks = n_records, n_blocks
        self.n_leaves, self.n_internal = n_leaves, n_internal
        self.first_leaf = first_leaf
        self.leaf_cap, self.fanout = leaf_cap, fanout
        self.leaf_min, self.int_min = leaf_min, int_min
        self.n_free = n_free
        self.rec_struct = struct.Struct("<" + "i" * nf)
        self.is_open = True
        self.Reset()
        return self

    @classmethod
    def open(cls, path, buffer):
        return cls(path, buffer).Open()

    def Close(self):
        if self.is_open:
            self._write_header()
            self.is_open = False

    # ================================================================== codecs
    def _key(self, rec):
        if self.tb_idx is None:
            return (rec[self.key_idx],)
        return (rec[self.key_idx], rec[self.tb_idx])

    def _low_key(self, valor, inclusive=True):
        """Chave de busca para posicionar na primeira ocorrencia de 'valor'."""
        if self.tb_idx is None:
            return (valor,)
        return (valor, INT_MIN) if inclusive else (valor, INT_MAX)

    @staticmethod
    def _node_type(page):
        return bytes(page[0:1])

    def _read_leaf(self, page):
        _t, _flags, n, nxt = struct.unpack_from(LEAF_HDR_FMT, page, 0)
        recs = [self.rec_struct.unpack_from(page, LEAF_HDR + i * RECORD_SIZE) for i in range(n)]
        return recs, nxt

    def _write_leaf(self, page, recs, nxt):
        struct.pack_into(LEAF_HDR_FMT, page, 0, T_LEAF, 0, len(recs), nxt)
        for i, r in enumerate(recs):
            self.rec_struct.pack_into(page, LEAF_HDR + i * RECORD_SIZE, *r)

    def _read_internal(self, page):
        _t, _pad, n = struct.unpack_from(INT_HDR_FMT, page, 0)
        ptrs = list(struct.unpack_from("<%di" % (n + 1), page, INT_HDR))
        ko = INT_HDR + 4 * self.fanout
        kw = 1 if self.unique else 2
        flat = struct.unpack_from("<%di" % (n * kw), page, ko)
        keys = [tuple(flat[i * kw:(i + 1) * kw]) for i in range(n)]
        return keys, ptrs

    def _write_internal(self, page, keys, ptrs):
        struct.pack_into(INT_HDR_FMT, page, 0, T_INT, 0, len(keys))
        struct.pack_into("<%di" % len(ptrs), page, INT_HDR, *ptrs)
        ko = INT_HDR + 4 * self.fanout
        flat = [x for k in keys for x in k]
        struct.pack_into("<%di" % len(flat), page, ko, *flat)

    # ================================================================== blocos
    def _alloc(self):
        b = self.n_blocks
        self.n_blocks += 1
        page = self.buffer.pin_new(self.path, b)
        return b, page

    def _free(self, b):
        page = self.buffer.pin(self.path, b)
        struct.pack_into("<c", page, 0, T_FREE)
        self.buffer.unpin(self.path, b, dirty=True)
        self.n_free += 1

    # ================================================================== navegacao
    def _find_leaf(self, key, path=None):
        b = self.root
        for _ in range(self.height - 1):
            page = self.buffer.pin(self.path, b)
            keys, ptrs = self._read_internal(page)
            self.buffer.unpin(self.path, b)
            if path is not None:
                path.append(b)
            b = ptrs[bisect.bisect_right(keys, key)]
        return b

    def _leaf_chain(self, start_blk):
        """Percorre as folhas a partir de start_blk. A pagina e liberada antes do yield."""
        b = start_blk
        while b != -1:
            page = self.buffer.pin(self.path, b)
            recs, nxt = self._read_leaf(page)
            self.buffer.unpin(self.path, b)
            yield b, recs
            b = nxt

    # ================================================================== interface comum do grupo
    def scan_pages(self):
        for _b, recs in self._leaf_chain(self.first_leaf):
            yield recs

    def find_equal(self, campo, valor, acesso="primary"):
        idx = self.fields.index(campo)
        if acesso == "scan":
            return self._scan_filter(idx, lambda x: x == valor,
                                     stop_after_first=idx in self.unique_fields)
        if acesso == "primary":
            if idx != self.key_idx:
                raise ValueError("acesso primary so vale para o campo de ordenacao (%s)"
                                 % self.fields[self.key_idx])
            return self._primary_equal(valor)
        if acesso == "secondary":
            raise NotImplementedError("indice secundario e da Frente 4")
        raise ValueError("acesso invalido: %r" % acesso)

    def find_range(self, campo, limite, operador, acesso="primary"):
        if operador not in OPS:
            raise ValueError("operador invalido: %r" % operador)
        idx = self.fields.index(campo)
        op = OPS[operador]
        if acesso == "scan":
            return self._scan_filter(idx, lambda x: op(x, limite))
        if acesso == "primary":
            if idx != self.key_idx:
                raise ValueError("acesso primary so vale para o campo de ordenacao (%s)"
                                 % self.fields[self.key_idx])
            if operador in ("<", "<="):
                return self._primary_upper(limite, op)
            return self._primary_lower(limite, op, inclusive=(operador == ">="))
        if acesso == "secondary":
            raise NotImplementedError("indice secundario e da Frente 4")
        raise ValueError("acesso invalido: %r" % acesso)

    def _scan_filter(self, idx, pred, stop_after_first=False):
        for recs in self.scan_pages():
            for r in recs:
                if pred(r[idx]):
                    yield r
                    if stop_after_first:
                        return

    def _primary_equal(self, valor):
        leaf = self._find_leaf(self._low_key(valor, True))
        for _b, recs in self._leaf_chain(leaf):
            for r in recs:
                k = r[self.key_idx]
                if k < valor:
                    continue
                if k > valor:
                    return
                yield r
                if self.unique:
                    return

    def _primary_upper(self, limite, op):
        """'<' e '<=': comeca na primeira folha e para no primeiro registro que falha."""
        for _b, recs in self._leaf_chain(self.first_leaf):
            for r in recs:
                if op(r[self.key_idx], limite):
                    yield r
                else:
                    return

    def _primary_lower(self, limite, op, inclusive):
        """'>' e '>=': desce ate a folha do limite e vai ate o fim."""
        leaf = self._find_leaf(self._low_key(limite, inclusive))
        for _b, recs in self._leaf_chain(leaf):
            for r in recs:
                if op(r[self.key_idx], limite):
                    yield r

    # ================================================================== operacoes registro a registro
    def Reset(self):
        self._cursor = (self.first_leaf, 0)
        self._find_key = None

    def Read(self):
        """Proximo registro na ordem da chave a partir do cursor (get-next)."""
        if self._cursor is None:
            self.Reset()
        b, s = self._cursor
        while b != -1:
            page = self.buffer.pin(self.path, b)
            recs, nxt = self._read_leaf(page)
            self.buffer.unpin(self.path, b)
            if s < len(recs):
                self._cursor = (b, s + 1)
                return recs[s]
            b, s = nxt, 0
        self._cursor = (-1, 0)
        return None

    def Find(self, chave):
        leaf = self._find_leaf(self._low_key(chave, True))
        self._cursor = (leaf, 0)
        self._find_key = chave
        return self.FindNext()

    def FindNext(self):
        if self._find_key is None:
            raise RuntimeError("FindNext sem Find anterior")
        while True:
            r = self.Read()
            if r is None:
                return None
            k = r[self.key_idx]
            if k < self._find_key:
                continue
            if k == self._find_key:
                return r
            return None

    def Scan(self):
        for recs in self.scan_pages():
            for r in recs:
                yield r

    def FindAll(self, chave):
        return list(self._primary_equal(chave))

    def FindOrdered(self):
        """Todos os registros na ordem da chave de ordenacao (sem ordenar: ja estao)."""
        return self.Scan()

    def get_by_rid(self, bloco, slot):
        page = self.buffer.pin(self.path, bloco)
        try:
            if self._node_type(page) != T_LEAF:
                return None
            recs, _ = self._read_leaf(page)
            return recs[slot] if slot < len(recs) else None
        finally:
            self.buffer.unpin(self.path, bloco)

    # ------------------------------------------------------------------ Insert
    def Insert(self, rec):
        rec = tuple(rec)
        if len(rec) != len(self.fields):
            raise ValueError("registro com %d campos, esperado %d" % (len(rec), len(self.fields)))
        key = self._key(rec)
        path = []
        leaf = self._find_leaf(key, path)
        page = self.buffer.pin(self.path, leaf)
        recs, nxt = self._read_leaf(page)
        keys = [self._key(r) for r in recs]
        pos = bisect.bisect_left(keys, key)
        if pos < len(keys) and keys[pos] == key:
            self.buffer.unpin(self.path, leaf)
            raise DuplicateKeyError("chave %r ja existe" % (key,))
        recs.insert(pos, rec)
        self.n_records += 1
        if len(recs) <= self.leaf_cap:
            self._write_leaf(page, recs, nxt)
            self.buffer.unpin(self.path, leaf, dirty=True)
            return
        # divisao da folha
        mid = len(recs) // 2
        left, right = recs[:mid], recs[mid:]
        new_b, new_page = self._alloc()
        self._write_leaf(new_page, right, nxt)
        self._write_leaf(page, left, new_b)
        self.buffer.unpin(self.path, new_b, dirty=True)
        self.buffer.unpin(self.path, leaf, dirty=True)
        self.n_leaves += 1
        self._insert_in_parent(path, leaf, self._key(right[0]), new_b)

    def _insert_in_parent(self, path, left_b, sep, right_b):
        if not path:
            new_root, page = self._alloc()
            self._write_internal(page, [sep], [left_b, right_b])
            self.buffer.unpin(self.path, new_root, dirty=True)
            self.root = new_root
            self.height += 1
            self.n_internal += 1
            return
        parent = path.pop()
        page = self.buffer.pin(self.path, parent)
        keys, ptrs = self._read_internal(page)
        i = ptrs.index(left_b)
        keys.insert(i, sep)
        ptrs.insert(i + 1, right_b)
        if len(ptrs) <= self.fanout:
            self._write_internal(page, keys, ptrs)
            self.buffer.unpin(self.path, parent, dirty=True)
            return
        # divisao do no interno: a chave do meio sobe
        mid = len(keys) // 2
        up = keys[mid]
        lkeys, lptrs = keys[:mid], ptrs[:mid + 1]
        rkeys, rptrs = keys[mid + 1:], ptrs[mid + 1:]
        new_b, new_page = self._alloc()
        self._write_internal(new_page, rkeys, rptrs)
        self._write_internal(page, lkeys, lptrs)
        self.buffer.unpin(self.path, new_b, dirty=True)
        self.buffer.unpin(self.path, parent, dirty=True)
        self.n_internal += 1
        self._insert_in_parent(path, parent, up, new_b)

    # ------------------------------------------------------------------ Delete
    def Delete(self, chave, desempate=None):
        if self.unique:
            key = (chave,)
        else:
            if desempate is None:
                raise ValueError("variante NOT UNIQUE exige o valor de desempate (PK)")
            key = (chave, desempate)
        path = []
        leaf = self._find_leaf(key, path)
        page = self.buffer.pin(self.path, leaf)
        recs, nxt = self._read_leaf(page)
        keys = [self._key(r) for r in recs]
        pos = bisect.bisect_left(keys, key)
        if pos >= len(keys) or keys[pos] != key:
            self.buffer.unpin(self.path, leaf)
            return False
        del recs[pos]
        self.n_records -= 1
        self._write_leaf(page, recs, nxt)
        self.buffer.unpin(self.path, leaf, dirty=True)
        if leaf == self.root or len(recs) >= self.leaf_min:
            return True
        self._fix_leaf(path, leaf)
        return True

    def _fix_leaf(self, path, blk):
        parent = path[-1]
        ppage = self.buffer.pin(self.path, parent)
        pkeys, pptrs = self._read_internal(ppage)
        i = pptrs.index(blk)
        lpage = self.buffer.pin(self.path, blk)
        recs, nxt = self._read_leaf(lpage)
        if i > 0:
            sb = pptrs[i - 1]
            spage = self.buffer.pin(self.path, sb)
            srecs, snxt = self._read_leaf(spage)
            if len(srecs) > self.leaf_min:
                # redistribuicao: o ultimo do irmao esquerdo vem para o inicio
                recs.insert(0, srecs.pop())
                pkeys[i - 1] = self._key(recs[0])
                self._write_leaf(spage, srecs, snxt)
                self._write_leaf(lpage, recs, nxt)
                self._write_internal(ppage, pkeys, pptrs)
                self.buffer.unpin(self.path, sb, dirty=True)
                self.buffer.unpin(self.path, blk, dirty=True)
                self.buffer.unpin(self.path, parent, dirty=True)
                return
            # fusao: a folha vai para o irmao esquerdo
            srecs.extend(recs)
            self._write_leaf(spage, srecs, nxt)
            del pkeys[i - 1]
            del pptrs[i]
            self._write_internal(ppage, pkeys, pptrs)
            self.buffer.unpin(self.path, sb, dirty=True)
            self.buffer.unpin(self.path, blk)
            self.buffer.unpin(self.path, parent, dirty=True)
            self._free(blk)
        else:
            sb = pptrs[1]
            spage = self.buffer.pin(self.path, sb)
            srecs, snxt = self._read_leaf(spage)
            if len(srecs) > self.leaf_min:
                # redistribuicao: o primeiro do irmao direito vem para o fim
                recs.append(srecs.pop(0))
                pkeys[0] = self._key(srecs[0])
                self._write_leaf(spage, srecs, snxt)
                self._write_leaf(lpage, recs, nxt)
                self._write_internal(ppage, pkeys, pptrs)
                self.buffer.unpin(self.path, sb, dirty=True)
                self.buffer.unpin(self.path, blk, dirty=True)
                self.buffer.unpin(self.path, parent, dirty=True)
                return
            # fusao: o irmao direito vem para a folha
            recs.extend(srecs)
            self._write_leaf(lpage, recs, snxt)
            del pkeys[0]
            del pptrs[1]
            self._write_internal(ppage, pkeys, pptrs)
            self.buffer.unpin(self.path, sb)
            self.buffer.unpin(self.path, blk, dirty=True)
            self.buffer.unpin(self.path, parent, dirty=True)
            self._free(sb)
        self.n_leaves -= 1
        self._check_internal(path[:-1], parent, pptrs)

    def _check_internal(self, path, blk, ptrs):
        if blk == self.root:
            if len(ptrs) == 1:
                self._free(blk)
                self.n_internal -= 1
                self.root = ptrs[0]
                self.height -= 1
            return
        if len(ptrs) >= self.int_min:
            return
        self._fix_internal(path, blk)

    def _fix_internal(self, path, blk):
        grand = path[-1]
        gpage = self.buffer.pin(self.path, grand)
        gkeys, gptrs = self._read_internal(gpage)
        i = gptrs.index(blk)
        npage = self.buffer.pin(self.path, blk)
        nkeys, nptrs = self._read_internal(npage)
        if i > 0:
            sb = gptrs[i - 1]
            spage = self.buffer.pin(self.path, sb)
            skeys, sptrs = self._read_internal(spage)
            if len(sptrs) > self.int_min:
                nptrs.insert(0, sptrs.pop())
                nkeys.insert(0, gkeys[i - 1])
                gkeys[i - 1] = skeys.pop()
                self._write_internal(spage, skeys, sptrs)
                self._write_internal(npage, nkeys, nptrs)
                self._write_internal(gpage, gkeys, gptrs)
                self.buffer.unpin(self.path, sb, dirty=True)
                self.buffer.unpin(self.path, blk, dirty=True)
                self.buffer.unpin(self.path, grand, dirty=True)
                return
            skeys.append(gkeys[i - 1])
            skeys.extend(nkeys)
            sptrs.extend(nptrs)
            del gkeys[i - 1]
            del gptrs[i]
            self._write_internal(spage, skeys, sptrs)
            self._write_internal(gpage, gkeys, gptrs)
            self.buffer.unpin(self.path, sb, dirty=True)
            self.buffer.unpin(self.path, blk)
            self.buffer.unpin(self.path, grand, dirty=True)
            self._free(blk)
        else:
            sb = gptrs[1]
            spage = self.buffer.pin(self.path, sb)
            skeys, sptrs = self._read_internal(spage)
            if len(sptrs) > self.int_min:
                nptrs.append(sptrs.pop(0))
                nkeys.append(gkeys[0])
                gkeys[0] = skeys.pop(0)
                self._write_internal(spage, skeys, sptrs)
                self._write_internal(npage, nkeys, nptrs)
                self._write_internal(gpage, gkeys, gptrs)
                self.buffer.unpin(self.path, sb, dirty=True)
                self.buffer.unpin(self.path, blk, dirty=True)
                self.buffer.unpin(self.path, grand, dirty=True)
                return
            nkeys.append(gkeys[0])
            nkeys.extend(skeys)
            nptrs.extend(sptrs)
            del gkeys[0]
            del gptrs[1]
            self._write_internal(npage, nkeys, nptrs)
            self._write_internal(gpage, gkeys, gptrs)
            self.buffer.unpin(self.path, sb)
            self.buffer.unpin(self.path, blk, dirty=True)
            self.buffer.unpin(self.path, grand, dirty=True)
            self._free(sb)
        self.n_internal -= 1
        self._check_internal(path[:-1], grand, gptrs)

    # ================================================================== carga e reorganizacao
    def bulk_load(self, registros, fill=1.0):
        if self.n_records:
            raise RuntimeError("bulk_load exige arvore vazia")
        recs = sorted((tuple(r) for r in registros), key=self._key)
        for a, b in zip(recs, recs[1:]):
            if self._key(a) == self._key(b):
                raise DuplicateKeyError("chave %r repetida" % (self._key(a),))

        per_leaf = max(self.leaf_min, min(self.leaf_cap, int(round(self.leaf_cap * fill))))
        groups = [recs[i:i + per_leaf] for i in range(0, len(recs), per_leaf)] or [[]]
        if len(groups) > 1 and len(groups[-1]) < self.leaf_min:
            merged = groups[-2] + groups[-1]
            h = len(merged) // 2
            groups[-2:] = [merged[:h], merged[h:]]

        self.n_blocks = 1
        level = []
        for j, g in enumerate(groups):
            b, page = self._alloc()
            nxt = b + 1 if j < len(groups) - 1 else -1
            self._write_leaf(page, g, nxt)
            self.buffer.unpin(self.path, b, dirty=True)
            level.append((self._key(g[0]) if g else None, b))
        self.n_leaves = len(groups)
        self.n_internal = 0
        self.first_leaf = 1
        self.n_records = len(recs)

        height = 1
        per_int = max(self.int_min, min(self.fanout, int(round(self.fanout * fill))))
        while len(level) > 1:
            groups = [level[i:i + per_int] for i in range(0, len(level), per_int)]
            if len(groups) > 1 and len(groups[-1]) < self.int_min:
                merged = groups[-2] + groups[-1]
                h = len(merged) // 2
                groups[-2:] = [merged[:h], merged[h:]]
            new_level = []
            for g in groups:
                b, page = self._alloc()
                keys = [k for k, _ in g[1:]]
                ptrs = [c for _, c in g]
                self._write_internal(page, keys, ptrs)
                self.buffer.unpin(self.path, b, dirty=True)
                new_level.append((g[0][0], b))
                self.n_internal += 1
            level = new_level
            height += 1
        self.root = level[0][1]
        self.height = height
        self._write_header()

    def Reorganize(self, fill=1.0):
        """Reconstroi o arquivo com bulk loading: elimina blocos FREE e folhas meio vazias."""
        recs = list(self.Scan())
        tmp = self.path + ".reorg"
        new = BPlusTree.create(
            tmp, self.buffer, self.fields, self.fields[self.key_idx], self.unique,
            None if self.tb_idx is None else self.fields[self.tb_idx],
            [self.fields[i] for i in self.unique_fields],
            self.leaf_cap, self.fanout,
        )
        new.bulk_load(recs, fill)
        new.Close()
        self.buffer.flush_file(tmp)
        self.buffer.invalidate(tmp)
        self.buffer.invalidate(self.path)
        os.replace(tmp, self.path)
        self.Open()

    # ================================================================== estatisticas
    def stats(self):
        return {
            "variante": "unique" if self.unique else "not_unique",
            "campo_chave": self.fields[self.key_idx],
            "registros": self.n_records,
            "altura": self.height,
            "folhas": self.n_leaves,
            "internos": self.n_internal,
            "blocos_free": self.n_free,
            "blocos_total": self.n_blocks,
            "leaf_cap": self.leaf_cap,
            "fanout": self.fanout,
        }


if __name__ == "__main__":
    import random
    import tempfile
    from mock_buffer import MockBuffer

    random.seed(42)
    d = tempfile.mkdtemp()
    buf = MockBuffer(32, "LRU")

    alunos = [(i, 100000 + i, random.randint(0, 99)) for i in range(1, 3969)]
    t = BPlusTree.create(os.path.join(d, "aluno.bpt"), buf,
                         ["aluno_id", "dre", "faixa_cr"], "aluno_id", unique=True,
                         campos_unicos=["dre"])
    t.bulk_load(alunos)
    print(t.stats())
    buf.clear(); buf.reset_counters()
    print(list(t.find_equal("aluno_id", 1234)), buf.stats())
