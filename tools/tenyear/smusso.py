# Smooths the PC scenery: continuous light between neighbouring polygons and rounded polyline edges.
import numpy as np

def weld(P):
    """vertex index by position: (triangles, 3), unique positions"""
    q = np.round(P.reshape(-1, 3) * 100).astype(np.int64) + (1 << 20)     # (up to 10 km: 21 bits an axis)
    _, first, inv = np.unique(q[:, 0] << 42 | q[:, 1] << 21 | q[:, 2], return_index=True, return_inverse=True)
    return inv.reshape(-1, 3), P.reshape(-1, 3)[first].astype(float)

def face_normals(P):
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n[n[:, 1] < 0] *= -1                      # the winding in the file is not consistent
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None], np.linalg.norm(n, axis=1) / 2

def vertex_normals(P, solid, crease=50.0):
    """normal per triangle corner: average of the neighbours within the crease angle (all corner - neighbouring
    triangle pairs at once, in blocks)"""
    idx, _ = weld(P)
    n, area = face_normals(P)
    N = np.repeat(n[:, None], 3, 1)
    tris = np.nonzero(solid)[0]
    if not len(tris): return N
    limit = np.cos(np.radians(crease))
    vert, tri = idx[tris].ravel(), np.repeat(tris, 3)
    order = np.argsort(vert, kind='stable')                    # the corners grouped by vertex
    near = tri[order]
    start = np.r_[0, np.nonzero(np.diff(vert[order]))[0] + 1]
    size = np.diff(np.r_[start, len(order)])
    group = np.repeat(np.arange(len(start)), size)
    of, begin = size[group], start[group]                      # per corner: how many neighbours and from where
    ends = np.cumsum(of)
    out = np.zeros((len(order), 3))
    lo = 0
    while lo < len(order):                                     # about 2 million pairs at a time
        hi = max(lo + 1, int(np.searchsorted(ends, ends[lo] - of[lo] + 2_000_000, side='right')))
        m = of[lo:hi]
        corner = np.repeat(np.arange(hi - lo), m)
        other = near[np.arange(m.sum()) - np.repeat(np.cumsum(m) - m, m) + np.repeat(begin[lo:hi], m)]
        me = near[lo:hi][corner]
        keep = np.einsum('ij,ij->i', n[other], n[me]) > limit
        corner, other = corner[keep], other[keep]
        w = n[other] * area[other, None]
        for k in range(3): out[lo:hi, k] = np.bincount(corner, w[:, k], hi - lo)
        lo = hi
    length = np.linalg.norm(out, axis=1)
    good = length > 1e-9
    at = order[good]                                           # (angolo = 3 * posto in tris + k)
    N[tris[at // 3], at % 3] = out[good] / length[good, None]
    return N

def subdivide(P, U, tid, solid, move_limit=0.3):
    """one step: each triangle in four. New points lie on a curve along the edges that show
    (texture change or fold), at the middle elsewhere; only when the edge belongs to two triangles, so that
    no cracks open"""
    idx, pos = weld(P)
    n, _ = face_normals(P)
    # the edges: each one's triangles, in order of appearance
    ea, eb = idx.ravel(), idx[:, [1, 2, 0]].ravel()
    lo, hi = np.minimum(ea, eb), np.maximum(ea, eb)
    real = lo != hi
    keys, first, which = np.unique((lo[real].astype(np.int64) << 32) | hi[real], return_index=True, return_inverse=True)
    of_tri = np.repeat(np.arange(len(P)), 3)[real]
    order = np.argsort(which, kind='stable')
    ts = of_tri[order]
    start = np.r_[0, np.nonzero(np.diff(which[order]))[0] + 1]
    count = np.diff(np.r_[start, len(order)])
    head = np.repeat(ts[start], count)                        # the first triangle of each edge
    solid_all = np.logical_and.reduceat(solid[ts], start)
    seam = np.logical_or.reduceat(tid[ts] != tid[head], start)
    dot = np.einsum('ij,ij->i', n[head], n[ts])
    dot[start] = np.inf                                       # (the first with itself does not count)
    fold = np.minimum.reduceat(dot, start) < np.cos(np.radians(25))
    seen = np.nonzero((count >= 2) & solid_all & (seam | fold))[0]
    seen = seen[np.argsort(first[seen], kind='stable')]
    ka, kb = (keys >> 32).astype(int), (keys & 0xffffffff).astype(int)
    feature = {}
    for a, b in zip(ka[seen].tolist(), kb[seen].tolist()):
        feature.setdefault(a, []).append(b); feature.setdefault(b, []).append(a)
    def onward(a, b):
        """the vertex carrying the line on past a, coming from b (turning under 50 degrees)"""
        d = pos[a] - pos[b]; d /= np.linalg.norm(d) + 1e-12
        best, at = np.cos(np.radians(50)), None
        for c in feature.get(a, ()):
            if c == b: continue
            e = pos[c] - pos[a]; k = float(d @ e / (np.linalg.norm(e) + 1e-12))
            if k > best: best, at = k, c
        return at
    mid = (pos[ka] + pos[kb]) / 2
    for i in seen.tolist():                                   # only the edges that show are curved
        a, b = int(ka[i]), int(kb[i])
        p, q = onward(a, b), onward(b, a)
        if p is None and q is None: continue
        length = np.linalg.norm(pos[b] - pos[a])
        va = pos[p] if p is not None else 2 * pos[a] - pos[b]
        vb = pos[q] if q is not None else 2 * pos[b] - pos[a]
        # far neighbours must not pull the curve
        if p is not None: va = pos[a] + (va - pos[a]) * min(1.0, length / (np.linalg.norm(va - pos[a]) + 1e-12))
        if q is not None: vb = pos[b] + (vb - pos[b]) * min(1.0, length / (np.linalg.norm(vb - pos[b]) + 1e-12))
        delta = (pos[a] + pos[b] - va - vb) / 16
        size = np.linalg.norm(delta)
        if size > move_limit: delta *= move_limit / size
        mid[i] = mid[i] + delta
    m = P.astype(float).reshape(-1, 3).copy()                 # (zero-length edge: its vertex)
    m[real] = mid[which]
    m = m.reshape(-1, 3, 3)
    mu = (U + U[:, [1, 2, 0]]) / 2
    def four(v, m):
        return np.stack([np.stack(t, 1) for t in ((v[:, 0], m[:, 0], m[:, 2]), (m[:, 0], v[:, 1], m[:, 1]),
                                                  (m[:, 2], m[:, 1], v[:, 2]), (m[:, 0], m[:, 1], m[:, 2]))], 1)
    outP, outU = four(P.astype(float), m), four(U.astype(float), mu.astype(float))
    parent = np.repeat(np.arange(len(P)), 4)
    return outP.reshape(-1, 3, 3), outU.reshape(-1, 3, U.shape[2]), tid[parent], solid[parent]

def smooth(P, U, tid, solid, steps=2):
    for _ in range(steps): P, U, tid, solid = subdivide(P, U, tid, solid)
    return P, U, tid, solid
