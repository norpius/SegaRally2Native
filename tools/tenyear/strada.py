# Converts a PC stage's road into the arcade's collision format, as
# a patch of the banked CROM that puts it in DESERT's place.
#   python strada.py <PC stage folder> <banked_crom.bin> <patch.bin>
import struct, sys, os, math
import numpy as np

SECTORS, SUB, HALF = 256, 2, 20.0     # 256 cells; each SUB slices along the driving direction
# 14 lanes, 7 a side: 5 up to the wall, 2 beyond (wall). The wall's distance varies along the track.
LANES, INSIDE = 14, 5
W_MIN, W_MAX, W_START = 4.5, 17.0, 2.4              # least and greatest wall distance from the centre

def lanes(w, far):
    """distances from the centre of one side's lane edges, with the wall at w"""
    return [1.8, 3.6, 3.6 + (w - 3.6) / 3, 3.6 + (w - 3.6) * 2 / 3, w, (w + far) / 2, far]
# polygons and lists: from MOUNTAIN's space to DESERT's cells
FREE = 0x10d7670
HDR = 0x1000000 + 0x52edec            # Desert: {256, riquadri, poligoni}

def pc_ground(folder):
    """the ground triangles: 32-byte records {kind, ?, vertices, indices, ...}"""
    name = os.path.basename(os.path.normpath(folder))
    d = open(os.path.join(folder, name + '.dat'), 'rb').read()
    def records(first):
        tris, edge, code = [], [], []
        for o in range(first, len(d) - 31, 32):
            fl, _, vb, ib = struct.unpack_from('<IfII', d, o)
            if fl >> 24 in (4, 0x84) and 0x20 < vb <= ib < len(d) - 6:
                v = [struct.unpack_from('<3f', d, vb + 32 * k) for k in struct.unpack_from('<3H', d, ib) if vb + 32 * k + 32 <= len(d)]
                if len(v) == 3: tris.append(v); edge.append(fl >> 24 == 0x84); code.append(fl & 15)     # 0x84: track edge
        return tris, edge, code
    # the records do not start at the same place in every file: the alignment finding most is taken
    tris, edge, code = max((records(k) for k in range(0, 32, 4)), key=lambda r: len(r[0]))
    assert tris, 'no ground triangle in the .dat'
    T = np.array(tris)
    ok = np.isfinite(T).all((1, 2)) & (np.abs(T) < 20000).all((1, 2)) & (np.linalg.norm(T - np.roll(T, 1, 1), axis=2).max(1) < 80)
    T, pc_ground.edge = T[ok], np.array(edge)[ok]
    pc_ground.code = np.array(code)[ok]     # fondo, come in arcade: 0 1 asfalto, 2 3 terra, 8 pave', a b neve
    lin = open(os.path.join(folder, name + '.lin'), 'rb').read()
    n = struct.unpack_from('<I', lin, 4)[0]
    path = np.array([struct.unpack_from('<4f', lin, 8 + 16 * i) for i in range(n)])[:, [0, 2]].astype(float)
    return T, path

def mover(path):
    """turn and shift (no mirroring): PC start -> arcade DESERT start, heading +z"""
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    at = lambda q: np.array([np.interp(q % s[-1], s, loop[:, 0]), np.interp(q % s[-1], s, loop[:, 1])])
    p0 = at(0); f = at(6) - at(-6); f /= np.linalg.norm(f)
    R = np.array([[f[1], -f[0]], [f[0], f[1]]])
    return lambda xz: (xz - p0) @ R.T + np.array([0.0, 15.32])

