"""
bplustree.py -- Frente 2: arquivo de dados com organizacao primaria em Arvore B+.

VERSAO REFATORADA (Fase 3), integrada ao Gerente de Arquivos e ao Buffer Pool
da Frente 1 (files.FileManager + buffer.BufferPool). Cada correcao em relacao
ao codigo bruto da IA (ia_bruto/bplustree.py) esta marcada com [Dn], o codigo
do defeito no review da Fase 2 (review/REVIEW_FASE2.md).

Arquivos fisicos de uma tabela "nome":
  nome.dat  (kind='data')   bloco 0 = cabecalho; demais = folhas (registros)
  nome.idx  (kind='index')  nos internos
Assim o BufferPool.stats() separa leituras/gravacoes de dados e de indice.

Layout (ver Fase 0):
  * Folha: cabecalho 32 B [tipo 'L', flags, n, next_leaf] + ate 31 registros de 128 B.
  * No interno: cabecalho 16 B [tipo 'I', pad, n_chaves] + ponteiros (4 B) + chaves.
      UNIQUE     -> chave de 4 B             -> fan-out 510
      NOT UNIQUE -> chave composta (chave,PK) -> fan-out 340
  * Bloco livre: [tipo 'F', 0, 0, proximo_livre]; lista livre por arquivo [D7].
"""
import bisect
import operator
import os
import struct
from contextlib import contextmanager
from buffer_heap import RID

BLOCK_SIZE = 4096
RECORD_SIZE = 128
LEAF_HDR = 32
INT_HDR = 16
INT_MIN = -(2 ** 31)
INT_MAX = 2 ** 31 - 1
NIL = -1
ZERO_BLOCK = bytes(BLOCK_SIZE)

T_LEAF = ord("L")
T_INT = ord("I")
T_FREE = ord("F")

MAGIC = b"BPT+"
VERSION = 2
HDR = struct.Struct("<4sHBBBBHI" "iIIIIi" "HHHH" "iiII")
SCHEMA_OFF = 64
NAME_LEN = 16
MAX_FIELDS = 8
UNIQ_OFF = SCHEMA_OFF + NAME_LEN * MAX_FIELDS  # 192
GENERATION_OFF = 200  # extensão do cabeçalho v2, antes reservada/zerada
GENERATION = struct.Struct("<Q")
assert HDR.size <= SCHEMA_OFF

LEAF_H = struct.Struct("<BBHi")   # tipo, flags, n, next_leaf
INT_H = struct.Struct("<BBH")     # tipo, pad, n_chaves
FREE_H = struct.Struct("<BBHi")   # tipo, 0, 0, proximo_livre
PTR = struct.Struct("<i")

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


class DuplicateKeyError(Exception):
    pass


class CorruptPageError(Exception):
    """Pagina com tipo ou contagem incompativel com o esperado [D14]."""


class _Pin:
    __slots__ = ("page", "dirty")

    def __init__(self, page):
        self.page = page
        self.dirty = False


