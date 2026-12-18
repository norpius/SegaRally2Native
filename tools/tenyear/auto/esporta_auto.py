# Writes the package the port loads (SR2_PCCAR=<NAME>): <game>/cars/<NAME>/car.bin + tex/*.png
#   python auto/esporta_auto.py <NAME> [--out <cars folder>]
# car.bin (little endian): 'CAR1', n parts; each part: kind (0 body and extras, 1 left wheel, 2 right wheel),
#   texture (0 none, 1 body, 2 tyre), rgba (4 bytes, only without a texture), nv, nt, vertices of 8 floats
#   (pos, normal, uv), u16 indices (padded to 4 bytes). The body is moved down by DY: the arcade models' origin
#   is at the wheels' centre (0.285 above the road), the PC ones' on the ground.
import sys, os, json, struct, shutil
import numpy as np
from ruote import mozzi
from nomi import NOMI, ESCLUSE
sys.path.insert(0, os.path.dirname(__file__))
DY = -0.285
MIRROR_X = False
FLIP_V = False

def senza_pannelli_neri(v, t, car, z, src, tutti=False, tol=0.05):
    """Takes off the body the dark triangles (almost black texture) lying on the windows (within 5 cm of the plane of a glass
    triangle and inside it): on some cars (the 037s) the rear window is a black panel of the body hiding the glass."""
    from PIL import Image
    gl = [(z[f'gv{k}'][:, :3], z[f'gt{k}']) for k in range(len(car.get('vetri', [])))]
    if not gl: return t
    tex = np.array(Image.open(os.path.join(src, 'tex', 'body.png')).convert('L'), np.float32)
    H, W = tex.shape
    tenere = []
    for tri in t:
        c = v[tri, :3].mean(0)
        uv = v[tri, 6:8].mean(0)
        lum = tex[int(np.clip((uv[1] % 1.0) * H, 0, H - 1)), int(np.clip((uv[0] % 1.0) * W, 0, W - 1))]
        sul_vetro = False
        area = 0.5 * np.linalg.norm(np.cross(v[tri[1], :3] - v[tri[0], :3], v[tri[2], :3] - v[tri[0], :3]))
        if tutti or (lum < 40 and area > 0.03):   # (only the large panels: thin black pillars stay; tutti=True: every triangle on the glass)
            for gv, gt in gl:
                for g in gt:
                    a, b, d = gv[g[0]], gv[g[1]], gv[g[2]]
                    n = np.cross(b - a, d - a); ln = np.linalg.norm(n)
                    if ln < 1e-9: continue
                    n /= ln
                    if abs(np.dot(c - a, n)) > tol: continue
                    # inside the triangle (barycentric coordinates, with some margin)
                    m = np.array([b - a, d - a]).T; q = np.linalg.lstsq(m, c - a, rcond=None)[0]
                    if q[0] > -0.15 and q[1] > -0.15 and q[0] + q[1] < 1.15: sul_vetro = True; break
                if sul_vetro: break
        tenere.append(not sul_vetro)
    tenere = np.array(tenere)
    if (~tenere).any(): print('    black panels taken off the body:', int((~tenere).sum()))
    return t[tenere]

from paths import BINDATA as BIN

