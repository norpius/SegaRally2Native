# A PC stage's scenery in the arcade game's coordinates, for the port.
#   python esporta.py <cartella stage PC> <uscita.bin>
# Same turn, shift and height as strada.py, so that scenery and road agree.
import struct, sys, os
import numpy as np
import stage, strada, smusso, attori, copertura

def argb4444(path):
    """the sky's textures: 4 bits a channel (A R G B); the 16 steps are smoothed"""
    a = np.fromfile(path, '<u2')[-65536:].reshape(256, 256)
    t = np.stack([(a >> 8) & 15, (a >> 4) & 15, a & 15, a >> 12], -1).astype(np.float32) * 17
    k = np.exp(-0.5 * (np.arange(-3, 4) / 1.1) ** 2); k /= k.sum()
    for ax in (0, 1):    # the texture repeats
        t = sum(w * np.roll(t, i, ax) for i, w in zip(range(-3, 4), k))
    return np.round(t).astype(np.uint8)

def pb_read(path):
    """the real vertices of a .pb (dome or mountains): [(angle in degrees in the file's x-z plane, y, (r, g, b), (u, v))];
    32 bytes each from 0x40: x y z, BGRA colour at +0x10, u v at +0x18; other data follows (alpha 0): dropped"""
    if not os.path.exists(path): return []
    d = open(path, 'rb').read(); out = []
    for i in range((len(d) - 64) // 32):
        o = 0x40 + 32 * i
        x, y, z = struct.unpack_from('<3f', d, o)
        if d[o + 0x13] != 255 or not (100 < np.hypot(x, z) < 241) or not np.isfinite((x, y, z)).all(): continue
        out.append((float(np.degrees(np.arctan2(z, x))), y, tuple(d[o + 0x10 + k] for k in (2, 1, 0)), struct.unpack_from('<2f', d, o + 0x18)))
    return out

def cielo(folder, name, move):
    """coloured dome, clouds and mountains, centred on the camera: (texture, vertices) each"""
    file = lambda end: os.path.join(folder, name + end)     # a stage only has some of these files
    # the .pb: two variants (sky1/sky2) the game mixes vertex by vertex with a weight (exe 0x480460, 0x491670:
    # c = c1 + (c2 - c1) * weight; on loading the weight is 1 = the second, 0 = the first alone when there is one file)
    pb_sky = pb_read(file('_sky2.pb')) or pb_read(file('_sky1.pb'))
    rows = {}
    for deg, y, c, _ in pb_sky:
        if round(y) in (0, 53, 104, 150, 188): rows.setdefault(round(y), []).append((deg, c))
    col = {y: np.mean([c for _, c in r], 0) for y, r in rows.items() if y}
    # how far each 15 degree slice is from its row's average: the sun's glow
    glow = {y: sorted((deg, np.array(c) - np.mean([c2 for _, c2 in r], 0)) for deg, c in r) for y, r in rows.items()}
    def glow_at(y, deg):
        g = glow.get(round(y))
        if not g or len(g) < 2: return 0
        a = np.array([d for d, _ in g]); v = np.array([c for _, c in g])
        deg = (deg + 180) % 360 - 180
        return np.array([np.interp(deg, a, v[:, k], period=360) for k in range(3)])
    # without the file's colours: a graded blue
    for y, c in ((53, (150, 185, 232)), (104, (132, 172, 228)), (150, (118, 162, 226)), (188, (108, 154, 222))):
        col.setdefault(y, np.array(c, float))
    top = col[188]     # bluer than the file's: with the game's light it looked white
    for y, k in ((53, 0.6), (104, 0.75), (150, 0.9)): col[y] = col[y] * (1 - k) + top * k * 0.92
    col[0] = col[53] * 0.45 + np.array((205, 222, 240)) * 0.55
    col[200] = col[188]
    radius = {-90: 225, 0: 240, 53: 232, 104: 216, 150: 188, 188: 150, 200: 0}
    col[-90] = col[0] * 0.8
    R = move(np.eye(2)) - move(np.zeros((2, 2)))      # the track's turn only
    def point(deg, y, r):
        x, z = np.array([np.cos(np.radians(deg)), np.sin(np.radians(deg))]) @ R
        return (r * x, y, r * z)
    def ring(ys, uv, colour, n=48, degs=None):
        out = []
        edges = degs if degs is not None else [360 * k / n for k in range(n + 1)]
        for low, high in zip(ys, ys[1:]):
            for a, b in zip(edges, edges[1:]):
                q = [(a, low), (b, low), (b, high), (a, high)]
                for t in (0, 1, 2, 0, 2, 3):
                    deg, y = q[t]
                    out.append((*point(deg, y, radius.get(y, 232)), *uv(deg, y), *colour(y, deg), 255))
        return out
    dome = ring([-90, 0, 53, 104, 150, 188, 200], lambda a, y: (0.5, 0.5), lambda y, deg: np.clip(col[y] + 0.8 * glow_at(y, deg), 0, 255))
    clouds = ring([0, 53, 104, 150, 188], lambda a, y: (a / 90, 0.78 * (1 - y / 188)), lambda y, deg: (245, 248, 255))
    hills = col[0] * np.array([0.42, 0.55, 0.55])
    # mountains: _yama.txr is a white silhouette, the colour is all in the .pb vertices (32 slices of
    # 11.25 degrees, three repeats of the texture, u = 0.75 + 3 * angle / 360); yama2 (weight 1) or yama1 alone
    pb_hill = pb_read(file('_yama2.pb')) or pb_read(file('_yama1.pb'))
    # 7_2 (RED CANYON): the mountain vertices are black in both files: the silhouette came out as a black band.
    # The real colour (the exe's dynamic weight, not decoded) is not there: the horizon's shade, as without a .pb
    if pb_hill and max(max(c[:3]) for _, _, c, _ in pb_hill) < 16:
        # the height and the texture v are still in the .pb (here the whole texture, 0..37 m, not the 0.63..0.99 band)
        ys = sorted({round(y, 2) for _, y, _, _ in pb_hill}); vs = {round(y, 2): v for _, y, _, (u, v) in pb_hill}
        print('mountains: the .pb colours are all black, horizon colour used; heights %s, v %s' % (ys, [vs[y] for y in ys]))
        pb_black = (ys, vs); pb_hill = None
    pb_black = locals().get('pb_black')
    if pb_black:
        ys, vs = pb_black
        mountains = ring([ys[0], ys[-1]], lambda a, y: (0.75 + 3 * a / 360, vs[round(y, 2)]), lambda y, deg: hills * 0.8 + col[0] * 0.2 if y == ys[0] else hills)
    elif pb_hill:
        top = {round(deg): c for deg, y, c, _ in pb_hill if y > 30}
        bot = {round(deg): c for deg, y, c, _ in pb_hill if y < 30}
        degs = sorted(a % 360 for a in top); degs.append(degs[0] + 360)
        pick = lambda y, deg: (top if y > 30 else bot).get(min(top, key=lambda a: abs(((a - deg + 180) % 360) - 180)), (125, 125, 135))
        # heights and v of the two rows as in the file (1_1: 0..62 m and the 0.63..0.99 band; 6_4: 0..37 m and the whole texture;
        # 1_1's numbers there gave a solid band with no outline); three rows (9_2): as before
        rows = {round(y, 1): v for _, y, _, (u, v) in pb_hill}
        (y0, v0), (y1, v1) = sorted(rows.items()) if len(rows) == 2 else ((0, 0.985), (62, 0.626))
        v0, v1 = np.clip((v0, v1), 0.004, 0.996)     # (at the edges the texture would repeat: a line at the top)
        mountains = ring([y0, y1], lambda a, y: (0.75 + 3 * a / 360, v0 if y == y0 else v1), pick, degs=degs)
    else:
        mountains = ring([0, 62], lambda a, y: (a / 120, 0.985 if y == 0 else 0.626),
                         lambda y, deg: hills * 0.8 + col[0] * 0.2 if y == 0 else hills)
    white = np.full((4, 4, 4), 255, np.uint8)
    layers = [(white, dome)]
    for end, verts in (('.sky', clouds), ('_yama.txr', mountains)):
        if os.path.exists(file(end)): layers.append((argb4444(file(end)), verts))
        else: print('sky: missing', name + end)
    return layers, col[0]

BUIO = 0.4     # how much is left where the normal is nearly zero
def water(folder, name, T, tid, tex):
    """the water's texture (scrolled by the renderer): that of the flat surfaces closest to the stage's `.sea`,
    which in the PC game is the water's picture (RTEX 64x64, 565, at the end of the file). -1 when there is no sea"""
    f = os.path.join(folder, name + '.sea')
    if not os.path.exists(f): return -1
    d = open(f, 'rb').read(); w, size = struct.unpack_from('<2I', d, 20)
    a = np.frombuffer(d, '<u2', size // 2, len(d) - size).astype(np.int32)
    sea = np.stack([(a >> 11) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a & 31) * 255 // 31], -1).reshape(-1, 3).mean(0)
    P = T[:, :, :3]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]); n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-9
    flat = np.abs(n[:, 1]) > 0.9
    best, gap = -1, 1e9
    for i in set(tid.tolist()):
        m = tid == i
        if m.sum() < 20 or flat[m].mean() < 0.9: continue
        g = np.abs(tex[i][:, :, :3].reshape(-1, 3).mean(0) - sea).sum()
        if g < gap: best, gap = i, g
    print('acqua: texture', best, 'scarto', round(float(gap)))
    return best if gap < 60 else -1

SINK = 0.22   # graphics a little under the physical height, as in the originals: else they cover the car's shadow and underside

VERTEX = np.dtype([('pos', '<f4', 3), ('uv', '<f4', 2), ('rgba', 'u1', 4)])

# part of the texture to repeat on rebuilt surfaces, per stage: {texture number: (up to u, up to v)}
CROP = {'1_1': {33: (0.65, 1.0), 5: (1.0, 0.5)}}

def stirati(T, tid, tex, name):
    """some slopes have squashed coordinates in the file (one row of pixels tens of metres long):
    there the texture is laid flat on the world again, at the scale of the other such surfaces"""
    P, U = T[:, :, :3], T[:, :, 6:8].copy()
    E = np.stack([P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]], 1)
    F = np.stack([U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]], 1)
    G = E @ E.transpose(0, 2, 1)
    area = np.sqrt(np.maximum(np.linalg.det(G), 0)) / 2
    ok = area > 0.05
    lam = np.zeros((len(T), 2))
    lam[ok] = np.sort(np.abs(np.linalg.eigvals(np.linalg.solve(G[ok], F[ok] @ F[ok].transpose(0, 2, 1))).real), 1)
    bad = ok & (area > 2) & (lam[:, 0] < lam[:, 1] / 60)
    tid, tex, U = tid.copy(), list(tex), U.copy()
    crop = CROP.get(name, {})          # the other textures whole
    n = np.cross(E[:, 0], E[:, 1])
    total = 0
    for t in sorted(set(tid[bad].tolist())):
        here = bad & (tid == t)
        good = ok & ~bad & (tid == t)
        if (tex[t][:, :, 3] < 250).any() or area[here].sum() < 100: continue    # nets, foliage: as they are
        metres = 1 / np.sqrt(np.median(lam[good, 1] * np.maximum(lam[good, 0], lam[good, 1] / 16) ** 1) ** 0.5) if good.any() else 8.0
        metres = float(np.clip(metres, 4, 24))
        cu, cv = crop.get(t, (1.0, 1.0))
        h, w = tex[t].shape[:2]
        for i in np.nonzero(here)[0]:
            p = P[i]
            if abs(n[i, 1]) > 0.6 * np.linalg.norm(n[i]): uv = p[:, [0, 2]]
            else:
                along = np.array([-n[i, 2], n[i, 0]]); along /= np.linalg.norm(along)
                if along[np.argmax(np.abs(along))] < 0: along = -along
                uv = np.stack([p[:, [0, 2]] @ along, -p[:, 1]], 1)
            U[i] = uv / metres
        tid[here] = len(tex)
        tex.append(tex[t][:int(h * cv), :int(w * cu)])
        total += area[here].sum()
    T = T.copy(); T[:, :, 6:8] = U
    print('superfici stirate rifatte: %.0f m2' % total)
    return T, tid, tex

