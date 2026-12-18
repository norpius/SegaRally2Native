# Tunnel walls and vaults: an even light, falling only from the mouth. Applies to an exported scene.bin
# (only vertex colours change; a copy of the previous one stays in scene.bin.prima_gallerie).
#   python gallerie.py [track ...]          (no names: every track)
# Why: the baked light (light or shade, a vertex at a time) and the darkening within 9 m of the line left
# blotches: tunnels are 9-12 m wide a side and large triangles had both light and dark vertices.
import os, shutil, struct, sys
import numpy as np
import copertura, strada

from paths import TENYEAR as PC, PORT
TRACKS = os.path.join(PORT, 'tracks')
VERTEX = np.dtype([('pos', '<f4', 3), ('uv', '<f4', 2), ('rgba', 'u1', 4)])
FONDO = 0.42        # the light inside the tunnel (1 = the texture's colour; at the mouth as before)
OMBRA = 0.92        # the average shading esporta.py gives surfaces
LAMPADA = 145       # textures already this bright inside are lamps: left alone

def liscio(x):
    t = np.clip(x, 0, 1); return t * t * (3 - 2 * t)

def raggio(A, o, dr):
    e1 = A[:, 1] - A[:, 0]; e2 = A[:, 2] - A[:, 0]; pv = np.cross(dr, e2); det = (e1 * pv).sum(1)
    ok = np.abs(det) > 1e-9; inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
    tv = o - A[:, 0]; u = (tv * pv).sum(1) * inv; qv = np.cross(tv, e1); v = (qv @ dr) * inv; t = (e2 * qv).sum(1) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0.5)
    return t[hit].min() if hit.any() else np.inf