def scarichi(nome, d):
    """The exhausts, from the car's bkfire.mdl (the PC game's exhaust flame nodes): scale, x, y, z of each node in the model's
    space (y with the usual DY shift). Two layouts: 448 bytes = one node at 0x140, 864 bytes = two at 0x260 and 0x2e0.
    Writes exhaust.txt and tex/flame.png (the flame, from the PC game's FIRE.TXR: black around it made transparent)."""
    base = os.path.join(BIN, nome.upper() if not os.path.exists(os.path.join(BIN, nome)) else nome)
    # the tail lights (bk_light.mdl, two nodes at 0x260 and 0x2e0): scale, x, y, z; they glow when braking
    fl_ = os.path.join(base, 'bk_light.mdl')
    if os.path.exists(fl_):
        b2 = open(fl_, 'rb').read()
        if len(b2) == 864:
            r2 = []
            for o in (0x260, 0x2e0):
                sc, x, y, zz = struct.unpack('<4f', b2[o + 0x1c:o + 0x2c]); r2.append('%.3f %.3f %.3f %.3f' % (sc, x, y + DY, zz))
            open(os.path.join(d, 'lights.txt'), 'w').write('\n'.join(r2) + '\n')
    from PIL import Image
    gl = os.path.join(d, 'tex', 'glow.png')
    yy, xx = np.mgrid[-1:1:128j, -1:1:128j]; r = np.clip(1 - np.sqrt(xx * xx + yy * yy), 0, 1)
    g = np.zeros((128, 128, 4), np.uint8); g[..., :3] = 255; g[..., 3] = (255 * r ** 1.8).astype(np.uint8)
    Image.fromarray(g).save(gl)
    f = os.path.join(base, 'bkfire.mdl')
    if not os.path.exists(f): return
    b = open(f, 'rb').read()
    nodi = [0x140] if len(b) == 448 else [0x260, 0x2e0] if len(b) == 864 else []
    righe = []
    for o in nodi:
        sc, x, y, zz = struct.unpack('<4f', b[o + 0x1c:o + 0x2c])
        righe.append('%.3f %.3f %.3f %.3f' % (sc, x, y + DY, zz))
    if not righe: return
    open(os.path.join(d, 'exhaust.txt'), 'w').write('\n'.join(righe) + '\n')
    fl = os.path.join(d, 'tex', 'flame.png')
    if not os.path.exists(fl):
        from PIL import Image
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
        from stage import textures
        t = textures(os.path.join(BIN, 'EFFECT', 'FIRE.TXR'))
        lum = np.asarray(Image.fromarray(t[1][:, :, :3]).convert('L'), np.float32) / 255.0
        lum = np.clip(lum * 2.2, 0, 1)
        im = np.zeros(lum.shape + (4,), np.uint8)
        im[..., 0] = 255; im[..., 1] = (110 + 140 * lum).astype(np.uint8); im[..., 2] = (20 + 150 * lum ** 2).astype(np.uint8)
        im[..., 3] = (np.clip(lum * 1.5, 0, 1) * 255).astype(np.uint8)
        Image.fromarray(im).resize((128, 128), Image.BICUBIC).save(fl)