def placement(ground, path):
    """for the scenery: the same move and the PC height that is zero in the game"""
    move = mover(path)
    p0 = path[0]
    T = ground
    first = min(T.reshape(-1, 3), key=lambda v: (v[0] - p0[0]) ** 2 + (v[2] - p0[1]) ** 2)[1]
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    q = (-0.5 * s[-1] / SECTORS) % s[-1]     # the first section, as in main
    x, z = np.interp(q, s, loop[:, 0]), np.interp(q, s, loop[:, 1])
    best = None
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    den = (b[:, 2] - c[:, 2]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 2] - c[:, 2])
    ok = np.abs(den) > 1e-6
    a, b, c, den = a[ok], b[ok], c[ok], den[ok]
    w0 = ((b[:, 2] - c[:, 2]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (z - c[:, 2])) / den
    w1 = ((c[:, 2] - a[:, 2]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (z - c[:, 2])) / den
    w2 = 1 - w0 - w1
    hit = np.minimum(np.minimum(w0, w1), w2) >= -1e-4
    ys = (w0 * a[:, 1] + w1 * b[:, 1] + w2 * c[:, 1])[hit]
    return move, float(ys[np.argmin(np.abs(ys - first))]) if len(ys) else float(first)

# Navigator arrows: (first word, sound) of each sign, taken from the original courses' lists.
# No course uses h_left and k_left: right drawing, mid_left's voice.
NOTES_AT = 0x0E52E8                     # DESERT's list in the program ROM
SIGN = {'easy_left': (5, 3, 252), 'easy_right': (7, 3, 259), 'mid_left': (26, 3, 325), 'mid_right': (28, 3, 276),
        'h_left': (8, 3, 325), 'h_right': (9, 3, 297), 'k_left': (12, 3, 325), 'k_right': (14, 4, 299),
        'long_easy_left': (19, 3, 256), 'long_easy_right': (20, 3, 270),
        'long_mid_left': (23, 3, 326), 'long_mid_right': (24, 3, 277)}

def curves(path):
    """[(track point 0..255, sign)] from the bends of the racing line"""
    move = mover(path)
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    L = s[-1]
    at = lambda q: move(np.array([np.interp(q % L, s, loop[:, 0]), np.interp(q % L, s, loop[:, 1])]))
    D = 3.0
    q = np.arange(0, L, D)
    f = np.array([at(x + 10) - at(x - 10) for x in q]); f /= np.linalg.norm(f, axis=1, keepdims=True)
    g = np.roll(f, -1, 0)
    turn = np.arctan2(g[:, 0] * f[:, 1] - g[:, 1] * f[:, 0], (f * g).sum(1))     # > 0: a destra
    side = np.where(np.abs(turn) > D / 160, np.sign(turn), 0)
    found, i, n = [], 0, len(q)
    while i < n:
        if not side[i]: i += 1; continue
        j = i
        while j < n and side[j] == side[i]: j += 1
        angle = abs(np.degrees(turn[i:j].sum())); length = (j - i) * D
        if angle >= 18:
            kind = 'easy' if angle < 40 else 'mid' if angle < 70 else 'h' if angle < 115 else 'k'
            if length > 90 and kind in ('easy', 'mid'): kind = 'long_' + kind
            point = int(q[i] / L * SECTORS - 5) % SECTORS          # called some sixty metres ahead
            found.append((point, kind + ('_right' if side[i] > 0 else '_left'), angle))
        i = j
    found.sort()
    spaced = []
    for c in found:
        if spaced and c[0] - spaced[-1][0] < 5:
            if c[2] > spaced[-1][2]: spaced[-1] = (spaced[-1][0], c[1], c[2])
        else: spaced.append(c)
    while len(spaced) > 24: spaced.remove(min(spaced, key=lambda c: c[2]))
    return [(p, name) for p, name, _ in spaced]

def scenery(folder, move, y0):
    """steep triangles of the drawn scenery (fences, signs, slopes, trunks)"""
    import stage
    _, T, tid, tex = stage.load(folder, gates=True)   # with the start banners and the arches: they are solid
    P = T[:, :, :3].copy(); P[:, :, [0, 2]] = move(P[:, :, [0, 2]]); P[:, :, 1] -= y0
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]); size = np.linalg.norm(n, axis=1)
    steep = (size > 1e-4) & (np.abs(n[:, 1]) < 0.55 * size)
    # start banners and arches: slanted panels, counted even if less steep (only the flat ones are not)
    steep |= (size > 1e-4) & (tid >= stage.load.gate_tex) & (np.abs(n[:, 1]) < 0.9 * size)
    return P[steep], T[steep][:, :, 6:8], tid[steep], tex

