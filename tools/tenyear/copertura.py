# Where the road is covered (tunnel, bridge): for the light.
#   python copertura.py <cartella stage PC>      (stampa i tratti coperti)
# From points of the racing line (every ~2 m) a ray is cast upwards: an opaque surface
# 2.2 to 14 m over the road makes the point "covered". Light falls with the distance from the mouth (din), not at once:
#   factor = 1 - SCURO * smoothstep(0, RAMPA, din)          din = metres along the line to the nearest uncovered point
import os, struct, sys
import numpy as np
import stage

SCURO, RAMPA, PASSO = 0.5, 25.0, 2.0
RAGGIO = 14.0       # a vertex counts as inside when within 14 m (in plan) of the nearest covered sample

def linea(folder, name):
    d = open(os.path.join(folder, name + '.lin'), 'rb').read()
    n = struct.unpack_from('<I', d, 4)[0]
    return np.array([struct.unpack_from('<4f', d, 8 + 16 * i) for i in range(n)])[:, :3].astype(float)

def campioni(L):
    """the closed line resampled every PASSO metres: (points (n,3), distance along (n,), lap length)"""
    loop = np.vstack([L, L[:1]])
    seg = np.linalg.norm(np.diff(loop[:, [0, 2]], axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    q = np.arange(0, s[-1], PASSO)
    return np.stack([np.interp(q, s, loop[:, k]) for k in range(3)], 1), q, s[-1]

def calcola(folder):
    """(points, distance along, lap, roof height over the road or inf, din) of each sample"""
    name, T, tid, tex = stage.load(folder)
    L = linea(folder, name)
    S, q, giro = campioni(L)
    # the road's height: from the real ground (the .lin height is often 0)
    import strada
    G = strada.pc_ground(folder)[0]
    glo, ghi = G[:, :, [0, 2]].min(1), G[:, :, [0, 2]].max(1)
    for i, p in enumerate(S):
        o = p[[0, 2]]; best = None
        for k in np.nonzero(((glo <= o) & (o <= ghi)).all(1))[0]:
            a, b, c = G[k][:, [0, 2]]
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9: continue
            w0 = ((b[1] - c[1]) * (o[0] - c[0]) + (c[0] - b[0]) * (o[1] - c[1])) / den
            w1 = ((c[1] - a[1]) * (o[0] - c[0]) + (a[0] - c[0]) * (o[1] - c[1])) / den
            if min(w0, w1, 1 - w0 - w1) < -0.01: continue
            y = w0 * G[k][0, 1] + w1 * G[k][1, 1] + (1 - w0 - w1) * G[k][2, 1]
            best = y if best is None else max(best, y) if False else best
        S[i, 1] = best if best is not None else (S[i - 1, 1] if i else L[0, 1])
    opaco = np.array([(t[:, :, 3] >= 250).all() for t in tex])
    P = T[:, :, :3]
    ok = opaco[tid]
    # only the triangles within 20 m of the line
    c = P.mean(1)[:, [0, 2]]
    near = np.zeros(len(P), bool)
    for i in range(0, len(P), 4000):
        near[i:i + 4000] = (((c[i:i + 4000, None] - S[None, :, [0, 2]]) ** 2).sum(-1) < 40 ** 2).any(1)
    sel = near & ok
    A = P[sel]; lo, hi = A[:, :, [0, 2]].min(1), A[:, :, [0, 2]].max(1)
    tetto = np.full(len(S), np.inf)
    for i, p in enumerate(S):
        best = np.inf; hits = 0
        for off in (-2.5, 0.0, 2.5):
            # (right/left of the driving direction)
            d = S[min(i + 1, len(S) - 1)] - S[max(i - 1, 0)]
            n = np.array([d[2], -d[0]]); n /= np.linalg.norm(n) + 1e-9
            o = p[[0, 2]] + n * off
            m = np.nonzero(((lo <= o) & (o <= hi)).all(1))[0]
            h = np.inf
            for k in m:
                a, b, cc = A[k][:, [0, 2]]
                den = (b[1] - cc[1]) * (a[0] - cc[0]) + (cc[0] - b[0]) * (a[1] - cc[1])
                if abs(den) < 1e-9: continue
                w0 = ((b[1] - cc[1]) * (o[0] - cc[0]) + (cc[0] - b[0]) * (o[1] - cc[1])) / den
                w1 = ((cc[1] - a[1]) * (o[0] - cc[0]) + (a[0] - cc[0]) * (o[1] - cc[1])) / den
                if min(w0, w1, 1 - w0 - w1) < 0: continue
                y = w0 * A[k][0, 1] + w1 * A[k][1, 1] + (1 - w0 - w1) * A[k][2, 1]
                if p[1] + 2.2 < y < p[1] + 14.0: h = min(h, y - p[1])
            if np.isfinite(h): hits += 1; best = min(best, h)
        if hits >= 2: tetto[i] = best        # covered when at least two of the three rays find a roof
    coperto = np.isfinite(tetto)
    # a one-sample hole does not break a tunnel
    for _ in range(2):
        coperto = coperto | (np.roll(coperto, 1) & np.roll(coperto, -1))
    # din: metres along the line (round the lap) to the nearest uncovered point
    n = len(S); din = np.zeros(n)
    if coperto.any() and not coperto.all():
        idx = np.nonzero(~coperto)[0]
        for i in np.nonzero(coperto)[0]:
            dd = np.abs(idx - i); dd = np.minimum(dd, n - dd)
            din[i] = dd.min() * PASSO
    return S, q, giro, np.where(coperto, np.where(np.isfinite(tetto), tetto, 4.0), np.inf), din

def fattore(din):
    t = np.clip(np.asarray(din) / RAMPA, 0, 1)
    return 1.0 - SCURO * t * t * (3 - 2 * t)

def scurisci(S, tetto, din, V):
    """light multiplier (n,3) of vertices V (n,3,3) in PC coordinates: those inside a tunnel (under the roof,
    within 9 m of the line in plan) darken with the distance from the mouth"""
    dentro = np.isfinite(tetto)
    out = np.ones(V.shape[:2])
    if not dentro.any(): return out
    C = S[dentro]; top = C[:, 1] + tetto[dentro] + 2.5; f = fattore(din[dentro])
    X = V.reshape(-1, 3); res = np.ones(len(X))
    lo, hi = C[:, [0, 2]].min(0) - 10, C[:, [0, 2]].max(0) + 10
    cand = np.nonzero((X[:, 0] > lo[0]) & (X[:, 0] < hi[0]) & (X[:, 2] > lo[1]) & (X[:, 2] < hi[1]))[0]
    for i in range(0, len(cand), 2000):
        k = cand[i:i + 2000]
        d2 = (X[k, None, 0] - C[None, :, 0]) ** 2 + (X[k, None, 2] - C[None, :, 2]) ** 2
        j = d2.argmin(1); near = d2[np.arange(len(k)), j] < 9.0 ** 2
        under = X[k, 1] < top[j]
        res[k] = np.where(near & under, f[j], 1.0)
    return res.reshape(V.shape[:2])

if __name__ == '__main__':
    S, q, giro, tetto, din = calcola(sys.argv[1])
    cov = np.isfinite(tetto)
    runs, i = [], 0
    while i < len(cov):
        if cov[i]:
            j = i
            while j < len(cov) and cov[j]: j += 1
            runs.append((i * PASSO, (j - i) * PASSO, float(np.min(tetto[i:j])), float(din[i:j].max()))); i = j
        else: i += 1
    print('lap %.0f m, samples %d, covered stretches (from m, length m, lowest roof m, max din m):' % (giro, len(S)))
    for r in runs: print('  %.0f  %.0f  %.1f  %.0f' % r)
