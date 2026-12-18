# Converts the cars of Sega Rally 2 PC (10 Year Championship) into a neutral package for the port.
#   python auto/importa_auto.py <NAME>... | --tutte (all)  [--out folder]
# For each car (a folder of BINDATA) writes <out>/<NAME>/:
#   car.json   the blocks' roles (body, 4 wheels, extras), colours, bounds, textures used
#   mesh.npz   per block: v (n,8 = pos, normal, uv) and t (m,3)
#   tex/*.png  body, body_dirt0-2, tyres (tarmac, snow, gravel): as on PC
import sys, os, json, glob, struct
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from mdl import mesh
from stage import textures

from paths import BINDATA as BIN
TEX = ['body', 'body_dirt0', 'body_dirt1', 'body_dirt2', 'ta_tire', 'sn_tire', 'de_tire', 'tire_dirt0', 'tire_dirt1', 'option']

def sposta(raw, v):
    """A block's vertices, moved as its node: the block record [vb, ib, head, nv, ...] is pointed at by the node
    (word at the start of a row), which has its translation at +0x20 (the Evo VI's glass; zero on the other cars)."""
    key = v[:1].tobytes()
    for o in range(0x20, len(raw) - 31, 32):
        vb, ib, testa, nv, ni, one, ten = struct.unpack_from('<7I', raw, o)
        if one == 1 and ten == 10 and nv == len(v) and raw[vb:vb + 32] == key:
            for n in range((o + 32 + 15) // 16 * 16, len(raw) - 0x30, 16):
                if struct.unpack_from('<I', raw, n)[0] == o:
                    tr = np.array(struct.unpack_from('<3f', raw, n + 0x20), np.float32)
                    if np.abs(tr).max() < 20 and np.abs(tr).max() > 1e-3:
                        w = v.copy(); w[:, :3] += tr; print('    glass moved by', tr.round(3))
                        return w
    return v


def ruoli(blocks):
    """0 = body; 4 equal small blocks (radius ~0.3) = wheels; then by the block's descriptor (first 8 bytes):
    d8d8d8ff40404000 = interior (opaque, body texture); other textured ones (varying uv) = dirt layer (drawn
    over the body with body_dirt*); untextured = shadow / dark translucent parts (unused)"""
    out = ['extra'] * len(blocks)
    out[0] = 'corpo'
    for i, (_, v, _) in enumerate(blocks[1:5], 1):
        ext = v[:, :3].max(0) - v[:, :3].min(0)
        out[i] = 'ruota' if ext.max() < 1.0 and abs(ext[1] - ext[2]) < 0.1 else 'extra'
    for i, (d, v, _) in enumerate(blocks):
        if out[i] == 'extra':
            senza_uv = np.ptp(v[:, 6:], axis=0).max() < 1e-6
            out[i] = 'ombra' if senza_uv else 'interno' if d[:8].hex() == 'd8d8d8ff40404000' else 'sporco'
    return out

def importa(nome, out):
    cart = os.path.join(BIN, nome)
    r = [p for p in glob.glob(os.path.join(cart, 'r_*.mdl')) if os.path.basename(p)[2:-4].lower() == nome.lower()] or glob.glob(os.path.join(cart, 'r_*.mdl'))
    if not r: return None
    blocks = [b for b in mesh(r[0]) if len(b[1])]
    rl = ruoli(blocks)
    dest = os.path.join(out, nome); os.makedirs(os.path.join(dest, 'tex'), exist_ok=True)
    arr = {}
    info = []
    for i, (d, v, t) in enumerate(blocks):
        arr[f'v{i}'], arr[f't{i}'] = v, t
        f = struct.unpack('<8f', d)
        col = d[:4].hex() if rl[i] in ('ombra', 'sporco') else None
        info.append({'ruolo': rl[i], 'vertici': len(v), 'triangoli': len(t), 'colore_argb_testa': col,
                     'senza_uv': bool(np.ptp(v[:, 6:], axis=0).max() < 1e-6), 'offset': [round(x, 4) for x in f[:3]] if rl[i] == 'ruota' else None})
    # windows: the r_ model has none, the middle distance one (m_) does: a block without uv at window height, translucent grey
    mm = glob.glob(os.path.join(cart, 'm_*.mdl'))
    vetri = [(d, v, t) for d, v, t in (mesh(mm[0]) if mm else []) if len(v) and d[:4].hex() == '98989896' and v[:, 1].min() > 0.2]   # (translucent grey descriptor at window height: the uv do not matter, the glass has its own)
    if mm and vetri:   # the glass may be in its node's coordinates (LANEVO6): the node's translation must be added
        raw = open(mm[0], 'rb').read(); vetri = [(d, sposta(raw, v), t) for d, v, t in vetri]
    # the glass of the detailed r_ model (node coordinates) fits the openings of its bodywork: the m_ one
    # has another shape (offset on the Lancers). m_ only when r_ has none.
    raw = open(r[0], 'rb').read()
    fini = [(d, sposta(raw, v), t) for d, v, t in mesh(r[0]) if len(v) and d[:4].hex() == '98989896']
    if fini: vetri = fini
    if nome in ('RALLY0', 'RALLY1') and mm:   # the 037s: the data has no whole rear window: block 5 of m_ (low detail interior) only has the two slanted pillars of it (4 triangles, x +-0.45..0.53, from y 1.09 z -0.59 to y 0.68 z -1.66). The window is the slanted quad between them (derived from them: the one thing not read from the data)
        for d, v, t in mesh(mm[0]):
            if len(v) == 44 and v[:, 1].min() > 0.2 and v[:, 2].min() < -1.5:
                pil = []
                for tri in t:
                    p3 = v[tri, :3]; n = np.cross(p3[1] - p3[0], p3[2] - p3[0]); n = n / (np.linalg.norm(n) + 1e-9)
                    if p3[:, 2].mean() < -0.4 and 0.5 < n[1] < 0.97: pil += [p3[k] for k in range(3)]
                pil = np.array(pil)
                if len(pil):
                    ang = []
                    for sg in (-1, 1):   # each side: the high point and the low one, from the inner edge
                        q = pil[pil[:, 0] * sg > 0]
                        alto = q[q[:, 1] > q[:, 1].max() - 0.01]; basso = q[q[:, 1] < q[:, 1].min() + 0.01]
                        ang.append((alto[np.argmin(abs(alto[:, 0]))], basso[np.argmin(abs(basso[:, 0]))]))
                    (a_l, b_l), (a_r, b_r) = ang
                    pos = np.array([a_l, a_r, b_r, b_l], np.float32)
                    nn = np.cross(pos[1] - pos[0], pos[2] - pos[0]); nn /= np.linalg.norm(nn)
                    if nn[1] < 0: nn = -nn
                    vv = np.zeros((4, 8), np.float32); vv[:, :3] = pos; vv[:, 3:6] = nn
                    vetri.append((bytes.fromhex('ffffffc8') + d[4:], vv, np.array([[0, 1, 2], [0, 2, 3]], t.dtype)))
    for k, (d, v, t) in enumerate(vetri):
        arr[f'gv{k}'], arr[f'gt{k}'] = v, t
    np.savez_compressed(os.path.join(dest, 'mesh.npz'), **arr)
    usate = []
    nomi = [n for n in TEX if os.path.exists(os.path.join(cart, n + '.txr')) and textures(os.path.join(cart, n + '.txr'))]
    imgs = [textures(os.path.join(cart, n + '.txr'))[0] for n in nomi]
    for n, t in zip(nomi, imgs):
        Image.fromarray(t).save(os.path.join(dest, 'tex', n + '.png')); usate.append(n)
    allv = np.concatenate([b[1][:, :3] for b in blocks if True])
    json.dump({'vetri': [{'vertici': len(v), 'triangoli': len(t), 'colore_rgba': d[:4].hex()} for d, v, t in vetri], 'auto': nome, 'modello': os.path.basename(r[0]), 'blocchi': info, 'texture': usate,
               'min': allv.min(0).round(3).tolist(), 'max': allv.max(0).round(3).tolist()}, open(os.path.join(dest, 'car.json'), 'w'), indent=1)
    return rl, len(usate), allv

if __name__ == '__main__':
    a = sys.argv[1:]; out = 'out_auto'
    if '--out' in a: k = a.index('--out'); out = a[k + 1]; del a[k:k + 2]
    nomi = sorted(d for d in os.listdir(BIN) if os.path.isdir(os.path.join(BIN, d)) and glob.glob(os.path.join(BIN, d, 'r_*.mdl'))) if '--tutte' in a else a
    for n in nomi:
        res = importa(n, out)
        if res: rl, nt, allv = res; print(f"{n:9} blocchi {len(rl)}: corpo {rl.count('corpo')} ruote {rl.count('ruota')} interno {rl.count('interno')} sporco {rl.count('sporco')} ombra {rl.count('ombra')}  texture {nt}  dim {(allv.max(0)-allv.min(0)).round(2)}")
        else: print(n, 'no r_* model')
