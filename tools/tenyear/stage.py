# Draws a stage of Sega Rally 2 PC (10 Year Championship) with textures and trees.
#   python stage.py <stage folder> <image prefix>
import struct, sys, os, numpy as np
from PIL import Image

SKY = np.array((150, 185, 220), np.float32)

def textures(path):
    d = open(path, 'rb').read()
    n = struct.unpack_from('<I', d, 4)[0]
    ent = [struct.unpack_from('<4I', d, 16 + 16 * i) for i in range(n)]
    off = len(d) - sum(e[2] for e in ent)
    out = []
    for fl, w, size, _ in ent:
        if size == w * w:   # 256 colours: palette at 0x20, colour 0 is transparent
            pal = np.frombuffer(d, np.uint8, 1024, 0x20).reshape(256, 4).copy()
            pal[:, :3] = pal[:, 2::-1]; pal[:, 3] = 255; pal[0, 3] = 0
            out.append(pal[np.frombuffer(d, np.uint8, size, off).reshape(w, w)]); off += size
            continue
        a = np.frombuffer(d, '<u2', size // 2, off).reshape(-1, w).astype(np.int32); off += size
        if fl & 0xF == 2:   # with transparency (1555)
            t = np.stack([(a >> 10 & 31) * 255 // 31, (a >> 5 & 31) * 255 // 31, (a & 31) * 255 // 31, (a >> 15) * 255], -1)
        else:               # 565
            t = np.stack([(a >> 11) * 255 // 31, (a >> 5 & 63) * 255 // 63, (a & 31) * 255 // 31, a * 0 + 255], -1)
        out.append(t.astype(np.uint8))
    return out

def meshes(d):
    """blocco = vb, ib, testa, nverts, nidx, 1, 10"""
    out = {}
    for o in range(0, len(d) - 32, 32):
        vb, ib, _, nv, ni, one, ten = struct.unpack_from('<7I', d, o)
        if one == 1 and ten == 10 and 0x20 < vb < ib < len(d) and 0 < nv < 70000 and 0 < ni < 200000 \
                and vb + 32 * nv <= ib + 31 and ib + 2 * ni <= len(d):
            v = np.frombuffer(d, '<f4', nv * 8, vb).reshape(nv, 8)
            i = np.frombuffer(d, '<u2', ni - ni % 3, ib).reshape(-1, 3)
            if i.size and i.max() < nv:
                out[o] = v[i]
    return out

def lontani(d):
    """the descriptors of the coarse (far) versions: each entry of the section table has the near
    model (+4) and for some a far one too (+8), descriptor chains (+0x64: the next)"""
    table, count = struct.unpack_from('<II', d, 8)
    out = set()
    for i in range(count):
        p = struct.unpack_from('<I', d, table + 0x20 + 0x60 * i + 8)[0]
        while p and p + 0x68 <= len(d) and p not in out:
            out.add(p); p = struct.unpack_from('<I', d, p + 0x64)[0]
    return out

def load(folder, gates=False):
    name = os.path.basename(os.path.normpath(folder))
    f = lambda x: os.path.join(folder, x)
    d = open(f(name + '.dat'), 'rb').read()
    tex = textures(f(name + '.txr'))
    ms = meshes(d)
    tris, tid, done = [], [], set()
    far = lontani(d)
    for o in range(0, len(d) - 16, 32):      # descrittore: blocco, blocco+0x20, numero, texture
        a, b, _, t = struct.unpack_from('<4I', d, o)
        if a in ms and b == a + 0x20 and t < len(tex) and a not in done and o not in far:
            done.add(a); tris.append(ms[a]); tid += [t] * len(ms[a])
    print('modelli', len(ms), 'textured', len(done))
    # trees: five kinds in a row -> tree_a..tree_e (the first changes between stages)
    r = open(f(name + '.tre'), 'rb').read()
    first = min((struct.unpack_from('<I', r, 52 * i)[0] for i in range(len(r) // 52)), default=0)
    kinds = {}
    for k, letter in zip(range(first, first + 5), 'abcde'):
        m = f(f'tree_{letter}.mdl')
        if os.path.exists(m) and os.path.exists(f(f'tree_{letter}.txr')):
            parts = list(meshes(open(m, 'rb').read()).values())
            if parts:
                kinds[k] = (np.concatenate(parts), len(tex)); tex += textures(f(f'tree_{letter}.txr'))[:1]
    trees = 0
    for i in range(len(r) // 52):
        k, x, y, z, _, _, yaw, _, _, sx, sy, sz, _ = struct.unpack_from('<I3f2fiI5f', r, 52 * i)
        if k not in kinds: continue
        m, t = kinds[k]
        a = (yaw & 0xFFFF) * 2 * np.pi / 65536
        c, s = np.cos(a), np.sin(a)
        v = m.copy(); p = v[:, :, :3] * (sx, sy, sz)
        v[:, :, 0] = p[:, :, 0] * c + p[:, :, 2] * s + x
        v[:, :, 1] = p[:, :, 1] + y
        v[:, :, 2] = -p[:, :, 0] * s + p[:, :, 2] * c + z
        tris.append(v); tid += [t] * len(v); trees += 1
    print('alberi', trees)
    if gates:     # finish and checkpoint arches (traguardi.py)
        import traguardi
        load.gate_tex = len(tex)   # from here on the textures are those of arches and banners (strada.py makes them solid)
        g, gt = traguardi.instances(folder, tex)
        tris += g; tid += gt; print('archi', len(g))
    T = np.concatenate(tris).astype(np.float64); tid = np.array(tid)
    ok = np.isfinite(T).all((1, 2)) & (np.abs(T[:, :, :3]) < 20000).all((1, 2))
    return name, T[ok], tid[ok], tex

def render(T, tid, tex, C, proj, W, H, fogged):
    """C: n,3,3 in spazio camera; proj(v)->(xy, peso 1/w)"""
    img = np.full((H, W, 3), SKY, np.float32); zb = np.full((H, W), -np.inf)
    for t in range(len(T)):
        poly = [np.r_[C[t, k], T[t, k, 6:8]] for k in range(3)]
        if fogged:                           # taglio sul piano vicino
            out = []
            for k in range(3):
                p, q = poly[k], poly[(k + 1) % 3]
                if p[2] > 0.5: out.append(p)
                if (p[2] > 0.5) != (q[2] > 0.5): out.append(p + (q - p) * (0.5 - p[2]) / (q[2] - p[2]))
            poly = out
        tx = tex[tid[t]]; th, tw = tx.shape[:2]
        for k in range(1, len(poly) - 1):
            v = np.array([poly[0], poly[k], poly[k + 1]])
            xy, iz, key = proj(v)
            x0, y0 = np.maximum(np.floor(xy.min(0)), 0).astype(int)
            x1, y1 = np.minimum(np.ceil(xy.max(0)), [W - 1, H - 1]).astype(int)
            if x1 < x0 or y1 < y0: continue
            A, B, D = xy
            den = (B[1] - D[1]) * (A[0] - D[0]) + (D[0] - B[0]) * (A[1] - D[1])
            if abs(den) < 1e-9: continue
            yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]; px, py = xx + .5, yy + .5
            w0 = ((B[1] - D[1]) * (px - D[0]) + (D[0] - B[0]) * (py - D[1])) / den
            w1 = ((D[1] - A[1]) * (px - D[0]) + (A[0] - D[0]) * (py - D[1])) / den
            w2 = 1 - w0 - w1
            m = (w0 >= -.001) & (w1 >= -.001) & (w2 >= -.001)
            if not m.any(): continue
            b = np.stack([w0[m], w1[m], w2[m]], 1)
            dep = b @ key
            py_, px_ = yy[m], xx[m]
            vis = dep > zb[py_, px_]
            if not vis.any(): continue
            b, dep, py_, px_ = b[vis], dep[vis], py_[vis], px_[vis]
            w = b @ iz
            uv = (b @ (v[:, 3:5] * iz[:, None])) / w[:, None]
            s = tx[(np.floor(uv[:, 1] * th).astype(int)) % th, (np.floor(uv[:, 0] * tw).astype(int)) % tw]
            solid = s[:, 3] > 100
            rgb = s[solid, :3].astype(np.float32)
            if fogged:
                fog = np.clip((1 / w[solid] - 120) / 600, 0, 0.85)[:, None]
                rgb = rgb * (1 - fog) + SKY * fog
            zb[py_[solid], px_[solid]] = dep[solid]
            img[py_[solid], px_[solid]] = rgb
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))

def main(folder, pre):
    name, T, tid, tex = load(folder)
    P = T[:, :, :3]
    print('triangoli', len(T))
    lin = open(os.path.join(folder, name + '.lin'), 'rb').read()
    n = struct.unpack_from('<I', lin, 4)[0]
    path = np.array([struct.unpack_from('<4f', lin, 8 + 16 * i) for i in range(n)])[:, [0, 2]]
    V = P.reshape(-1, 3); up = T[:, :, 4].reshape(-1) > 0.9
    G = V[up]

    lo, hi = np.percentile(V, 0.5, 0), np.percentile(V, 99.5, 0)
    S = 1800 / max(hi[0] - lo[0], hi[2] - lo[2])
    W, H = int((hi[0] - lo[0]) * S) + 40, int((hi[2] - lo[2]) * S) + 40
    top = lambda v: (np.stack([(v[:, 0] - lo[0]) * S + 20, (hi[2] - v[:, 2]) * S + 20], 1), np.ones(3), v[:, 1])
    render(T, tid, tex, P, top, W, H, False).save(pre + '_pianta.png')

    for k, i in enumerate((0, n // 4, n // 2, 3 * n // 4)):
        a, b = path[i], path[(i + 5) % n]
        f = np.array([b[0] - a[0], 0, b[1] - a[1]]); f /= np.linalg.norm(f)
        q = (G[:, 0] - a[0]) ** 2 + (G[:, 2] - a[1]) ** 2
        ground = np.percentile(G[np.argsort(q)[:16], 1], 30)
        eye = np.array([a[0], ground + 3.2, a[1]]) - f * 6
        f = f + np.array([0, -0.06, 0]); f /= np.linalg.norm(f)
        r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r); u = np.cross(r, f); r = -r   # coordinate Direct3D (sinistrorse)
        C = (P - eye) @ np.stack([r, u, f], 1)
        see = np.where((C[:, :, 2] > 0.5).any(1) & (C[:, :, 2].min(1) < 600))[0]
        Wv, Hv = 1280, 720
        cam = lambda v: (np.stack([Wv / 2 + v[:, 0] / v[:, 2] * Wv / 2, Hv / 2 - v[:, 1] / v[:, 2] * Wv / 2], 1), 1 / v[:, 2], 1 / v[:, 2])
        render(T[see], tid[see], tex, C[see], cam, Wv, Hv, True).save(f'{pre}_vista{k}.png')
        print('vista', k)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
