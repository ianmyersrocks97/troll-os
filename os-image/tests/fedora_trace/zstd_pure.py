"""Bounded pure-Python Zstandard (RFC 8878) frame decoder, stdlib only. Inert data decoding: no I/O, no foreign-function interface, no child processes.

decode_all(buf, max_out) -> bytes   concatenated content of every frame in `buf` (skippable frames ignored)
decode_frame(buf, pos, max_out, out) -> new_pos   appends one frame's content to bytearray `out`
xxh64(data, seed) -> int            used to verify the frame content checksum (lower 32 bits)

Not supported (raises ZstdError, never guesses): dictionaries, windows above MAX_WINDOW, reserved block types, bad checksums.
Everything is bounded: block <= 128 KiB, total output <= max_out, Huffman log <= 11, FSE accuracy log <= 9 (LL/ML) / 8 (OF).
Speed is secondary (about 1-4 MB/s on compressed blocks; raw blocks are copied). ponytail: upgrade path = Python 3.14 compression.zstd.
"""
import struct

MAGIC = 0xFD2FB528
MAX_WINDOW = 1 << 30          # 1 GiB: far above anything zstd -19 --long emits for an initramfs
MAX_BLOCK = 1 << 17
M64 = (1 << 64) - 1


class ZstdError(Exception):
    pass


# ------------------------------------------------------------------ xxhash64
_P1, _P2, _P3, _P4, _P5 = 11400714785074694791, 14029467366897019727, 1609587929392839161, 9650029242287828579, 2870177450012600261


def xxh64(data, seed=0):
    n = len(data)
    mv = memoryview(data)
    i = 0
    if n >= 32:
        v1, v2, v3, v4 = (seed + _P1 + _P2) & M64, (seed + _P2) & M64, seed & M64, (seed - _P1) & M64
        lim = n - (n % 32)
        for a, b, c, d in struct.iter_unpack("<4Q", mv[:lim]):
            v1 = (((((v1 + a * _P2) & M64) << 31 | ((v1 + a * _P2) & M64) >> 33) & M64) * _P1) & M64
            v2 = (((((v2 + b * _P2) & M64) << 31 | ((v2 + b * _P2) & M64) >> 33) & M64) * _P1) & M64
            v3 = (((((v3 + c * _P2) & M64) << 31 | ((v3 + c * _P2) & M64) >> 33) & M64) * _P1) & M64
            v4 = (((((v4 + d * _P2) & M64) << 31 | ((v4 + d * _P2) & M64) >> 33) & M64) * _P1) & M64
        h = (((v1 << 1 | v1 >> 63) + (v2 << 7 | v2 >> 57) + (v3 << 12 | v3 >> 52) + (v4 << 18 | v4 >> 46))) & M64
        for v in (v1, v2, v3, v4):
            k = (v * _P2) & M64
            k = ((k << 31 | k >> 33) & M64) * _P1 & M64
            h = ((h ^ k) * _P1 + _P4) & M64
        i = lim
    else:
        h = (seed + _P5) & M64
    h = (h + n) & M64
    while i + 8 <= n:
        k = (struct.unpack_from("<Q", mv, i)[0] * _P2) & M64
        k = ((k << 31 | k >> 33) & M64) * _P1 & M64
        h ^= k
        h = (((h << 27 | h >> 37) & M64) * _P1 + _P4) & M64
        i += 8
    if i + 4 <= n:
        h ^= (struct.unpack_from("<I", mv, i)[0] * _P1) & M64
        h = (((h << 23 | h >> 41) & M64) * _P2 + _P3) & M64
        i += 4
    while i < n:
        h ^= (mv[i] * _P5) & M64
        h = (((h << 11 | h >> 53) & M64) * _P1) & M64
        i += 1
    h ^= h >> 33
    h = (h * _P2) & M64
    h ^= h >> 29
    h = (h * _P3) & M64
    h ^= h >> 32
    return h