def main(folder, out):
    name, T, tid, tex = stage.load(folder, gates=True)
    T, tid, tex = stirati(T, tid, tex, name)
    sea_tid = water(folder, name, T, tid, tex)
    ground, path = strada.pc_ground(folder)
    move, y0 = strada.placement(ground, path)
    pos = T[:, :, :3].astype(np.float32)
    pos[:, :, [0, 2]] = move(T[:, :, [0, 2]])
    pos[:, :, 1] -= y0 + SINK
    # nets, foliage and signs (with transparency) stay as they are; the rest is smoothed
    solid = ~np.array([(t[:, :, 3] < 250).any() for t in tex])[tid]
    # subdivided only near the road (within 25 m), where it shows: the rest would only be weight
    line = move(path)
    near = np.zeros(len(pos), bool)
    for i in range(0, len(pos), 4000):
        c = pos[i:i + 4000, :, [0, 2]].astype(float)
        near[i:i + 4000] = (((c[:, :, None] - line[None, None]) ** 2).sum(-1) < 25 ** 2).any((1, 2))
    # the PC game's light is baked in the normals' length: short in tunnels and shade
    lungo = np.linalg.norm(T[:, :, 3:6], axis=2)
    luce = np.where(lungo < 0.02, 1.0, BUIO + (1 - BUIO) * np.minimum(lungo, 1.0))   # zero: no data
    # in tunnels it darkens gradually from the mouth (copertura.py): the game's data only says light or shade
    cs, _, _, ctetto, cdin = copertura.calcola(folder)
    buio = copertura.scurisci(cs, ctetto, cdin, T[:, :, :3])
    print('tunnel: %d vertices darkened (from %.2f to %.2f)' % ((buio < 0.999).sum(), buio.min(), buio.max()))
    luce = luce * buio
    # (the third column follows the coordinates through the subdivision)
    pos, uv = pos.astype(float), np.concatenate([T[:, :, 6:8], luce[:, :, None]], 2)
    sel = near & solid
    fine = smusso.smooth(pos[sel], uv[sel], tid[sel], solid[sel])
    pos, uv = np.concatenate([fine[0], pos[~sel]]), np.concatenate([fine[1], uv[~sel]])
    tid, solid = np.concatenate([fine[2], tid[~sel]]), np.concatenate([fine[3], solid[~sel]])
    N = smusso.vertex_normals(pos, solid)
    V = np.zeros(pos.shape[:2], VERTEX)
    V['pos'], V['uv'] = pos, uv[:, :, :2]
    V['rgba'] = 255
    V['rgba'][:, :, :3] = np.round(255 * np.where(solid[:, None], 0.84 + 0.16 * np.abs(N[:, :, 1]), 0.97) * uv[:, :, 2])[:, :, None].astype(np.uint8)
    sky, horizon = cielo(folder, name, move)

    used = sorted(set(tid.tolist()))
    big = [np.array(tex[i], np.uint8) for i in used]
    order = np.argsort(tid, kind='stable')
    batches, first, data = [], 0, []
    for k, (t, verts) in enumerate(sky):               # the sky: textures and batches of kind 1
        v = np.zeros(len(verts), VERTEX)
        a = np.array(verts, np.float32)
        v['pos'], v['uv'], v['rgba'] = a[:, :3], a[:, 3:5], a[:, 5:9].round()
        batches.append((len(big) + k, first, len(v), 1)); first += len(v); data.append(v)
    for k, i in enumerate(used):
        c = int((tid == i).sum()) * 3
        batches.append((k, first, c, 2 if i == sea_tid else 0)); first += c     # 2: water (scrolled by the renderer)
    data.append(V[order].reshape(-1))
    textures = list(big) + [t for t, _ in sky]
    # the helicopter (if the stage has one): its textures at the end, its data in actors.bin next to the scenery
    actors = os.path.join(os.path.dirname(os.path.abspath(out)), 'actors.bin')
    heli = attori.heli(folder, move, y0 + SINK, line)
    if heli:
        open(actors, 'wb').write(b'PCA2' + struct.pack('<I', len(textures)) + heli[1]); textures += list(heli[0])
    elif os.path.exists(actors): os.remove(actors)
    with open(out, 'wb') as f:
        f.write(b'PCS2' + struct.pack('<3fI', *(horizon / 255), len(textures)))
        for t in textures:
            t = np.ascontiguousarray(t, np.uint8)
            f.write(struct.pack('<2I', t.shape[1], t.shape[0])); f.write(t.tobytes())
        f.write(struct.pack('<I', len(batches)))
        for bt in batches: f.write(struct.pack('<4I', *bt))
        f.write(struct.pack('<I', first))
        for v in data: f.write(v.tobytes())
    # tunnel walls: even light (gallerie.py); a previous export's copy is thrown away
    import gallerie
    if os.path.exists(out + '.prima_gallerie'): os.remove(out + '.prima_gallerie')
    gallerie.applica(out, folder, SINK)
    print(out, len(textures), 'texture,', first // 3, 'triangoli,', os.path.getsize(out) >> 20, 'MB, orizzonte', horizon.round())

if __name__ == '__main__':
    main(*sys.argv[1:3])
