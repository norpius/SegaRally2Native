# Reads a .mdl car model of Sega Rally 2 PC (10 Year Championship).
# File = head (0x20: size, 0x20, size-0x20) then a chain of 32-byte blocks:
#   [descriptor slot][N vertices of 32 bytes: pos 3f, normal 3f, uv 2f][u16 indices, triangles]
import struct, math, numpy as np

def _is_vertex(r):
    f = struct.unpack('<8f', r)
    if not all(math.isfinite(x) for x in f): return False
    return abs(math.sqrt(f[3]**2 + f[4]**2 + f[5]**2) - 1) < 0.03 and max(abs(x) for x in f[:3]) < 60

def leggi(path):
    d = open(path, 'rb').read()
    tot, off, size = struct.unpack_from('<3I', d, 0)
    n = (len(d) - off) // 32
    kind = [_is_vertex(d[off + 32 * i: off + 32 * i + 32]) for i in range(n)]
    blocchi, i = [], 0
    while i < n:
        # descriptor slot (not a vertex), then vertices, then indices (not vertices) up to the next descriptor
        j = i + 1
        while j < n and kind[j]: j += 1
        nv = j - (i + 1)
        k = j
        while k < n and not kind[k]: k += 1     # indices + the next block's descriptor
        blocchi.append((i, nv, j, k))
        i = k
    return d, off, blocchi

def mesh(path):
    """[(descriptor32, vertices (n,8) f4, triangles (m,3))] per block"""
    d, off, bl = leggi(path)
    out = []
    for i, nv, j, k in bl:
        desc = d[off + 32 * i: off + 32 * i + 32]
        v = np.frombuffer(d, '<f4', nv * 8, off + 32 * (i + 1)).reshape(nv, 8)
        raw = np.frombuffer(d, '<u2', (k - 1 - j) * 16, off + 32 * j) if k - 1 > j else np.zeros(0, '<u2')
        t = raw[:len(raw) - len(raw) % 3].reshape(-1, 3)
        t = t[(t < nv).all(1) & (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2])]
        out.append((desc, v, t))
    return out


def mesh(path):
    """Reads the blocks from the descriptors at the end of the file (as in the stages): [vb, ib, head, nverts, nidx, 1, 10],
    same names as before: [(descriptor32, vertices (n,8) f4, triangles (m,3))], in the order the vertices appear"""
    d = open(path, 'rb').read()
    out = []
    for o in range(0x20, len(d) - 31, 32):
        vb, ib, testa, nv, ni, one, ten = struct.unpack_from('<7I', d, o)
        if one == 1 and ten == 10 and 0x20 <= vb < ib < len(d) and 0 < nv < 70000 and 0 < ni < 200000 \
                and vb + 32 * nv <= len(d) and ib + 2 * ni <= len(d):
            v = np.frombuffer(d, '<f4', nv * 8, vb).reshape(nv, 8)
            t = np.frombuffer(d, '<u2', ni - ni % 3, ib).reshape(-1, 3)
            t = t[(t < nv).all(1)]
            out.append((vb, d[testa:testa + 32], v, t))
    out.sort(key=lambda b: b[0])
    return [(b[1], b[2], b[3]) for b in out]