# ------------------------------------------------------------------ constants
LL_DEFAULT = [4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1]
ML_DEFAULT = [1, 4, 3, 2, 2, 2, 2, 2, 2] + [1] * 37 + [-1] * 7
OF_DEFAULT = [1, 1, 1, 1, 1, 1, 2, 2, 2] + [1] * 15 + [-1] * 5
for _t, _al in ((LL_DEFAULT, 6), (ML_DEFAULT, 6), (OF_DEFAULT, 5)):
    assert sum(abs(c) for c in _t) == 1 << _al
LL_BASE = list(range(16)) + [16, 18, 20, 22, 24, 28, 32, 40, 48, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
LL_BITS = [0] * 16 + [1, 1, 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
ML_BASE = list(range(3, 35)) + [35, 37, 39, 41, 43, 47, 51, 59, 67, 83, 99, 131, 259, 515, 1027, 2051, 4099, 8195, 16387, 32771, 65539]
ML_BITS = [0] * 32 + [1, 1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
assert len(LL_BASE) == len(LL_BITS) == 36 and len(ML_BASE) == len(ML_BITS) == 53


# ------------------------------------------------------------------ FSE
def fse_read_ncount(buf, max_symbol, max_al):
    """Forward LSB-first normalized-count header. Returns (counts, accuracy_log, bytes_used)."""
    v = int.from_bytes(bytes(buf[:260]), "little")
    avail = min(len(buf), 260) * 8
    bits = 0

    def take(n):
        nonlocal bits
        if bits + n > avail:
            raise ZstdError("FSE header truncated")
        r = (v >> bits) & ((1 << n) - 1)
        bits += n
        return r
    al = take(4) + 5
    if al > max_al:
        raise ZstdError("FSE accuracy log %d > %d" % (al, max_al))
    remaining = (1 << al) + 1
    thresh = 1 << al
    nbits = al + 1
    counts = []
    prev0 = False
    while remaining > 1 and len(counts) <= max_symbol:
        if prev0:
            while True:
                r = take(2)
                counts.extend([0] * r)
                if r != 3:
                    break
                if len(counts) > max_symbol + 1:
                    raise ZstdError("FSE zero run too long")
            prev0 = False
            if len(counts) > max_symbol + 1:
                raise ZstdError("FSE symbol overflow")
            continue
        mx = (2 * thresh - 1) - remaining
        lo = (v >> bits) & (thresh - 1)
        if lo < mx:
            c = lo
            take(nbits - 1)
        else:
            c = take(nbits)
            c &= 2 * thresh - 1
            if c >= thresh:
                c -= mx
        c -= 1
        remaining -= abs(c)
        counts.append(c)
        prev0 = c == 0
        while remaining < thresh and thresh > 1:
            nbits -= 1
            thresh >>= 1
    if remaining != 1 or len(counts) > max_symbol + 1:
        raise ZstdError("FSE counts do not sum to table size")
    return counts, al, (bits + 7) // 8


def fse_build(counts, al):
    size = 1 << al
    sym = [0] * size
    nxt = {}
    high = size - 1
    for s, c in enumerate(counts):
        if c == -1:
            sym[high] = s
            high -= 1
            nxt[s] = 1
        elif c > 0:
            nxt[s] = c
    pos, step, mask = 0, (size >> 1) + (size >> 3) + 3, size - 1
    for s, c in enumerate(counts):
        for _ in range(max(c, 0)):
            sym[pos] = s
            pos = (pos + step) & mask
            while pos > high:
                pos = (pos + step) & mask
    if pos != 0:
        raise ZstdError("FSE table spread did not close")
    nb, base = [0] * size, [0] * size
    for i in range(size):
        s = sym[i]
        ns = nxt[s]
        nxt[s] = ns + 1
        b = al - (ns.bit_length() - 1)
        nb[i] = b
        base[i] = (ns << b) - size
    return (sym, nb, base, al)


def fse_rle(symbol):
    return ([symbol], [0], [0], 0)


class _Rev:
    """Backward bitstream (zstd): reversed bytes read MSB-first after the end-marker bit."""
    __slots__ = ("R", "pos", "buf", "nb", "avail", "loaded", "lim")

    def __init__(self, data):
        if not data or data[-1] == 0:
            raise ZstdError("bitstream end marker missing")
        last = data[-1]
        bl = last.bit_length()
        n = len(data)
        self.R = bytes(data[::-1]) + bytes(8 - n % 8 if n % 8 else 0) + bytes(72)
        self.lim = len(self.R) - 16
        self.buf = last & ((1 << (bl - 1)) - 1)
        self.nb = bl - 1
        self.pos = 1
        self.loaded = bl - 1
        self.avail = (bl - 1) + 8 * (n - 1)

    def refill(self):
        if self.pos > self.lim:
            raise ZstdError("bitstream read past end")
        self.buf = ((self.buf & ((1 << self.nb) - 1)) << 64) | int.from_bytes(self.R[self.pos:self.pos + 8], "big")
        self.pos += 8
        self.nb += 64
        self.loaded += 64

    def read(self, n):
        if n == 0:
            return 0
        if self.nb < n:
            self.refill()
        self.nb -= n
        return (self.buf >> self.nb) & ((1 << n) - 1)

    def consumed(self):
        return self.loaded - self.nb


def fse_decode_weights(data, al_max=6):
    """Huffman weights, FSE coded, two interleaved states. Returns list of weights."""
    counts, al, used = fse_read_ncount(data, 255, al_max)
    sym, nbs, base, al = fse_build(counts, al)
    rv = _Rev(data[used:])
    s1, s2 = rv.read(al), rv.read(al)
    out = []
    while True:
        if len(out) > 254:
            raise ZstdError("too many Huffman weights")
        out.append(sym[s1])
        s1 = base[s1] + rv.read(nbs[s1])
        if rv.consumed() > rv.avail:
            out.append(sym[s2])
            break
        out.append(sym[s2])
        s2 = base[s2] + rv.read(nbs[s2])
        if rv.consumed() > rv.avail:
            out.append(sym[s1])
            break
    return out


# ------------------------------------------------------------------ Huffman
def huff_build(weights):
    """weights excl. the implied last one. Returns (table, maxbits) with table[i] = (symbol << 4) | codelen."""
    tot = sum(1 << (w - 1) for w in weights if w)
    if tot == 0:
        raise ZstdError("empty Huffman tree")
    mb = tot.bit_length()          # smallest power of two strictly above tot is 1 << mb
    rem = (1 << mb) - tot
    if rem & (rem - 1):
        raise ZstdError("Huffman weights do not complete a power of two")
    weights = list(weights) + [rem.bit_length()]
    if mb > 11:
        raise ZstdError("Huffman depth %d > 11" % mb)
    size = 1 << mb
    start, acc = {}, 0
    for w in range(1, mb + 1):
        start[w] = acc
        acc += sum(1 for x in weights if x == w) << (w - 1)
    if acc != size:
        raise ZstdError("Huffman table did not fill")
    tab = [0] * size
    for s, w in enumerate(weights):
        if w:
            a = start[w]
            n = 1 << (w - 1)
            e = (s << 4) | (mb + 1 - w)
            tab[a:a + n] = [e] * n
            start[w] = a + n
    return tab, mb


def huff_read_tree(buf):
    """Returns (table, maxbits, bytes_used)."""
    if not buf:
        raise ZstdError("empty Huffman header")
    h = buf[0]
    if h < 128:
        if h + 1 > len(buf):
            raise ZstdError("truncated FSE weights")
        w = fse_decode_weights(bytes(buf[1:1 + h]))
        used = 1 + h
    else:
        nw = h - 127
        nbytes = (nw + 1) // 2
        if 1 + nbytes > len(buf):
            raise ZstdError("truncated direct weights")
        w = []
        for b in buf[1:1 + nbytes]:
            w.append(b >> 4)
            w.append(b & 15)
        w = w[:nw]
        used = 1 + nbytes
    if any(x > 11 for x in w):
        raise ZstdError("Huffman weight above 11")
    tab, mb = huff_build(w)
    return tab, mb, used


def huff_stream(data, tab, mb, n):
    rv = _Rev(data)
    out = bytearray()
    ap = out.append
    mask = (1 << mb) - 1
    R, pos, lim = rv.R, rv.pos, rv.lim
    buf, nb, loaded = rv.buf, rv.nb, rv.loaded
    for _ in range(n):
        if nb < mb:
            if pos > lim:
                raise ZstdError("literal stream read past end")
            buf = ((buf & ((1 << nb) - 1)) << 64) | int.from_bytes(R[pos:pos + 8], "big")
            pos += 8
            nb += 64
            loaded += 64
        e = tab[(buf >> (nb - mb)) & mask]
        nb -= e & 15
        ap(e >> 4)
    if loaded - nb > rv.avail:
        raise ZstdError("literal stream over-read")
    return out


# ------------------------------------------------------------------ blocks
class _State:
    __slots__ = ("huff", "ll", "of", "ml", "rep")

    def __init__(self):
        self.huff = None
        self.ll = self.of = self.ml = None
        self.rep = [1, 4, 8]


_DEF = {}


def _default(kind):
    if kind not in _DEF:
        _DEF[kind] = {"ll": (LL_DEFAULT, 6), "ml": (ML_DEFAULT, 6), "of": (OF_DEFAULT, 5)}[kind]
    c, al = _DEF[kind]
    return fse_build(c, al)


def _literals(blk, st):
    """Returns (literals bytes-like, bytes consumed)."""
    b0 = blk[0]
    typ, sf = b0 & 3, (b0 >> 2) & 3
    if typ in (0, 1):
        if sf in (0, 2):
            size, hl = b0 >> 3, 1
        elif sf == 1:
            size, hl = (b0 >> 4) | (blk[1] << 4), 2
        else:
            size, hl = (b0 >> 4) | (blk[1] << 4) | (blk[2] << 12), 3
        if size > MAX_BLOCK:
            raise ZstdError("literals larger than a block")
        if typ == 0:
            if hl + size > len(blk):
                raise ZstdError("raw literals truncated")
            return blk[hl:hl + size], hl + size
        if hl + 1 > len(blk):
            raise ZstdError("rle literals truncated")
        return bytes([blk[hl]]) * size, hl + 1
    if sf == 0:
        hl, streams = 3, 1
    elif sf == 1:
        hl, streams = 3, 4
    elif sf == 2:
        hl, streams = 4, 4
    else:
        hl, streams = 5, 4
    if hl > len(blk):
        raise ZstdError("literals header truncated")
    x = int.from_bytes(blk[:hl], "little") >> 4
    bits = {3: 10, 4: 14, 5: 18}[hl]
    if hl == 3:
        bits = 10
    size, csize = x & ((1 << bits) - 1), (x >> bits) & ((1 << bits) - 1)
    if size > MAX_BLOCK or hl + csize > len(blk):
        raise ZstdError("compressed literals size out of range")
    body = blk[hl:hl + csize]
    if typ == 2:
        tab, mb, used = huff_read_tree(body)
        st.huff = (tab, mb)
        body = body[used:]
    else:
        if st.huff is None:
            raise ZstdError("treeless literals without a previous tree")
        tab, mb = st.huff
    if streams == 1:
        return bytes(huff_stream(bytes(body), tab, mb, size)), hl + csize
    if len(body) < 6:
        raise ZstdError("jump table truncated")
    s1, s2, s3 = struct.unpack("<3H", bytes(body[:6]))
    s4 = len(body) - 6 - s1 - s2 - s3
    if s4 < 1:
        raise ZstdError("jump table inconsistent")
    q = (size + 3) // 4
    sizes = [q, q, q, size - 3 * q]
    if sizes[3] < 0:
        raise ZstdError("literal sizes inconsistent")
    out, p = bytearray(), 6
    for ln, ns in zip((s1, s2, s3, s4), sizes):
        out += huff_stream(bytes(body[p:p + ln]), tab, mb, ns)
        p += ln
    return bytes(out), hl + csize


def _table(mode, kind, blk, pos, st, max_sym, max_al):
    if mode == 0:
        return _default(kind), pos
    if mode == 1:
        if pos >= len(blk):
            raise ZstdError("rle symbol missing")
        if blk[pos] > max_sym:
            raise ZstdError("rle symbol out of range")
        return fse_rle(blk[pos]), pos + 1
    if mode == 3:
        t = getattr(st, kind)
        if t is None:
            raise ZstdError("repeat table without a previous one")
        return t, pos
    counts, al, used = fse_read_ncount(blk[pos:], max_sym, max_al)
    return fse_build(counts, al), pos + used


def _block(blk, st, out, base):
    lits, p = _literals(blk, st)
    if p >= len(blk):
        raise ZstdError("sequences header missing")
    b = blk[p]
    p += 1
    if b == 0:
        out += lits
        return
    if b < 128:
        nseq = b
    elif b < 255:
        nseq = ((b - 128) << 8) + blk[p]
        p += 1
    else:
        nseq = blk[p] + (blk[p + 1] << 8) + 0x7F00
        p += 2
    if p >= len(blk):
        raise ZstdError("sequence modes missing")
    modes = blk[p]
    p += 1
    if modes & 3:
        raise ZstdError("reserved sequence mode bits set")
    st.ll, p = _table(modes >> 6, "ll", blk, p, st, 35, 9)
    st.of, p = _table((modes >> 4) & 3, "of", blk, p, st, 31, 8)
    st.ml, p = _table((modes >> 2) & 3, "ml", blk, p, st, 52, 9)
    lls, lln, llb, llal = st.ll
    ofs, ofn, ofb, ofal = st.of
    mls, mln, mlb, mlal = st.ml
    rv = _Rev(bytes(blk[p:]))
    R, pos, lim = rv.R, rv.pos, rv.lim
    buf, nb, loaded = rv.buf, rv.nb, rv.loaded
    if nb < 64:
        buf = ((buf & ((1 << nb) - 1)) << 64) | int.from_bytes(R[pos:pos + 8], "big")
        pos += 8
        nb += 64
        loaded += 64
    nb -= llal
    ll_st = (buf >> nb) & ((1 << llal) - 1)
    nb -= ofal
    of_st = (buf >> nb) & ((1 << ofal) - 1)
    nb -= mlal
    ml_st = (buf >> nb) & ((1 << mlal) - 1)
    rep0, rep1, rep2 = st.rep
    lp, n_lits, blk0 = 0, len(lits), len(out)
    for i in range(nseq):
        if nb < 100:
            if pos > lim:
                raise ZstdError("sequence stream read past end")
            buf = ((buf & ((1 << nb) - 1)) << 64) | int.from_bytes(R[pos:pos + 8], "big")
            pos += 8
            nb += 64
            loaded += 64
        oc = ofs[of_st]
        nb -= oc
        ov = (1 << oc) + ((buf >> nb) & ((1 << oc) - 1))
        mc = mls[ml_st]
        k = ML_BITS[mc]
        nb -= k
        ml = ML_BASE[mc] + ((buf >> nb) & ((1 << k) - 1))
        lc = lls[ll_st]
        k = LL_BITS[lc]
        nb -= k
        ll = LL_BASE[lc] + ((buf >> nb) & ((1 << k) - 1))
        if i != nseq - 1:
            k = lln[ll_st]
            nb -= k
            ll_st = llb[ll_st] + ((buf >> nb) & ((1 << k) - 1))
            k = mln[ml_st]
            nb -= k
            ml_st = mlb[ml_st] + ((buf >> nb) & ((1 << k) - 1))
            k = ofn[of_st]
            nb -= k
            of_st = ofb[of_st] + ((buf >> nb) & ((1 << k) - 1))
        if ov > 3:
            off = ov - 3
            rep0, rep1, rep2 = off, rep0, rep1
        else:
            if ll == 0:
                ov += 1
            if ov == 1:
                off = rep0
            elif ov == 2:
                off = rep1
                rep0, rep1 = rep1, rep0
            elif ov == 3:
                off = rep2
                rep0, rep1, rep2 = rep2, rep0, rep1
            else:
                off = rep0 - 1
                if off < 1:
                    raise ZstdError("repeat offset underflow")
                rep0, rep1, rep2 = off, rep0, rep1
        if ll:
            if lp + ll > n_lits:
                raise ZstdError("sequence literals overrun")
            out += lits[lp:lp + ll]
            lp += ll
        start = len(out) - off
        if start < base:
            raise ZstdError("match offset beyond frame start")
        if off >= ml:
            out += out[start:start + ml]
        else:
            chunk = bytes(out[start:])
            out += (chunk * (ml // off + 1))[:ml]
        if len(out) - blk0 > MAX_BLOCK:
            raise ZstdError("block expands beyond 128 KiB")
    if loaded - nb > rv.avail:
        raise ZstdError("sequence stream over-read")
    st.rep = [rep0, rep1, rep2]
    out += lits[lp:]


# ------------------------------------------------------------------ frames
def decode_frame(buf, pos, max_out, out, verify=True):
    """Decode one frame at buf[pos:] appending to bytearray `out`; returns the position after it. Any malformed input -> ZstdError."""
    try:
        return _decode_frame(buf, pos, max_out, out, verify)
    except (IndexError, struct.error, KeyError, ValueError, OverflowError, ZeroDivisionError) as e:
        raise ZstdError("malformed frame (%s)" % type(e).__name__)


def _decode_frame(buf, pos, max_out, out, verify):
    n = len(buf)
    if pos + 4 > n:
        raise ZstdError("truncated frame magic")
    magic = struct.unpack_from("<I", buf, pos)[0]
    if 0x184D2A50 <= magic <= 0x184D2A5F:
        if pos + 8 > n:
            raise ZstdError("truncated skippable frame")
        ln = struct.unpack_from("<I", buf, pos + 4)[0]
        if pos + 8 + ln > n:
            raise ZstdError("skippable frame overruns")
        return pos + 8 + ln
    if magic != MAGIC:
        raise ZstdError("not a zstd frame")
    pos += 4
    fhd = buf[pos]
    pos += 1
    fcs_flag, single, cksum, dflag = fhd >> 6, (fhd >> 5) & 1, (fhd >> 2) & 1, fhd & 3
    if fhd & 8:
        raise ZstdError("reserved frame header bit")
    window = None
    if not single:
        wd = buf[pos]
        pos += 1
        window = (1 << (10 + (wd >> 3))) + ((1 << (10 + (wd >> 3))) >> 3) * (wd & 7)
    if dflag:
        did = int.from_bytes(buf[pos:pos + (1, 2, 4)[dflag - 1]], "little")
        pos += (1, 2, 4)[dflag - 1]
        if did:
            raise ZstdError("dictionaries are not supported")
    fcs = None
    fl = (1 if single else 0, 2, 4, 8)[fcs_flag]
    if fl:
        fcs = int.from_bytes(buf[pos:pos + fl], "little")
        pos += fl
        if fcs_flag == 1:
            fcs += 256
    if single:
        window = fcs
    if window is None or window > MAX_WINDOW:
        raise ZstdError("window too large")
    if fcs is not None and len(out) + fcs > max_out:
        raise ZstdError("frame content size above the output bound")
    base = len(out)
    st = _State()
    while True:
        if pos + 3 > n:
            raise ZstdError("truncated block header")
        bh = buf[pos] | (buf[pos + 1] << 8) | (buf[pos + 2] << 16)
        pos += 3
        last, typ, size = bh & 1, (bh >> 1) & 3, bh >> 3
        if typ == 3:
            raise ZstdError("reserved block type")
        if size > MAX_BLOCK:
            raise ZstdError("block above 128 KiB")
        if typ == 1:
            if pos + 1 > n:
                raise ZstdError("truncated rle block")
            out += bytes([buf[pos]]) * size
            pos += 1
        else:
            if pos + size > n:
                raise ZstdError("truncated block")
            blk = memoryview(buf)[pos:pos + size]
            pos += size
            if typ == 0:
                out += blk
            else:
                _block(blk, st, out, base)
        if len(out) > max_out:
            raise ZstdError("output bound exceeded")
        if last:
            break
    if fcs is not None and len(out) - base != fcs:
        raise ZstdError("frame content size mismatch")
    if cksum:
        if pos + 4 > n:
            raise ZstdError("truncated checksum")
        if verify and struct.unpack_from("<I", buf, pos)[0] != xxh64(memoryview(out)[base:]) & 0xFFFFFFFF:
            raise ZstdError("content checksum mismatch")
        pos += 4
    return pos


def decode_all(buf, max_out=1 << 30, verify=True):
    out = bytearray()
    pos = 0
    while pos < len(buf):
        pos = decode_frame(buf, pos, max_out, out, verify)
    return bytes(out)