def first_hit(S, origin, direction, limit):
    """distance of the first opaque point of the scenery along the horizontal ray"""
    P, UV, tid, tex, lo, hi = S
    end = origin + direction * limit
    near = np.nonzero((lo <= np.maximum(origin, end)).all(1) & (hi >= np.minimum(origin, end)).all(1))[0]
    if not len(near): return limit
    a = P[near, 0]; e1 = P[near, 1] - a; e2 = P[near, 2] - a
    h = np.cross(direction, e2); det = (e1 * h).sum(1); ok = np.abs(det) > 1e-9
    a, e1, e2, h, det, near = a[ok], e1[ok], e2[ok], h[ok], det[ok], near[ok]
    q = origin - a; u = (q * h).sum(1) / det
    r = np.cross(q, e1); v = (r @ direction) / det; t = (e2 * r).sum(1) / det
    hit = np.nonzero((u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1.0) & (t < limit))[0]
    for k in hit[np.argsort(t[hit])]:
        i = near[k]; uv = UV[i, 0] * (1 - u[k] - v[k]) + UV[i, 1] * u[k] + UV[i, 2] * v[k]
        image = tex[tid[i]]; th, tw = image.shape[:2]
        if image[int(np.floor(uv[1] * th)) % th, int(np.floor(uv[0] * tw)) % tw, 3] > 100: return float(t[k])
    return limit

def superfici(folder, move):
    """function (x, z, height) -> ground code written in the PC file under that point (0x84 edges have none)"""
    T = pc_ground(folder)[0]
    strade = ~pc_ground.edge
    T, code = T[strade], pc_ground.code[strade]
    A, Y = move(T[:, :, [0, 2]].copy()), T[:, :, 1]
    lo, hi = A.min(1), A.max(1)
    def codice(p, quota):
        best = None
        for i in np.nonzero(((lo <= p) & (p <= hi)).all(1))[0]:
            a, b, c = A[i]
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9: continue
            w0 = ((b[1] - c[1]) * (p[0] - c[0]) + (c[0] - b[0]) * (p[1] - c[1])) / den
            w1 = ((c[1] - a[1]) * (p[0] - c[0]) + (a[0] - c[0]) * (p[1] - c[1])) / den
            w = np.array([w0, w1, 1 - w0 - w1])
            if w.min() < -0.01: continue
            dy = abs(w @ Y[i] - quota)
            if best is None or dy < best[0]: best = (dy, int(code[i]))
        return -1 if best is None else best[1]
    return codice

