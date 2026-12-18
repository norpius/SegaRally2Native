# Imports a stage of Sega Rally 2 PC into the port as a new SELECT COURSE card.
#   python nuova_pista.py <stage, e.g. 2_1> <NAME> [card picture, 0..1 of the lap]
# Creates <game>/tracks/<name>/ (road, scenery, card) and the START screen in textures/2d/.
# The game must be closed or restarted; nothing to rebuild.
import os, shutil, struct, sys
import numpy as np
import carta, copertura, esporta, navigatore, stage, strada, traguardi

QUI = os.path.dirname(os.path.abspath(__file__))
from paths import PORT, WORK
from paths import TENYEAR as PC

def numero(nome):
    """as the port's pc_track_id() (FNV-1a of the folder's name)"""
    h = 2166136261
    for c in nome.encode(): h = ((h ^ c) * 16777619) & 0xFFFFFFFF
    return h

def innevata(folder):
    """true when the textures under the racing line are light and not warm (snow or ice)"""
    name, T, tid, tex = stage.load(folder)
    d = open(os.path.join(folder, name + '.lin'), 'rb').read()
    linea = np.array([struct.unpack_from('<4f', d, 8 + 16 * i) for i in range(struct.unpack_from('<I', d, 4)[0])])[:, [0, 2]]
    P = T[:, :, :3]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    piano = np.abs(n[:, 1]) > 0.8 * np.linalg.norm(n, axis=1)
    c = P[piano][:, :, [0, 2]].mean(1)
    vicino = np.zeros(len(c), bool)
    for i in range(0, len(c), 4000):
        vicino[i:i + 4000] = (((c[i:i + 4000, None] - linea[None]) ** 2).sum(-1) < 3 ** 2).any(1)
    medie = np.array([t[:, :, :3].reshape(-1, 3).mean(0) for t in tex])
    r, g, b = medie[tid[piano][vicino]].mean(0)
    luce = 0.3 * r + 0.59 * g + 0.11 * b
    neve = luce > 170 and b >= r - 6
    print('road: colour %d %d %d -> %s' % (r, g, b, 'NEVE' if neve else 'not snowy'))
    return neve

def asfalto(folder, out):
    """for each point of the racing line (game coordinates): is it tarmac underneath? (grey and not light)"""
    name, T, tid, tex = stage.load(folder)
    ground, path = strada.pc_ground(folder)
    move = strada.placement(ground, path)[0]
    d = open(os.path.join(folder, name + '.lin'), 'rb').read()
    linea = np.array([struct.unpack_from('<4f', d, 8 + 16 * i) for i in range(struct.unpack_from('<I', d, 4)[0])])[:, [0, 2]]
    P = T[:, :, :3]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    piani = np.nonzero(np.abs(n[:, 1]) > 0.8 * np.linalg.norm(n, axis=1))[0]
    A, U = P[piani][:, :, [0, 2]], T[piani][:, :, 6:8]
    lo, hi = A.min(1), A.max(1)
    tar, luce = [], []
    codice = strada.superfici(folder, lambda x: x)
    for p in linea:
        e, l = 0.0, 1.0
        for i in np.nonzero(((lo <= p) & (p <= hi)).all(1))[0]:
            a, b, c = A[i]
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9: continue
            w0 = ((b[1] - c[1]) * (p[0] - c[0]) + (c[0] - b[0]) * (p[1] - c[1])) / den
            w1 = ((c[1] - a[1]) * (p[0] - c[0]) + (a[0] - c[0]) * (p[1] - c[1])) / den
            if min(w0, w1, 1 - w0 - w1) < -0.01: continue
            k = np.linalg.norm(T[piani[i], :, 3:6], axis=1) @ [w0, w1, 1 - w0 - w1]
            if k >= 0.02: l = 0.4 + 0.6 * min(k, 1.0)     # the same baked light as esporta.py
            e = float(codice(p, w0 * P[piani[i], 0, 1] + w1 * P[piani[i], 1, 1] + (1 - w0 - w1) * P[piani[i], 2, 1]) in (0, 1, 8, 9))
            break
        tar.append(e); luce.append(l)
    np.column_stack([move(linea), tar]).astype('<f4').tofile(out)
    liscia = np.mean([np.roll(luce, k) for k in range(-2, 3)], 0)
    # under a long tunnel or bridge the light falls with the distance from the mouth, as on the scenery (copertura.py)
    cs, _, _, ctetto, cdin = copertura.calcola(folder)
    for i, p in enumerate(linea):
        j = int(np.argmin(((cs[:, [0, 2]] - p) ** 2).sum(1)))
        liscia[i] *= copertura.fattore(cdin[j]) if np.isfinite(ctetto[j]) else 1.0
    print('tunnel: light from %.2f' % liscia.min())
    np.column_stack([move(linea), liscia]).astype('<f4').tofile(os.path.join(os.path.dirname(out), 'light'))
    print('light on the line: from %.2f to %.2f' % (liscia.min(), liscia.max()))
    print('tarmac: %.0f%% of the lap' % (100 * np.mean(tar)))