def esporta(nome, out, raw='out_auto'):
    src = os.path.join(raw, nome)
    car = json.load(open(os.path.join(src, 'car.json'))); z = np.load(os.path.join(src, 'mesh.npz'))
    parts = []
    wl = wr = 0
    for i, b in enumerate(car['blocchi']):
        # the cabin with driver and co-driver (helmets, seats, belts): the large 'dirt' block (descriptor 636363e6 or d8d8d8ff by car; all black on PC)
        abitacolo = b['ruolo'] == 'sporco' and b['vertici'] > 200   # (the large block, 390-460 vertices: the other 'dirt' ones have under 100)
        if b['ruolo'] not in ('corpo', 'ruota', 'interno') and not abitacolo: continue   # the other 'dirt' blocks (underbody, brakes) and the shadow: unused
        v = z[f'v{i}'].astype('<f4').copy(); t = z[f't{i}'].astype('<u2')
        if MIRROR_X: v[:, 0] *= -1; v[:, 3] *= -1; t = t[:, ::-1]   # the PC models are for DirectX (left-handed)
        if FLIP_V and b['ruolo'] != 'vetro': v[:, 7] = 1.0 - v[:, 7]   # texture Y axis flipped
        if b['ruolo'] == 'ruota':
            # blocks 1 and 3 are the left wheel, 2 and 4 the right one (the same model twice): one a side is enough,
            # the PC left one mirrored sits on the right
            if i > 2: continue
            kind = (2 if i == 1 else 1) if MIRROR_X else (1 if i == 1 else 2)
            parts.append((kind, 2, (255, 255, 255, 255), v, t)); continue
        if b['ruolo'] == 'corpo': t = senza_pannelli_neri(v, t, car, z, src)
        v[:, 1] += DY
        if b['ruolo'] == 'interno' or abitacolo:
            t = senza_pannelli_neri(v, t, car, z, src, tutti=True, tol=0.15)
            if car.get('vetri'):   # (both cabin and interior); outside the cabin (past the side glass, front and rear) the lights are low down: no black there
                g = z['gv0'][:, :3]; zlo, zhi = g[:, 2].min() - 0.2, g[:, 2].max() + 0.2
                zmin = v[t, 2].min(1); zmax = v[t, 2].max(1); cy = v[t, 1].mean(1)   # (long triangles reaching the light panel too)
                tieni = ~(((zmin < zlo) | (zmax > zhi)) & (cy < 1.0))
                if (~tieni).any(): print('  interno/abitacolo: tolti', int((~tieni).sum()), 'triangles outside the cabin (lights area)')
                if (~tieni).any():
                    parts.append((0, 1, (255, 255, 255, 255), v, t[~tieni]))
                    ws = v.copy(); ws[:, :3] += ws[:, 3:6] * 0.006; parts.append((0, 4, (255, 255, 255, 255), ws, t[~tieni]))   # (its own dirt); (the rear is real bodywork with its own texture: the PIRELLI panel, the bumper)
                t = t[tieni]   # (trim covered by the glass must not hide it); the interior: black as on PC and arcade (no texture, almost black)
            parts.append((0, 0, (14, 14, 14, 255), v, t))
        else:
            parts.append((0, 1, (255, 255, 255, 255), v, t))
        if b['ruolo'] == 'corpo':
            # dirt: the body again (body_dirt* share the body's layout), pushed 6 mm out along the normal so that
            # it does not z-fight; in the game as opaque as the car is dirty
            w = v.copy(); w[:, :3] += w[:, 3:6] * 0.006
            parts.append((0, 4, (255, 255, 255, 255), w, t))
    for k, g in enumerate(car.get('vetri', [])):    # windows: translucent grey (rgba from the descriptor), no texture
        v = z[f'gv{k}'].astype('<f4').copy(); t = z[f'gt{k}'].astype('<u2')
        if MIRROR_X: v[:, 0] *= -1; v[:, 3] *= -1; t = t[:, ::-1]
        v[:, 1] += DY
        h = bytes.fromhex(g['colore_rgba'])
        parts.append((0, 3, (h[0] // 3, h[1] // 3, h[2] // 3, h[3]), v, t))   # texture 3 = vetro (un'immagine grigia): luminoso, speculare
    d = os.path.join(out, nome); os.makedirs(os.path.join(d, 'tex'), exist_ok=True)
    with open(os.path.join(d, 'car.bin'), 'wb') as f:
        f.write(b'CAR1' + struct.pack('<I', len(parts)))
        for kind, tex, rgba, v, t in parts:
            f.write(struct.pack('<5I', kind, tex, int.from_bytes(bytes(rgba), 'little'), len(v), len(t)))
            f.write(v.tobytes()); idx = t.astype('<u2').tobytes(); f.write(idx + b'\0' * (-len(idx) % 4))
    from PIL import Image
    Image.new('RGBA', (8, 8), (255, 255, 255, 255)).save(os.path.join(d, 'tex', 'glass.png'))
    for n in ('body', 'ta_tire', 'body_dirt0', 'body_dirt1', 'body_dirt2'):
        shutil.copy(os.path.join(src, 'tex', n + '.png'), os.path.join(d, 'tex', n + '.png'))
    # the wheels' hubs (x, z of the arch at negative z, then at positive z), read from the body's flank (auto/ruote.py)
    i0 = [i for i, b in enumerate(car['blocchi']) if b['ruolo'] == 'corpo'][0]
    vb = z[f'v{i0}']; tb = z[f't{i0}']
    archi = sorted(mozzi(vb, tb))
    if len(archi) == 2:
        riga = []
        for (a0, a1) in archi:
            m = (vb[:, 2] > a0 - 0.1) & (vb[:, 2] < a1 + 0.1)
            riga += [float(np.abs(vb[m, 0]).max()) - 0.18, (a0 + a1) / 2]
        open(os.path.join(d, 'hubs.txt'), 'w').write('%.3f %.3f %.3f %.3f\n' % tuple(riga))
    else:
        print('  WARNING: wheel arches found:', len(archi), '(no hubs.txt: the wheels stay where the game puts them)')
    scarichi(nome, d)
    open(os.path.join(d, 'name.txt'), 'w').write(NOMI.get(nome, nome.upper()) + '\n')
    print(nome, [(p[0], p[1], len(p[3]), len(p[4])) for p in parts], 'hubs', open(os.path.join(d, 'hubs.txt')).read().strip() if os.path.exists(os.path.join(d, 'hubs.txt')) else '-')

if __name__ == '__main__':
    a = sys.argv[1:]; out = '../segarally2/cars'
    if '--out' in a: k = a.index('--out'); out = a[k + 1]; del a[k:k + 2]
    for n in a:
        if n in ESCLUSE: print(n, 'left out (see auto/nomi.py)'); continue
        esporta(n, out)