def main(folder, crom, out):
    T, path = pc_ground(folder)
    b = open(crom, 'rb').read()
    u = lambda a: struct.unpack_from('>I', b, a)[0]
    off = lambda p: 0x1000000 + (p - 0xff000000)
    assert u(HDR) == SECTORS
    quads_at, polys_at = off(u(HDR + 4)), off(u(HDR + 8))

    # racing line cut in 256 equal sections
    loop = np.vstack([path, path[:1]])
    seg = np.linalg.norm(np.diff(loop, axis=0), axis=1); s = np.r_[0, np.cumsum(seg)]; L = s[-1]
    at = lambda q: np.array([np.interp(q % L, s, loop[:, 0]), np.interp(q % L, s, loop[:, 1])])

    move = mover(path)
    T = T.copy(); T[:, :, [0, 2]] = move(T[:, :, [0, 2]])

    cells = {}
    for i, t in enumerate(T):
        lo, hi = t[:, [0, 2]].min(0) // 10, t[:, [0, 2]].max(0) // 10
        for x in range(int(lo[0]), int(hi[0]) + 1):
            for z in range(int(lo[1]), int(hi[1]) + 1): cells.setdefault((x, z), []).append(i)
    def height(x, z, ref):
        best = None
        for i in cells.get((int(x // 10), int(z // 10)), ()):
            a, bb, c = T[i]
            den = (bb[2] - c[2]) * (a[0] - c[0]) + (c[0] - bb[0]) * (a[2] - c[2])
            if abs(den) < 1e-6: continue
            w0 = ((bb[2] - c[2]) * (x - c[0]) + (c[0] - bb[0]) * (z - c[2])) / den
            w1 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / den
            w2 = 1 - w0 - w1
            if min(w0, w1, w2) < -1e-4: continue
            y = w0 * a[1] + w1 * bb[1] + w2 * c[1]
            if best is None or abs(y - ref) < abs(best - ref): best = y
        return best

    # height along the line, following continuity
    step = L / SECTORS
    start = np.array([0.0, 15.32])
    first = min((v for v in T.reshape(-1, 3)), key=lambda v: (v[0] - start[0]) ** 2 + (v[2] - start[1]) ** 2)[1]
    line, y, missing = [], first, 0
    for i in range(SECTORS):
        c = move(at((i - 0.5) * step)); h = height(c[0], c[1], y)
        if h is None: missing += 1
        else: y = h
        line.append(y)
    y0 = line[0]
    assert abs(y0 - placement(pc_ground(folder)[0], pc_ground(folder)[1])[1]) < 0.05, 'different start height'

    # per slice: centre, right side, curvature and centre height
    N_ROWS = SECTORS * SUB
    rows, ref = [], y0
    for i in range(N_ROWS):
        q = (i / SUB - 0.5) * step
        c = move(at(q)); d = move(at(q + 8)) - move(at(q - 8)); d /= np.linalg.norm(d)
        side = np.array([d[1], -d[0]])
        e = move(at(q + 14)) - move(at(q)); g = move(at(q)) - move(at(q - 14))
        turn = math.atan2(g[0] * e[1] - g[1] * e[0], g @ e)       # so that the inside of bends does not fold over
        radius = 14 / abs(turn) if abs(turn) > 1e-3 else 1e9
        h = height(c[0], c[1], ref)
        if h is not None: ref = h
        rows.append((c, d, side, radius, (e - g) @ side > 0, ref))

    # wall distance on both sides: the first drawn obstacle at car height, or rising ground
    P_, UV_, tid_, tex_ = scenery(folder, move, y0)
    S = (P_, UV_, tid_, tex_, P_.min(1), P_.max(1))
    W = np.full((2, N_ROWS), W_MAX)
    for i, (c, d, side, radius, inner_positive, yc) in enumerate(rows):
        for s_, sign in enumerate((-1, 1)):
            out_ = np.array([side[0], 0, side[1]]) * sign
            for along in (-2.0, 2.0):
                o = c + d * along
                base = height(o[0], o[1], yc)
                base = (yc if base is None else base) - y0
                for up in (0.45, 0.8, 1.15):
                    W[s_, i] = min(W[s_, i], first_hit(S, np.array([o[0], base + up, o[1]]), out_, W[s_, i]))
            ground = yc
            for l in np.arange(3.0, W[s_, i], 0.75):
                p = c + side * sign * l; h = height(p[0], p[1], ground)
                if h is None: continue
                if h - ground > 0.45 or h - yc > 1.4 or ground - h > 1.5: W[s_, i] = l; break
                ground = h
    # holes and lone points removed, then the wall changes no more than 2.5 m from a slice to the next
    # at the start the advertising banners are ~3 m from the centre: the wall may come closer than the minimum there
    # (and without the 0.6 m margin: the car stops ~0.3 m from the banner instead of a metre)
    zona = np.arange(-3, 4) % N_ROWS
    basso = np.full(N_ROWS, W_MIN); basso[zona] = W_START
    margine = np.full(N_ROWS, 0.6); margine[zona] = -0.1
    W = np.clip(W - margine, basso, W_MAX)
    W = np.median([np.roll(W, k, 1) for k in (-2, -1, 0, 1, 2)], 0)
    for _ in range(8):
        W = np.minimum(W, np.minimum(np.roll(W, 1, 1), np.roll(W, -1, 1)) + 2.5)

    # where two parts of the lap run side by side (two-carriageway bridge), each reaches half way:
    # else one's grid and walls end up on the other
    F = np.full((2, N_ROWS), 22.0)
    C = np.array([r[0] for r in rows]); k = np.arange(N_ROWS)
    for i, (c, d, side, *_) in enumerate(rows):
        lontane = np.minimum(np.abs(k - i), N_ROWS - np.abs(k - i)) * step / SUB > 100
        v = C[lontane] - c
        lato, avanti = v @ side, v @ d
        for s_, sign in enumerate((-1, 1)):
            vicine = (np.abs(avanti) < 12) & (lato * sign > 0) & (lato * sign < 44)
            if vicine.any(): F[s_, i] = max(W_MIN + 2, (lato * sign)[vicine].min() / 2 - 0.2)
    for _ in range(12):
        F = np.minimum(F, np.minimum(np.roll(F, 1, 1), np.roll(F, -1, 1)) + 2.5)
    if (F < 22).any(): print('tratti affiancati: larghezza limitata in %d fette' % (F < 22).any(0).sum())

    # grid: (SECTORS * SUB) slices x (LANES + 1) points
    V = np.zeros((N_ROWS, LANES + 1, 3)); holes = 0
    mid = LANES // 2
    ref = y0
    for i, (c, d, side, radius, inner_positive, yc) in enumerate(rows):
        offs = [0.0] * (LANES + 1)
        for s_, sign in enumerate((-1, 1)):
            far, w = F[s_, i], min(W[s_, i], F[s_, i] - 2)
            if (sign > 0) == inner_positive:
                far = min(far, max(8.0, 0.85 * radius)); w = min(w, far - (3 if far >= 8 else 2))
            for k, l in enumerate(lanes(w, far)): offs[mid + sign * (k + 1)] = sign * l
        h = height(c[0], c[1], ref)
        if h is not None: ref = h
        for js in (range(mid, LANES + 1), range(mid - 1, -1, -1)):   # from the centre outwards
            near = ref
            for j in js:
                x, z = c + side * offs[j]
                h = height(x, z, near)
                if h is None or abs(h - near) > 4: h = near; holes += 1
                else: near = h
                V[i, j] = (x, h - y0, z)

    # slices are ~11 m long and cells flat: on crests (steep climbs, e.g. 9_2) the drawn road rose
    # above the chord between two slices and the car sank in it. Each vertex rises by the largest excess measured
    # at 1/4, 1/2 and 3/4 of its two sides (in dips the car stays a little above: better than under)
    lift = np.zeros((N_ROWS, LANES + 1))
    for i in range(N_ROWS):
        for j in range(LANES + 1):
            a, bq = V[i, j], V[(i + 1) % N_ROWS, j]
            for f in (0.25, 0.5, 0.75):
                x, z = a[0] + f * (bq[0] - a[0]), a[2] + f * (bq[2] - a[2])
                chord = a[1] + f * (bq[1] - a[1])
                h = height(x, z, chord + y0)
                if h is None: continue
                e = h - y0 - chord
                if 0 < e < 0.4:
                    lift[i, j] = max(lift[i, j], e); lift[(i + 1) % N_ROWS, j] = max(lift[(i + 1) % N_ROWS, j], e)
    V[:, :, 1] += lift
    print('creste: caselle alzate %d, al massimo %.2f m (media %.3f m al centro)' % ((lift > 0.02).sum(), lift.max(), lift[:, mid].mean()))

    # each cell's surface (low nibble of the attribute: sound, grip, vibration), read from the PC file
    sotto = superfici(folder, move)
    centro = (V + np.roll(V, -1, 0))[:, :-1] / 4 + (V + np.roll(V, -1, 0))[:, 1:] / 4
    A = np.array([[sotto(c[[0, 2]], c[1] + y0) for c in riga] for riga in centro])
    # off the ground: as the cell nearest the centre; then lone cells removed (most frequent of 5)
    for j in list(range(mid - 1, -1, -1)) + list(range(mid, LANES)):
        vicina = j + 1 if j < mid else max(j - 1, mid - 1)
        A[:, j] = np.where(A[:, j] < 0, A[:, vicina], A[:, j])
    A = np.where(A < 0, 2, A)
    # 7_2 (RED CANYON) has dark mud with code C: the arcade does not know it (0 1 2 3 4 6 8 A B) and there the game
    # raises no smoke or clods. Lacking data, gravel (2): its grip and sound, and there is smoke
    ignoto = np.isin(A, (12, 13, 14, 15))     # (the ROM's grip table has 0-D: 4 WATER, 6 DIRT, C WET; C and D without smoke)
    if ignoto.any(): print('fondo: codici sconosciuti %s trattati come terra (%d caselle)' % (sorted(set(A[ignoto].tolist())), ignoto.sum())); A[ignoto] = 2
    conta = np.stack([sum(np.roll(A == c, k, 0) for k in (-2, -1, 0, 1, 2)) + 0.5 * (A == c) for c in range(16)])
    A = conta.argmax(0)
    if (A == 4).any():     # for testing: where the puddle cells are (cell centre, slice, lane)
        np.savetxt(out + '.pozze', [(centro[i, j][0], centro[i, j][2], i // SUB, j) for i, j in zip(*np.nonzero(A == 4))], fmt='%.2f')
    for cod, nome in ((4, 'pozzanghera'), (6, 'fango')):
        if (A == cod).any(): print('%s (codice %d): %d caselle in %d fette, corsie %s' % (nome, cod, (A == cod).sum(), (A == cod).any(1).sum(), sorted(set(np.nonzero((A == cod).any(0))[0].tolist()))))
    valori, quanti = np.unique(A[:, mid - 2:mid + 2], return_counts=True)
    print('ground under the wheels:', ', '.join('%X: %.0f%%' % (v, 100 * q / quanti.sum()) for v, q in zip(valori, quanti)))

    walls = 0
    tris, sector = [], []
    vid = lambda i, j: (i % N_ROWS) * (LANES + 1) + j
    P = V.reshape(-1, 3)
    for i in range(N_ROWS):
        for j in range(LANES):
            a, bb, c, d = vid(i, j), vid(i, j + 1), vid(i + 1, j + 1), vid(i + 1, j)
            for t in ((a, bb, c), (a, c, d)):
                x0, x1, x2 = P[list(t)]
                if (x1[0] - x0[0]) * (x2[2] - x0[2]) - (x1[2] - x0[2]) * (x2[0] - x0[0]) < 0: t = (t[0], t[2], t[1])
                tris.append(t); sector.append(i)
    N = np.zeros_like(P); edges = {}
    for k, t in enumerate(tris):
        x0, x1, x2 = P[list(t)]; n = np.cross(x1 - x0, x2 - x0)
        if n[1] < 0: n = -n
        for v in t: N[v] += n
        for e in range(3): edges.setdefault(frozenset((t[e], t[(e + 1) % 3])), []).append(k)
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12
    N[np.linalg.norm(N, axis=1) < 0.5] = (0, 1, 0)

    polys = bytearray()
    for k, t in enumerate(tris):
        x = P[list(t)]; c = x.mean(0); r2 = ((x - c) ** 2).sum(1).max()
        four = [t[0], t[1], t[2], t[0]]
        nb = [next((o for o in edges[frozenset((t[e], t[(e + 1) % 3]))] if o != k), -1) for e in range(3)]
        w = struct.pack('>4f', *c, r2)
        w += b''.join(struct.pack('>3f', *P[v]) for v in four)
        w += b''.join(struct.pack('>3f', *N[v]) for v in four)
        # per side the height along it: y(t) = a t^3 + b t^2 + c t + d (the fourth = the first)
        w += b''.join(struct.pack('>4f', 0, 0, P[t[(e + 1) % 3]][1] - P[t[e]][1], P[t[e]][1]) for e in (0, 1, 2, 0))
        w += bytes(24 * 4)
        lane = (k // 2) % LANES
        # wall: the lanes past the distance found, continuous over the whole track
        edge = lane < mid - INSIDE or lane >= mid + INSIDE
        walls += edge
        w += bytes(8)
        w += struct.pack('>4i', nb[0], nb[1], nb[2], nb[0]) + struct.pack('>2I', (k << 16) | (0x8000 if edge else int(A[k // (2 * LANES), lane])), 0)
        assert len(w) == 304
        polys += w

    lists_at = FREE + len(polys)
    lists, quads, per = bytearray(), bytearray(), 2 * LANES * SUB
    for i in range(SECTORS):
        mine = [s * per + j for s in (i, (i + 1) % SECTORS, (i - 1) % SECTORS) for j in range(per)]
        ptr = 0xff000000 + (lists_at + len(lists) - 0x1000000)
        lists += struct.pack(f'>{len(mine)}I', *mine) + b'\xff' * 4
        a, bb = V[i * SUB], V[(i + 1) % SECTORS * SUB]
        pts = [a[0], bb[0], bb[LANES], a[LANES], a[0]]
        quads += b''.join(struct.pack('>2f', p[0], p[2]) for p in pts) + struct.pack('>I', ptr)
    end = lists_at + len(lists)
    limit = quads_at
    assert end <= limit, ('does not fit', hex(end), hex(limit))

    # per section the three lines (nx, nz, d) the game uses for progress and wrong way:
    # fine tratto (verso avanti), bordo sinistro e bordo destro (verso fuori)
    lines = b''
    for i in range(SECTORS):
        a, bb = V[i * SUB], V[(i + 1) % SECTORS * SUB]
        p0, p1, p2, p3 = (p[[0, 2]] for p in (a[0], bb[0], bb[LANES], a[LANES]))
        for u1, u2, sign in ((p1, p2, 1), (p0, p1, 1), (p3, p2, -1)):
            e = u2 - u1; n = sign * np.array([-e[1], e[0]]) / np.linalg.norm(e)
            lines += struct.pack('>3f', n[0], n[1], -(n @ u1))
    import frecce                       # the PC game's calls (<stage>.nav)
    called = frecce.chiamate(folder)
    notes = frecce.blocco(called)
    print('frecce:', ' '.join(f'{p}:{n}' for p, n in called))

    print('wall polygons', walls)
    with open(out, 'wb') as f2:
        f2.write(struct.pack('<II', 0x80000000 | NOTES_AT, len(notes)) + notes)     # high bit: program ROM
        for at_, data in ((FREE, bytes(polys) + bytes(lists)), (quads_at, bytes(quads)),
                          (HDR + 8, struct.pack('>I', 0xff000000 + (FREE - 0x1000000))), (HDR + 12, lines)):
            f2.write(struct.pack('<II', at_, len(data)) + data)
    np.save(out + '.npy', V)
    np.savetxt(out + '.linea', V[::SUB, mid][:, [0, 2]], fmt='%.2f')
    print('wall, distance from centre: left %.1f (min %.1f), right %.1f (min %.1f)' %
          (np.median(W[0]), W[0].min(), np.median(W[1]), W[1].min()))
    print(f'lunghezza {L:.0f} m, poligoni {len(tris)}, altezze {V[:, :, 1].min():.1f}..{V[:, :, 1].max():.1f}, '
          f'tratti senza terreno {missing}, punti fuori terreno {holes} su {N_ROWS * (LANES + 1)}, spazio libero {limit - end} byte')

if __name__ == "__main__":
    main(*sys.argv[1:4])
