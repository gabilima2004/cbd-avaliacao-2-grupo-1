"""
mock_buffer.py -- Buffer pool simulado para desenvolver a Frente 2 (B+ primaria)
sem depender da Frente 1.

Contrato do grupo:
    page = buffer.pin(arquivo, bloco)            -> bytearray de BLOCK_SIZE bytes
    buffer.unpin(arquivo, bloco, dirty=False)

Extensoes usadas pela B+ (PENDENTES de confirmacao com a Frente 1):
    buffer.pin_new(arquivo, bloco)   -> fixa um bloco NOVO sem le-lo do disco
    buffer.flush_file(arquivo)       -> grava as paginas sujas de um arquivo
    buffer.invalidate(arquivo)       -> descarta as paginas de um arquivo (sem gravar)
    buffer.flush_all(), buffer.reset_counters(), buffer.clear(), buffer.pinned_count()

Politicas: 'LRU' (base) e 'FIFO' (comparacao).
"""
import os
from collections import OrderedDict

BLOCK_SIZE = 4096


class BufferFullError(Exception):
    """Todas as paginas do pool estao fixadas e nao ha vitima possivel."""


class _Frame:
    __slots__ = ("data", "pin_count", "dirty")

    def __init__(self, data):
        self.data = data
        self.pin_count = 0
        self.dirty = False


class MockBuffer:
    def __init__(self, n_pages=32, policy="LRU", block_size=BLOCK_SIZE):
        if policy not in ("LRU", "FIFO"):
            raise ValueError("politica deve ser LRU ou FIFO")
        self.n_pages = n_pages
        self.policy = policy
        self.block_size = block_size
        self.frames = OrderedDict()   # (arquivo, bloco) -> _Frame
        self._last_block = {}         # arquivo -> ultimo bloco fisico acessado (para seeks)
        self.reset_counters()

    # ------------------------------------------------------------------ contadores
    def reset_counters(self):
        self.requests = 0
        self.hits = 0
        self.misses = 0
        self.physical_reads = 0
        self.physical_writes = 0
        self.seq_reads = 0
        self.random_reads = 0
        self.evict_writes = 0
        self.flush_writes = 0
        self.new_blocks = 0

    def stats(self):
        hit_rate = self.hits / self.requests if self.requests else 0.0
        return {
            "requests": self.requests,
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": hit_rate,
            "physical_reads": self.physical_reads,
            "physical_writes": self.physical_writes,
            "seq_reads": self.seq_reads,
            "random_reads": self.random_reads,
            "evict_writes": self.evict_writes,
            "flush_writes": self.flush_writes,
            "new_blocks": self.new_blocks,
        }

    def pinned_count(self):
        return sum(1 for f in self.frames.values() if f.pin_count > 0)

    # ------------------------------------------------------------------ E/S fisica
    def _read_block(self, arquivo, bloco):
        last = self._last_block.get(arquivo)
        if last is not None and bloco == last + 1:
            self.seq_reads += 1
        else:
            self.random_reads += 1
        self._last_block[arquivo] = bloco
        self.physical_reads += 1
        data = bytearray(self.block_size)
        if os.path.exists(arquivo):
            with open(arquivo, "rb") as f:
                f.seek(bloco * self.block_size)
                chunk = f.read(self.block_size)
            data[: len(chunk)] = chunk
        return data

    def _write_block(self, arquivo, bloco, data):
        self.physical_writes += 1
        mode = "r+b" if os.path.exists(arquivo) else "w+b"
        with open(arquivo, mode) as f:
            f.seek(bloco * self.block_size)
            f.write(data)

    # ------------------------------------------------------------------ substituicao
    def _make_room(self):
        if len(self.frames) < self.n_pages:
            return
        # OrderedDict: o primeiro e o menos recente (LRU) ou o mais antigo (FIFO)
        for key, frame in self.frames.items():
            if frame.pin_count == 0:
                if frame.dirty:
                    self._write_block(key[0], key[1], frame.data)
                    self.evict_writes += 1
                del self.frames[key]
                return
        raise BufferFullError("todas as %d paginas estao fixadas" % self.n_pages)

    # ------------------------------------------------------------------ contrato
    def pin(self, arquivo, bloco):
        self.requests += 1
        key = (arquivo, bloco)
        frame = self.frames.get(key)
        if frame is not None:
            self.hits += 1
            frame.pin_count += 1
            if self.policy == "LRU":
                self.frames.move_to_end(key)
            return frame.data
        self.misses += 1
        self._make_room()
        frame = _Frame(self._read_block(arquivo, bloco))
        frame.pin_count = 1
        self.frames[key] = frame
        return frame.data

    def pin_new(self, arquivo, bloco):
        """Fixa um bloco recem-alocado: nao ha leitura fisica, a pagina nasce zerada e suja."""
        self.requests += 1
        self.new_blocks += 1
        key = (arquivo, bloco)
        frame = self.frames.get(key)
        if frame is not None:
            frame.data[:] = bytes(self.block_size)
            frame.pin_count += 1
            frame.dirty = True
            if self.policy == "LRU":
                self.frames.move_to_end(key)
            return frame.data
        self._make_room()
        frame = _Frame(bytearray(self.block_size))
        frame.pin_count = 1
        frame.dirty = True
        self.frames[key] = frame
        return frame.data

    def unpin(self, arquivo, bloco, dirty=False):
        frame = self.frames.get((arquivo, bloco))
        if frame is None or frame.pin_count <= 0:
            raise RuntimeError("unpin sem pin correspondente: %s bloco %d" % (arquivo, bloco))
        frame.pin_count -= 1
        if dirty:
            frame.dirty = True

    # ------------------------------------------------------------------ utilitarios
    def flush_file(self, arquivo):
        for (arq, bloco), frame in self.frames.items():
            if arq == arquivo and frame.dirty:
                self._write_block(arq, bloco, frame.data)
                self.flush_writes += 1
                frame.dirty = False

    def flush_all(self):
        for (arq, bloco), frame in self.frames.items():
            if frame.dirty:
                self._write_block(arq, bloco, frame.data)
                self.flush_writes += 1
                frame.dirty = False

    def invalidate(self, arquivo):
        for key in [k for k in self.frames if k[0] == arquivo]:
            if self.frames[key].pin_count > 0:
                raise RuntimeError("invalidate com pagina fixada: %r" % (key,))
            del self.frames[key]
        self._last_block.pop(arquivo, None)

    def clear(self):
        """Grava tudo e esvazia o pool (inicio de cada medicao)."""
        self.flush_all()
        if self.pinned_count():
            raise RuntimeError("clear com paginas fixadas")
        self.frames.clear()
        self._last_block.clear()