class BPlusTree:
    # ================================================================== criacao / abertura
    def __init__(self, nome, buffer):
        self.nome = nome
        self.dat = nome + ".dat"
        self.idx = nome + ".idx"
        self.buffer = buffer
        self.fm = buffer.fm
        self.is_open = False
        self._version = 0
        self.ultimo_acesso = None

    @classmethod
    def create(cls, nome, buffer, campos, campo_chave, unique=True,
               campo_desempate=None, campos_unicos=(), leaf_capacity=None,
               fanout=None, sobrescrever=True):
        campos = list(campos)
        if len(campos) > MAX_FIELDS:
            raise ValueError("no maximo %d campos" % MAX_FIELDS)
        if len(campos) * 4 > RECORD_SIZE:
            raise ValueError("campos nao cabem em %d bytes" % RECORD_SIZE)
        t = cls(nome, buffer)
        for name in (t.dat, t.idx):
            path = os.path.join(t.fm.dir, name)
            if name in t.fm.kind:
                raise RuntimeError("%s ja esta aberto no FileManager; use outro nome" % name)
            if os.path.exists(path):
                if not sobrescrever:
                    raise FileExistsError(path)
                os.remove(path)
        t.fields = campos
        t.key_idx = campos.index(campo_chave)
        t.unique = unique
        if unique:
            t.tb_idx = None
        else:
            if campo_desempate is None:
                raise ValueError("variante NOT UNIQUE exige campo_desempate (PK)")
            t.tb_idx = campos.index(campo_desempate)
        t.unique_fields = set(campos.index(c) for c in campos_unicos)
        if unique:
            t.unique_fields.add(t.key_idx)
        ksize = 4 if unique else 8
        max_leaf = (BLOCK_SIZE - LEAF_HDR) // RECORD_SIZE
        max_fan = (BLOCK_SIZE - INT_HDR + ksize) // (4 + ksize)
        t.leaf_cap = leaf_capacity or max_leaf
        t.fanout = fanout or max_fan
        if not 3 <= t.leaf_cap <= max_leaf:
            raise ValueError("leaf_capacity fora da faixa 3..%d" % max_leaf)
        if not 3 <= t.fanout <= max_fan:
            raise ValueError("fanout fora da faixa 3..%d" % max_fan)
        t.leaf_min = (t.leaf_cap + 1) // 2
        t.int_min = (t.fanout + 1) // 2
        t.root, t.height, t.n_records = 1, 1, 0
        t.n_leaves, t.n_internal, t.first_leaf = 1, 0, 1
        t.free_dat = t.free_idx = NIL
        t.n_free_dat = t.n_free_idx = 0
        t._setup()

        t.fm.open(t.dat, "data")
        t.fm.open(t.idx, "index")
        with t._new_block(t.dat) as (b0, _h):
            assert b0 == 0, "arquivo .dat deveria comecar vazio"
        with t._new_block(t.dat) as (b1, h):
            assert b1 == 1
            t._write_leaf(h, [], NIL)
        t.is_open = True
        t._write_header()
        t.Reset()
        return t

    def _setup(self):
        self.rec_struct = struct.Struct("<" + "i" * len(self.fields))
        kw = 1 if self.unique else 2
        self._kw = kw
        self._key_struct = struct.Struct("<" + "i" * kw)
        self._ko = INT_HDR + 4 * self.fanout          # inicio da area de chaves
        assert self._ko + 4 * kw * (self.fanout - 1) <= BLOCK_SIZE

    def _write_header(self):
        with self._pin(self.dat, 0) as h:
            h.dirty = True
            page = h.page
            page[:] = ZERO_BLOCK
            HDR.pack_into(
                page, 0, MAGIC, VERSION, 0 if self.unique else 1, self.key_idx,
                0xFF if self.tb_idx is None else self.tb_idx, len(self.fields),
                RECORD_SIZE, BLOCK_SIZE,
                self.root, self.height, self.n_records, self.n_leaves,
                self.n_internal, self.first_leaf,
                self.leaf_cap, self.fanout, self.leaf_min, self.int_min,
                self.free_dat, self.free_idx, self.n_free_dat, self.n_free_idx,
            )
            for i, f in enumerate(self.fields):
                off = SCHEMA_OFF + i * NAME_LEN
                page[off:off + NAME_LEN] = f.encode()[:NAME_LEN].ljust(NAME_LEN, b"\0")
            mask = 0
            for i in self.unique_fields:
                mask |= 1 << i
            page[UNIQ_OFF] = mask
            GENERATION.pack_into(page, GENERATION_OFF, self._version)

    def Open(self):
        self.fm.open(self.dat, "data")
        self.fm.open(self.idx, "index")
        with self._pin(self.dat, 0) as h:
            page = h.page
            (magic, version, variant, key_idx, tb_idx, nf, rec_size, blk_size,
             root, height, n_records, n_leaves, n_internal, first_leaf,
             leaf_cap, fanout, leaf_min, int_min,
             free_dat, free_idx, n_free_dat, n_free_idx) = HDR.unpack_from(page, 0)
            if magic != MAGIC or version != VERSION:
                raise CorruptPageError("%s nao e uma B+ v%d" % (self.dat, VERSION))
            if rec_size != RECORD_SIZE or blk_size != BLOCK_SIZE or nf > MAX_FIELDS:
                raise CorruptPageError("cabecalho incompativel")
            names = []
            for i in range(nf):
                off = SCHEMA_OFF + i * NAME_LEN
                names.append(bytes(page[off:off + NAME_LEN]).rstrip(b"\0").decode())
            mask = page[UNIQ_OFF]
            generation = GENERATION.unpack_from(page, GENERATION_OFF)[0]
        self.fields = names
        self.key_idx = key_idx
        self.unique = variant == 0
        self.tb_idx = None if tb_idx == 0xFF else tb_idx
        self.unique_fields = set(i for i in range(nf) if mask & (1 << i))
        self.root, self.height, self.n_records = root, height, n_records
        self.n_leaves, self.n_internal, self.first_leaf = n_leaves, n_internal, first_leaf
        self.leaf_cap, self.fanout = leaf_cap, fanout
        self.leaf_min, self.int_min = leaf_min, int_min
        self.free_dat, self.free_idx = free_dat, free_idx
        self.n_free_dat, self.n_free_idx = n_free_dat, n_free_idx
        self._setup()
        self._version = generation
        self.is_open = True
        self.Reset()
        return self

    @classmethod
    def open(cls, nome, buffer):
        return cls(nome, buffer).Open()

    def flush(self):
        """Grava o cabecalho e as paginas sujas desta tabela [D16]."""
        self._write_header()
        self.buffer.flush(self.dat)
        self.buffer.flush(self.idx)

    def Close(self):
        if self.is_open:
            self._write_header()
            self.is_open = False

    # ================================================================== pins seguros [D3]
    @contextmanager
    def _pin(self, name, blk):
        """pin/unpin garantido por try/finally; quem altera a pagina liga h.dirty."""
        h = _Pin(self.buffer.pin(name, blk))
        try:
            yield h
        finally:
            self.buffer.unpin(name, blk, dirty=h.dirty)

    @contextmanager
    def _new_block(self, name):
        """Bloco novo e fixado: reaproveita a lista livre [D7] ou estende o arquivo."""
        head = self.free_dat if name == self.dat else self.free_idx
        if head != NIL:
            blk = head
            h = _Pin(self.buffer.pin(name, blk))
            try:
                t, _a, _b, nxt = FREE_H.unpack_from(h.page, 0)
                if t != T_FREE:
                    raise CorruptPageError("%s:%d na lista livre sem tipo F" % (name, blk))
            except BaseException:
                self.buffer.unpin(name, blk)
                raise
            if name == self.dat:
                self.free_dat, self.n_free_dat = nxt, self.n_free_dat - 1
            else:
                self.free_idx, self.n_free_idx = nxt, self.n_free_idx - 1
        else:
            blk = self.buffer.allocate(name)   # Frente 1: dirty, sem leitura, sem pin
            h = _Pin(self.buffer.pin(name, blk))
        h.dirty = True
        try:
            yield blk, h
        finally:
            self.buffer.unpin(name, blk, dirty=True)

    def _mark_free(self, name, blk, h):
        """Libera um bloco que ja esta fixado (sem novo pin) [D12] e zera o conteudo [D15]."""
        if name == self.dat:
            head, self.free_dat = self.free_dat, blk
            self.n_free_dat += 1
        else:
            head, self.free_idx = self.free_idx, blk
            self.n_free_idx += 1
        h.dirty = True
        h.page[:] = ZERO_BLOCK
        FREE_H.pack_into(h.page, 0, T_FREE, 0, 0, head)

    # ================================================================== codecs
    def _key(self, rec):
        if self.tb_idx is None:
            return (rec[self.key_idx],)
        return (rec[self.key_idx], rec[self.tb_idx])

    def _low_key(self, valor, inclusive=True):
        if self.tb_idx is None:
            return (valor,)
        return (valor, INT_MIN) if inclusive else (valor, INT_MAX)

    def _validate(self, rec):
        """Valida ANTES de tocar em qualquer pagina [D2]."""
        rec = tuple(rec)
        if len(rec) != len(self.fields):
            raise ValueError("registro com %d campos, esperado %d" % (len(rec), len(self.fields)))
        for v in rec:
            if not isinstance(v, int) or isinstance(v, bool) or not INT_MIN <= v <= INT_MAX:
                raise ValueError("campo %r nao e inteiro de 32 bits" % (v,))
        return rec

    def _read_leaf(self, page):
        t, _f, n, nxt = LEAF_H.unpack_from(page, 0)
        if t != T_LEAF or n > self.leaf_cap:                      # [D6][D14]
            raise CorruptPageError("folha invalida (tipo %r, n=%d)" % (chr(t), n))
        rs, unpack = RECORD_SIZE, self.rec_struct.unpack_from
        return [unpack(page, LEAF_HDR + i * rs) for i in range(n)], nxt

    def _write_leaf(self, h, recs, nxt):
        h.dirty = True
        page = h.page
        page[:] = ZERO_BLOCK                                       # [D15]
        LEAF_H.pack_into(page, 0, T_LEAF, 0, len(recs), nxt)
        pack = self.rec_struct.pack_into
        for i, r in enumerate(recs):
            pack(page, LEAF_HDR + i * RECORD_SIZE, *r)

    def _check_int(self, page):
        t, _p, n = INT_H.unpack_from(page, 0)
        if t != T_INT or not 0 <= n <= self.fanout - 1:           # [D14] (0 = transitorio)
            raise CorruptPageError("no interno invalido (tipo %r, n=%d)" % (chr(t), n))
        return n

    def _read_internal(self, page):
        n = self._check_int(page)
        ptrs = list(struct.unpack_from("<%di" % (n + 1), page, INT_HDR))
        kw = self._kw
        flat = struct.unpack_from("<%di" % (n * kw), page, self._ko)
        keys = [tuple(flat[i * kw:(i + 1) * kw]) for i in range(n)]
        return keys, ptrs

    def _write_internal(self, h, keys, ptrs):
        assert len(ptrs) == len(keys) + 1 and len(ptrs) <= self.fanout
        h.dirty = True
        page = h.page
        page[:] = ZERO_BLOCK
        INT_H.pack_into(page, 0, T_INT, 0, len(keys))
        struct.pack_into("<%di" % len(ptrs), page, INT_HDR, *ptrs)
        flat = [x for k in keys for x in k]
        struct.pack_into("<%di" % len(flat), page, self._ko, *flat)

    def _child_for(self, page, key):
        """Busca binaria direto na pagina, sem desempacotar o no inteiro [D11]."""
        n = self._check_int(page)
        lo, hi = 0, n
        ko, step, unpack = self._ko, 4 * self._kw, self._key_struct.unpack_from
        while lo < hi:
            mid = (lo + hi) // 2
            if key < unpack(page, ko + mid * step):
                hi = mid
            else:
                lo = mid + 1
        return PTR.unpack_from(page, INT_HDR + 4 * lo)[0]

    # ================================================================== navegacao
    def _find_leaf(self, key, path=None):
        b = self.root
        for _ in range(self.height - 1):
            with self._pin(self.idx, b) as h:
                child = self._child_for(h.page, key)
            if path is not None:
                path.append(b)
            b = child
        return b

    def _leaf_chain(self, start_blk):
        """Percorre as folhas; a pagina e liberada antes do yield."""
        b = start_blk
        while b != NIL:
            with self._pin(self.dat, b) as h:
                recs, nxt = self._read_leaf(h.page)
            yield b, recs
            b = nxt

    # ================================================================== interface comum do grupo
    def scan_pages(self):
        for _b, recs in self._leaf_chain(self.first_leaf):
            yield recs

    @property
    def rid_generation(self):
        """Muda a cada manutenção; flush/Close preservam a geração no cabeçalho."""
        return self._version

    def scan_rids(self):
        """RIDs físicos atuais; nenhuma página fica fixada entre yields."""
        version = self._version
        for block, recs in self._leaf_chain(self.first_leaf):
            for slot, rec in enumerate(recs):
                if self._version != version:
                    raise RuntimeError("arvore alterada durante scan_rids")
                yield RID(block, slot), rec

    def find_equal(self, campo, valor, acesso="primary"):
        idx = self.fields.index(campo)
        if acesso == "scan":
            self.ultimo_acesso = "scan"
            return self._scan_filter(idx, lambda x: x == valor,
                                     stop_after_first=idx in self.unique_fields)
        if acesso == "primary":
            self._require_key(idx)
            self.ultimo_acesso = "primary:descida"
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
            self.ultimo_acesso = "scan"
            return self._scan_filter(idx, lambda x: op(x, limite))
        if acesso == "primary":
            self._require_key(idx)
            if operador in ("<", "<="):
                self.ultimo_acesso = "primary:primeira_folha"
                return self._primary_upper(limite, op)
            self.ultimo_acesso = "primary:descida"
            return self._primary_lower(limite, op, inclusive=(operador == ">="))
        if acesso == "secondary":
            raise NotImplementedError("indice secundario e da Frente 4")
        raise ValueError("acesso invalido: %r" % acesso)

    def _require_key(self, idx):
        if idx != self.key_idx:
            raise ValueError("acesso primary so vale para o campo de ordenacao (%s)"
                             % self.fields[self.key_idx])

    def _scan_filter(self, idx, pred, stop_after_first=False):
        for recs in self.scan_pages():
            for r in recs:
                if pred(r[idx]):
                    yield r
                    if stop_after_first:
                        return

    def _primary_equal(self, valor):
        leaf = self._find_leaf(self._low_key(valor, True))
        ki = self.key_idx
        for _b, recs in self._leaf_chain(leaf):
            for r in recs:
                k = r[ki]
                if k < valor:
                    continue
                if k > valor:
                    return
                yield r
                if self.unique:
                    return

    def _primary_upper(self, limite, op):
        ki = self.key_idx
        for _b, recs in self._leaf_chain(self.first_leaf):
            for r in recs:
                if op(r[ki], limite):
                    yield r
                else:
                    return

    def _primary_lower(self, limite, op, inclusive):
        leaf = self._find_leaf(self._low_key(limite, inclusive))
        ki = self.key_idx
        for _b, recs in self._leaf_chain(leaf):
            for r in recs:
                if op(r[ki], limite):
                    yield r

    # ================================================================== cursor [D5][D6]
    def Reset(self):
        self._cur_blk = self.first_leaf
        self._cur_recs = None
        self._cur_nxt = NIL
        self._cur_pos = 0
        self._cur_ver = self._version
        self._last_key = None
        self._find_key = None

    def _load_leaf(self, blk):
        with self._pin(self.dat, blk) as h:
            return self._read_leaf(h.page)

    def _reposition(self):
        """A arvore mudou desde a ultima leitura: reposiciona pela ultima chave lida."""
        self._cur_ver = self._version
        self._cur_recs = None
        if self._last_key is None:
            if self._find_key is None:
                self._cur_blk = self.first_leaf
            else:
                self._cur_blk = self._find_leaf(self._low_key(self._find_key))
            return
        blk = self._find_leaf(self._last_key)
        recs, nxt = self._load_leaf(blk)
        self._cur_blk, self._cur_recs, self._cur_nxt = blk, recs, nxt
        self._cur_pos = bisect.bisect_right([self._key(r) for r in recs], self._last_key)

    def Read(self):
        """Proximo registro na ordem da chave; um pin por folha, nao por registro."""
        if self._cur_ver != self._version:
            self._reposition()
        while True:
            if self._cur_recs is None:
                if self._cur_blk == NIL:
                    return None
                self._cur_recs, self._cur_nxt = self._load_leaf(self._cur_blk)
                self._cur_pos = 0
            if self._cur_pos < len(self._cur_recs):
                r = self._cur_recs[self._cur_pos]
                self._cur_pos += 1
                self._last_key = self._key(r)
                return r
            self._cur_blk, self._cur_recs = self._cur_nxt, None

    def Find(self, chave):
        self._find_key = chave
        self._last_key = None
        self._cur_ver = self._version
        self._cur_blk = self._find_leaf(self._low_key(chave, True))
        self._cur_recs = None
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
            return r if k == self._find_key else None

    def Scan(self):
        for recs in self.scan_pages():
            yield from recs

    def FindAll(self, chave):
        return list(self._primary_equal(chave))

    def FindOrdered(self):
        """Todos os registros na ordem da chave: as folhas ja estao ordenadas."""
        return self.Scan()

    def get_by_rid(self, bloco, slot):
        """RID valido apenas enquanto a arvore nao sofrer divisao/fusao [D19]."""
        with self._pin(self.dat, bloco) as h:
            if h.page[0] != T_LEAF:
                return None
            recs, _ = self._read_leaf(h.page)
        return recs[slot] if 0 <= slot < len(recs) else None

    # ================================================================== Insert
    def Insert(self, rec):
        rec = self._validate(rec)                                  # [D2]
        key = self._key(rec)
        path = []
        leaf = self._find_leaf(key, path)
        split = None
        with self._pin(self.dat, leaf) as h:
            recs, nxt = self._read_leaf(h.page)
            keys = [self._key(r) for r in recs]
            pos = bisect.bisect_left(keys, key)
            if pos < len(keys) and keys[pos] == key:
                raise DuplicateKeyError("chave %r ja existe" % (key,))
            recs.insert(pos, rec)
            if len(recs) <= self.leaf_cap:
                self._write_leaf(h, recs, nxt)
            else:
                mid = len(recs) // 2
                left, right = recs[:mid], recs[mid:]
                with self._new_block(self.dat) as (nb, nh):        # aloca ANTES de alterar
                    self._write_leaf(nh, right, nxt)
                self._write_leaf(h, left, nb)
                split = (self._key(right[0]), nb)
        self.n_records += 1                                        # so depois de gravar [D2]
        self._version += 1
        if split:
            self.n_leaves += 1
            self._insert_in_parent(path, leaf, split[0], split[1])

    def _insert_in_parent(self, path, left_b, sep, right_b):
        if not path:
            with self._new_block(self.idx) as (nr, h):
                self._write_internal(h, [sep], [left_b, right_b])
            self.root = nr
            self.height += 1
            self.n_internal += 1
            return
        parent = path.pop()
        up = None
        with self._pin(self.idx, parent) as h:
            keys, ptrs = self._read_internal(h.page)
            i = ptrs.index(left_b)
            keys.insert(i, sep)
            ptrs.insert(i + 1, right_b)
            if len(ptrs) <= self.fanout:
                self._write_internal(h, keys, ptrs)
            else:
                mid = len(keys) // 2
                up = keys[mid]
                with self._new_block(self.idx) as (nb, nh):
                    self._write_internal(nh, keys[mid + 1:], ptrs[mid + 1:])
                self._write_internal(h, keys[:mid], ptrs[:mid + 1])
        if up is not None:
            self.n_internal += 1
            self._insert_in_parent(path, parent, up, nb)

    # ================================================================== Delete
    def Delete(self, chave, desempate=None):
        if self.unique:
            key = (chave,)
        else:
            if desempate is None:
                raise ValueError("variante NOT UNIQUE exige o valor de desempate (PK)")
            key = (chave, desempate)
        path = []
        leaf = self._find_leaf(key, path)
        parent_ptrs = None
        with self._pin(self.dat, leaf) as h:
            recs, nxt = self._read_leaf(h.page)
            keys = [self._key(r) for r in recs]
            pos = bisect.bisect_left(keys, key)
            if pos >= len(keys) or keys[pos] != key:
                return False
            del recs[pos]
            # raiz-folha so quando height == 1: .dat e .idx tem numeracoes independentes
            if self.height == 1 or len(recs) >= self.leaf_min:
                self._write_leaf(h, recs, nxt)
            else:
                # a folha continua fixada: nada de regravar e reler [D13]
                parent_ptrs = self._fix_leaf(path[-1], leaf, h, recs, nxt)
        self.n_records -= 1
        self._version += 1
        if parent_ptrs is not None:
            self._check_internal(path[:-1], path[-1], parent_ptrs)
        return True

    def _fix_leaf(self, parent, blk, h, recs, nxt):
        """Redistribui (devolve None) ou funde (devolve os ponteiros do pai)."""
        with self._pin(self.idx, parent) as ph:
            pkeys, pptrs = self._read_internal(ph.page)
            i = pptrs.index(blk)
            left = i > 0
            sb = pptrs[i - 1] if left else pptrs[i + 1]
            with self._pin(self.dat, sb) as sh:
                srecs, snxt = self._read_leaf(sh.page)
                if len(srecs) > self.leaf_min:
                    if left:
                        recs.insert(0, srecs.pop())
                        pkeys[i - 1] = self._key(recs[0])
                    else:
                        recs.append(srecs.pop(0))
                        pkeys[i] = self._key(srecs[0])
                    self._write_leaf(sh, srecs, snxt)
                    self._write_leaf(h, recs, nxt)
                    self._write_internal(ph, pkeys, pptrs)
                    return None
                if left:
                    srecs.extend(recs)
                    self._write_leaf(sh, srecs, nxt)
                    del pkeys[i - 1]
                    del pptrs[i]
                    self._mark_free(self.dat, blk, h)
                else:
                    recs.extend(srecs)
                    self._write_leaf(h, recs, snxt)
                    del pkeys[i]
                    del pptrs[i + 1]
                    self._mark_free(self.dat, sb, sh)
            self._write_internal(ph, pkeys, pptrs)   # pode ficar com 1 ponteiro (transitorio)
        self.n_leaves -= 1
        return pptrs

    def _check_internal(self, path, blk, ptrs):
        if blk == self.root:
            if len(ptrs) == 1:
                with self._pin(self.idx, blk) as h:
                    self._mark_free(self.idx, blk, h)
                self.n_internal -= 1
                self.root = ptrs[0]
                self.height -= 1
            return
        if len(ptrs) >= self.int_min:
            return
        gptrs = self._fix_internal(path[-1], blk)
        if gptrs is not None:
            self._check_internal(path[:-1], path[-1], gptrs)

    def _fix_internal(self, grand, blk):
        with self._pin(self.idx, grand) as gh:
            gkeys, gptrs = self._read_internal(gh.page)
            i = gptrs.index(blk)
            left = i > 0
            sb = gptrs[i - 1] if left else gptrs[i + 1]
            sep = i - 1 if left else i
            with self._pin(self.idx, blk) as nh, self._pin(self.idx, sb) as sh:
                nkeys, nptrs = self._read_internal(nh.page)
                skeys, sptrs = self._read_internal(sh.page)
                if len(sptrs) > self.int_min:
                    if left:
                        nptrs.insert(0, sptrs.pop())
                        nkeys.insert(0, gkeys[sep])
                        gkeys[sep] = skeys.pop()
                    else:
                        nptrs.append(sptrs.pop(0))
                        nkeys.append(gkeys[sep])
                        gkeys[sep] = skeys.pop(0)
                    self._write_internal(sh, skeys, sptrs)
                    self._write_internal(nh, nkeys, nptrs)
                    self._write_internal(gh, gkeys, gptrs)
                    return None
                if left:
                    skeys += [gkeys[sep]] + nkeys
                    sptrs += nptrs
                    self._write_internal(sh, skeys, sptrs)
                    self._mark_free(self.idx, blk, nh)
                    del gptrs[i]
                else:
                    nkeys += [gkeys[sep]] + skeys
                    nptrs += sptrs
                    self._write_internal(nh, nkeys, nptrs)
                    self._mark_free(self.idx, sb, sh)
                    del gptrs[i + 1]
                del gkeys[sep]
            self._write_internal(gh, gkeys, gptrs)
        self.n_internal -= 1
        return gptrs

    # ================================================================== carga em massa [D1][D8][D9]
    def bulk_load(self, registros, fill=1.0, ordenado=False):
        """Carga em massa sobre uma arvore RECEM-CRIADA.

        ordenado=True  -> consome 'registros' em streaming (memoria: 2 folhas +
                          1 lista (chave, bloco) por nivel). Usado por Reorganize.
        ordenado=False -> ordena antes com sorted() (carga fora da medicao).
        """
        if (self.n_records or self.height != 1 or self.fm.nblocks(self.dat) != 2
                or self.fm.nblocks(self.idx) != 0 or self.n_free_dat or self.n_free_idx):
            raise RuntimeError("bulk_load exige uma arvore recem-criada (use create)")   # [D8]
        if not 0 < fill <= 1:
            raise ValueError("fill deve estar em (0, 1]")
        if ordenado:
            fonte = (self._validate(r) for r in registros)
        else:
            fonte = iter(sorted((self._validate(r) for r in registros), key=self._key))

        per_leaf = max(self.leaf_min, min(self.leaf_cap, int(round(self.leaf_cap * fill))))
        level = []                 # (primeira chave, bloco) de cada folha
        pend_blk, pend = self.first_leaf, None
        cur, last, n = [], None, 0

        def write_leaf(blk, recs, nxt):
            with self._pin(self.dat, blk) as h:
                self._write_leaf(h, recs, nxt)
            level.append((self._key(recs[0]) if recs else None, blk))

        def new_leaf_block():
            with self._new_block(self.dat) as (b, _h):
                return b

        for r in fonte:
            k = self._key(r)
            if last is not None and k <= last:
                if k == last:
                    raise DuplicateKeyError("chave %r repetida" % (k,))
                raise ValueError("entrada fora de ordem com ordenado=True")
            last = k
            n += 1
            cur.append(r)
            if len(cur) == per_leaf:
                if pend is None:
                    pend = cur
                else:
                    nb = new_leaf_block()
                    write_leaf(pend_blk, pend, nb)
                    pend_blk, pend = nb, cur
                cur = []

        if pend is None:                              # cabe tudo em uma folha (raiz)
            write_leaf(pend_blk, cur, NIL)
        else:
            if cur and len(cur) < self.leaf_min:      # ultima folha abaixo do minimo [D1]
                if len(pend) + len(cur) >= 2 * self.leaf_min:
                    k = self.leaf_min - len(cur)
                    cur, pend = pend[-k:] + cur, pend[:-k]
                else:
                    pend, cur = pend + cur, []
            if cur:
                nb = new_leaf_block()
                write_leaf(pend_blk, pend, nb)
                write_leaf(nb, cur, NIL)
            else:
                write_leaf(pend_blk, pend, NIL)
        self.n_leaves = len(level)
        self.n_records = n

        height = 1
        per_int = max(self.int_min, min(self.fanout, int(round(self.fanout * fill))))
        while len(level) > 1:
            groups = [level[i:i + per_int] for i in range(0, len(level), per_int)]
            if len(groups) > 1 and len(groups[-1]) < self.int_min:     # [D1]
                if len(groups[-2]) + len(groups[-1]) >= 2 * self.int_min:
                    k = self.int_min - len(groups[-1])
                    groups[-1] = groups[-2][-k:] + groups[-1]
                    groups[-2] = groups[-2][:-k]
                else:
                    groups[-2:] = [groups[-2] + groups[-1]]
            new_level = []
            for g in groups:
                with self._new_block(self.idx) as (b, h):
                    self._write_internal(h, [key for key, _ in g[1:]], [c for _, c in g])
                new_level.append((g[0][0], b))
                self.n_internal += 1
            level = new_level
            height += 1
        self.root = level[0][1]
        self.height = height
        self._version += 1
        self._write_header()

    def Reorganize(self, novo_nome, fill=1.0):
        """Reconstroi em 'novo_nome' por bulk loading em streaming [D9].

        Devolve a nova arvore. Os arquivos antigos ficam no disco: o FileManager
        da Frente 1 nao oferece fechar/remover um arquivo isolado.
        """
        new = BPlusTree.create(
            novo_nome, self.buffer, self.fields, self.fields[self.key_idx], self.unique,
            None if self.tb_idx is None else self.fields[self.tb_idx],
            [self.fields[i] for i in self.unique_fields], self.leaf_cap, self.fanout,
        )
        new.bulk_load(self.Scan(), fill, ordenado=True)
        self.Close()
        return new

    # ================================================================== verificacao e estatisticas
    def verificar_invariantes(self):
        """Percorre a arvore e devolve a lista de violacoes (vazia = arvore valida)."""
        erros, folhas, profundidades = [], [], set()
        total = [0, 0]   # registros, internos

        def visita(b, nivel, lo, hi, raiz):
            if nivel == self.height:
                with self._pin(self.dat, b) as h:
                    recs, _ = self._read_leaf(h.page)
                profundidades.add(nivel)
                folhas.append(b)
                total[0] += len(recs)
                if not raiz and len(recs) < self.leaf_min:
                    erros.append("folha %d com %d < minimo %d" % (b, len(recs), self.leaf_min))
                ks = [self._key(r) for r in recs]
                if any(a >= c for a, c in zip(ks, ks[1:])):
                    erros.append("folha %d fora de ordem" % b)
                if ks and ((lo is not None and ks[0] < lo) or (hi is not None and ks[-1] >= hi)):
                    erros.append("folha %d com chave fora de [%r, %r)" % (b, lo, hi))
                return
            with self._pin(self.idx, b) as h:
                keys, ptrs = self._read_internal(h.page)
            total[1] += 1
            if not raiz and len(ptrs) < self.int_min:
                erros.append("interno %d com %d filhos < minimo %d" % (b, len(ptrs), self.int_min))
            if any(a >= c for a, c in zip(keys, keys[1:])):
                erros.append("interno %d fora de ordem" % b)
            bounds = [lo] + keys + [hi]
            for i, c in enumerate(ptrs):
                visita(c, nivel + 1, bounds[i], bounds[i + 1], False)

        visita(self.root, 1, None, None, True)
        if len(profundidades) > 1:
            erros.append("folhas em profundidades diferentes: %s" % sorted(profundidades))
        cadeia = [b for b, _ in self._leaf_chain(self.first_leaf)]
        if cadeia != folhas:
            erros.append("encadeamento das folhas difere da ordem da arvore")
        if total[0] != self.n_records:
            erros.append("n_records=%d, mas a arvore tem %d" % (self.n_records, total[0]))
        if len(folhas) != self.n_leaves or total[1] != self.n_internal:
            erros.append("contadores de folhas/internos inconsistentes")
        for name, head, cnt in ((self.dat, self.free_dat, self.n_free_dat),
                                (self.idx, self.free_idx, self.n_free_idx)):
            vistos, b = 0, head
            while b != NIL and vistos <= cnt:
                with self._pin(name, b) as h:
                    t, _a, _c, b = FREE_H.unpack_from(h.page, 0)
                if t != T_FREE:
                    erros.append("bloco nao livre na lista livre de %s" % name)
                    break
                vistos += 1
            if vistos != cnt:
                erros.append("lista livre de %s com %d blocos, cabecalho diz %d" % (name, vistos, cnt))
        usados = 1 + self.n_leaves + self.n_free_dat
        if usados != self.fm.nblocks(self.dat):
            erros.append("%s: %d blocos no arquivo, %d contabilizados" % (self.dat, self.fm.nblocks(self.dat), usados))
        if self.n_internal + self.n_free_idx != self.fm.nblocks(self.idx):
            erros.append("%s: blocos nao contabilizados" % self.idx)
        return erros

    def stats(self):
        nd, ni = self.fm.nblocks(self.dat), self.fm.nblocks(self.idx)
        return {
            "variante": "unique" if self.unique else "not_unique",
            "campo_chave": self.fields[self.key_idx],
            "registros": self.n_records,
            "altura": self.height,
            "folhas": self.n_leaves,
            "internos": self.n_internal,
            "blocos_free": self.n_free_dat + self.n_free_idx,
            "blocos_dat": nd,
            "blocos_idx": ni,
            "blocos_total": nd + ni,
            "leaf_cap": self.leaf_cap,
            "fanout": self.fanout,
        }