def main(codice, nome, foto=0.22, crom=None):
    nome = nome.upper()
    carta.scritta(nome)                                   # at once, if it has letters not drawn
    folder = os.path.join(PC, codice)
    if not os.path.isdir(folder): sys.exit('stage not found: ' + folder)
    corto = nome.lower().replace(' ', '_')
    out = os.path.join(PORT, 'tracks', corto)
    lavoro = os.path.join(WORK, 'piste', corto)
    os.makedirs(lavoro, exist_ok=True)
    print('--- road'); strada.main(folder, crom or os.path.join(PORT, 'data', 'banked_crom.bin'), os.path.join(lavoro, 'road.bin'))
    print('--- scenario'); esporta.main(folder, os.path.join(lavoro, 'scene.bin'))
    print('--- card and START screen')
    carta.card(carta.views(folder)(foto), os.path.join(lavoro, 'card.png'), nome, '10 YEARS  ' + codice.replace('_', '-'))
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'stage'), 'w').write(codice + '\n')   # the PC game's code: the 10 YEAR menu groups by its number
    neve = os.path.join(out, 'snow')
    if innevata(folder): open(neve, 'w').close()           # white dust (can also be created or removed by hand)
    elif os.path.exists(neve): os.remove(neve)
    asfalto(folder, os.path.join(out, 'asphalt'))
    navigatore.zone(codice, os.path.join(out, 'nav'))              # the PC navigator's words
    traguardi.main(folder, out)                             # the checkpoint's track point (the arches are in the scenery)
    pozze = os.path.join(lavoro, 'road.bin.pozze')          # cells with WATER ground (code 4): x z of the centre, float32
    if os.path.exists(pozze): np.loadtxt(pozze, ndmin=2)[:, :2].astype('<f4').tofile(os.path.join(out, 'water'))
    elif os.path.exists(os.path.join(out, 'water')): os.remove(os.path.join(out, 'water'))
    for f in ('road.bin', 'scene.bin', 'card.png'): shutil.move(os.path.join(lavoro, f), os.path.join(out, f))
    elicottero = os.path.join(lavoro, 'actors.bin')          # the helicopter's flight (attori.py), if the stage has one
    if os.path.exists(elicottero): shutil.move(elicottero, os.path.join(out, 'actors.bin'))
    elif os.path.exists(os.path.join(out, 'actors.bin')): os.remove(os.path.join(out, 'actors.bin'))
    os.makedirs(os.path.join(PORT, 'textures', '2d'), exist_ok=True)
    due_d = os.path.join(PORT, 'textures', '2d', f'pc_{corto}_start')
    carta.start(folder, os.path.join(PORT, 'textures', '2d', 'forest_start.png'), due_d + '.png', nome)
    with open(due_d + '.txt', 'w') as f:
        f.write(f'# START!! della pista {corto} (sulle celle di quella di DESERT)\nrect 0 0 62 48\nwhen fffffff0 {numero(corto)}\n')
        f.write(open(os.path.join(QUI, 'start_celle.txt')).read())
    print('done:', os.path.normpath(out))

if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit('usage: python nuova_pista.py <stage> <NAME> [0..1]')
    main(sys.argv[1], sys.argv[2], *map(float, sys.argv[3:4]))