def applica(scene, folder, sink=0.22):
    copia = scene + '.prima_gallerie'
    d = bytearray(open(copia if os.path.exists(copia) else scene, 'rb').read())
    o = 16; n = struct.unpack_from('<I', d, o)[0]; o += 4; tex = []
    for i in range(n):
        w, h = struct.unpack_from('<2I', d, o); o += 8; tex.append((o, w, h)); o += 4 * w * h
    nb = struct.unpack_from('<I', d, o)[0]; o += 4
    bt = [struct.unpack_from('<4I', d, o + 16 * i) for i in range(nb)]; o += 16 * nb
    nv = struct.unpack_from('<I', d, o)[0]; o += 4
    V = np.frombuffer(d, VERTEX, nv, o).copy()
    # the racing line in game coordinates
    S, q, giro, tetto, din = copertura.calcola(folder)
    ground, path = strada.pc_ground(folder)
    move, y0 = strada.placement(ground, path)
    G = S.copy(); G[:, [0, 2]] = move(S[:, [0, 2]]); G[:, 1] -= y0 + sink
    cov = np.isfinite(tetto)
    if not cov.any() or din.max() < 8: print('  nessuna galleria'); return 0
    P = V['pos'].astype(float); tid = np.full(nv, -1); solid = np.zeros(nv, bool)
    for t, first, count, typ in bt:
        if typ == 1: continue
        off, w, h = tex[t]; tid[first:first + count] = t
        solid[first:first + count] = np.frombuffer(d, 'u1', 4 * w * h, off)[3::4].min() >= 250
    # half width of the tunnel at each sample (rays right and left, at 1 and 2.5 m)
    T3 = P.reshape(-1, 3, 3); c = T3.mean(1)
    near = np.zeros(len(T3), bool)
    for i in range(0, len(T3), 3000):
        near[i:i + 3000] = (((c[i:i + 3000, None, [0, 2]] - G[cov][None, :, [0, 2]]) ** 2).sum(-1) < 30 ** 2).any(1)
    A = T3[near & solid.reshape(-1, 3)[:, 0]]
    largo = np.full(len(G), 0.0)
    for i in np.nonzero(cov)[0]:
        f = G[(i + 1) % len(G)] - G[i - 1]; nn = np.array([f[2], 0, -f[0]]); nn /= np.linalg.norm(nn) + 1e-9
        hs = [min(raggio(A, G[i] + [0, y, 0], nn * s) for y in (1.0, 2.5)) for s in (1, -1)]
        largo[i] = min(max([h for h in hs if np.isfinite(h)], default=9.0), 16.0)
    # each solid vertex is projected on the covered stretches: sideways offset, height, continuous din
    peso = np.zeros(nv); dentro = np.zeros(nv); dist = np.full(nv, np.inf)
    for i in np.nonzero(cov)[0]:
        for j in ((i + 1) % len(G), i - 1):
            a, b = G[i], G[j]; ab = b[[0, 2]] - a[[0, 2]]; L2 = ab @ ab
            if L2 < 1e-6: continue
            hw = max(largo[i], largo[j]) + 1.2
            box = np.nonzero((np.abs(P[:, 0] - a[0]) < hw + 3) & (np.abs(P[:, 2] - a[2]) < hw + 3))[0]
            t = np.clip((P[box][:, [0, 2]] - a[[0, 2]]) @ ab / L2, 0, 1)
            lat = np.linalg.norm(P[box][:, [0, 2]] - (a[[0, 2]] + t[:, None] * ab), axis=1)
            yy = a[1] + t * (b[1] - a[1]); top = tetto[i] if not cov[j] else max(tetto[i], tetto[j])
            ok = (lat <= hw) & (P[box, 1] > yy - 2.0) & (P[box, 1] < yy + top + 4.0) & (lat < dist[box])
            k = box[ok]; dist[k] = lat[ok]
            dentro[k] = din[i] + t[ok] * (din[j] - din[i]); peso[k] = solid[k]
    # lamps stay: few faces and already bright (walls are thousands)
    lampade = []
    for t in set(tid[peso > 0]):
        m = (tid == t) & (peso > 0) & (dentro > 8)
        if 0 < m.sum() < 1500 and V['rgba'][m, :3].mean() > 105: lampade.append(t)
    peso[np.isin(tid, lampade)] = 0
    # the mouth's front (across the road, in the first metres) is outside: left as it was
    fn = np.cross(T3[:, 1] - T3[:, 0], T3[:, 2] - T3[:, 0]); fn /= np.linalg.norm(fn, axis=1, keepdims=True) + 1e-9
    av = np.zeros((len(T3), 3))
    ci = np.zeros(len(T3), int)
    for i in range(0, len(T3), 3000): ci[i:i + 3000] = ((c[i:i + 3000, None, [0, 2]] - G[None, :, [0, 2]]) ** 2).sum(-1).argmin(1)
    av = G[(ci + 1) % len(G)] - G[ci - 1]; av /= np.linalg.norm(av, axis=1, keepdims=True) + 1e-9
    facciata = np.repeat(np.abs((fn * av).sum(1)) > 0.75, 3) & (dentro < 30)
    peso[facciata] = 0
    w = (peso * liscio(dentro / 8.0))[:, None]
    meta = (255 * OMBRA * (1.0 - (1.0 - FONDO) * liscio(dentro / copertura.RAMPA)))[:, None]
    V['rgba'][:, :3] = np.round(V['rgba'][:, :3] * (1 - w) + meta * w).astype(np.uint8)
    # the vault's neon tubes (very bright on black) stay lit
    for t, (off, wt, ht) in enumerate(tex):
        l = np.frombuffer(d, 'u1', 4 * wt * ht, off).reshape(-1, 4)[:, :3].mean(1)
        if (l > 225).mean() > 0.08 and (l < 30).mean() > 0.25:
            V['rgba'][(tid == t) & (dist < np.inf), :3] = 235
    if not os.path.exists(copia): shutil.copy(scene, copia)
    d[o:o + nv * VERTEX.itemsize] = V.tobytes()
    open(scene, 'wb').write(d)
    print('  gallerie: %d vertici, mezza larghezza %.1f-%.1f m, lampade %s' %
          ((w > 0.01).sum(), largo[cov].min(), largo[cov].max(), [int(t) for t in lampade]))
    return int((w > 0.01).sum())

if __name__ == '__main__':
    for p in sys.argv[1:] or sorted(os.listdir(TRACKS)):
        sc = os.path.join(TRACKS, p, 'scene.bin')
        if not os.path.exists(sc): continue
        cod = open(os.path.join(TRACKS, p, 'stage')).read().strip()
        print(p, cod, flush=True)
        applica(sc, os.path.join(PC, cod))
