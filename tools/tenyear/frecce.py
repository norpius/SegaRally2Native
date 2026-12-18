# A track's navigator arrows, from the PC game's calls (<stage>.nav).
#   python frecce.py                 redoes the arrows of every track (tracks/*/road.bin) and their nav files
# From the file: where the call is made, its kind (1-30), the words. The arrow's side is the kind's (found once
# by comparing all 41 stages with their road: each kind is one side in 90-100% of cases; the words med_l /
# med_r say the opposite of the side drawn, so they are not used for it); how tight it is comes from the bend.
import glob, os, struct
import numpy as np
import navigatore, strada

# arcade signs (photographed one by one): (number, the original sound word; None = never used in the arcade lists)
CARTELLI = {'bump': (3, 192), 'caution': (2, None), 'narrow': (17, None), 'ch_left': (25, 378), 'ch_right': (27, 250),
            'easy_left': (5, 252), 'easy_right': (7, 259), 'mid_left': (26, 325), 'mid_right': (28, 276),
            'h_left': (8, 325), 'h_right': (9, 297), 'k_left': (12, 325), 'k_right': (14, 299),
            'long_easy_left': (19, 256), 'long_easy_right': (20, 270), 'long_mid_left': (23, 326), 'long_mid_right': (24, 277)}
LATO = {t: 'left' for t in (6, 9, 12, 13, 18, 20, 22, 24, 25, 29)}
LATO.update({t: 'right' for t in (8, 10, 15, 19, 21, 23, 26, 27, 30)})
DIST = [30, 50, 70, 100, 150, 200, 300, 400, 500, 600, 700, 800, 900]
NOTES_AT = strada.NOTES_AT

def chiamate(folder):
    """[(track point 0..255, sign name)] in lap order"""
    stage_name = os.path.basename(os.path.normpath(folder))
    _, path = strada.pc_ground(folder)
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    L = s[-1]
    at = lambda q: np.array([np.interp(q % L, s, loop[:, 0]), np.interp(q % L, s, loop[:, 1])]).T
    q = np.arange(0, L, 3.0)
    f = at(q + 6) - at(q - 6); f /= np.linalg.norm(f, axis=1, keepdims=True)
    g = np.roll(f, -1, 0)
    turn = np.degrees(np.arctan2(g[:, 0] * f[:, 1] - g[:, 1] * f[:, 0], (f * g).sum(1)))      # > 0: a destra
    nav = open(os.path.join(folder, stage_name + '.nav'), 'rb').read()
    out = {}
    for k in range(len(nav) // 72):
        x, _, z, _ = struct.unpack_from('<4f', nav, 72 * k)
        ints = struct.unpack_from('<14i', nav, 72 * k + 16)
        kind, dist, words = ints[2], ints[4], []
        for v in ints[5:]:
            if v < 0: break
            words.append(navigatore.NOMI[v % 71])
        here = s[np.argmin(((loop - (x, z)) ** 2).sum(1))]
        jump = 'bump' in words or 'jump' in words
        if 'bridge' in words: name = 'narrow'
        elif kind in (1, 4): name = 'bump'
        elif kind == 28: name = 'caution'
        elif kind == 5: name = 'ch_left'
        elif kind == 7: name = 'ch_right'
        elif kind in LATO:
            side = LATO[kind]
            sign = 1 if side == 'right' else -1
            # the bend announced: the first on the kind's side, from just before the point the distance leads to
            start = int(((here + 20 + 0.3 * (DIST[dist] if 0 <= dist < len(DIST) else 0)) % L) / 3)
            angle = length = 0.0
            for j in range(start, start + 100):
                if turn[j % len(q)] * sign > 1.1:
                    while turn[j % len(q)] * sign > 1.1 and length < 300:
                        angle += abs(turn[j % len(q)]); length += 3; j += 1
                    if angle >= 15: break
                    angle = length = 0.0
            if angle < 15 and jump: name = 'bump'
            else:
                size = 'easy' if angle < 40 else 'mid' if angle < 70 else 'h' if angle < 115 else 'k'
                if length > 90 and size in ('easy', 'mid'): size = 'long_' + size
                name = size + '_' + side
        else: continue
        out.setdefault(int(here / L * strada.SECTORS) % strada.SECTORS, name)
    return sorted(out.items())[:24]

def blocco(called):
    notes = b''
    for point, name in called:
        sign, call = CARTELLI[name]
        notes += struct.pack('>6i', point, -1, 3, sign, -1, call or 0)
    return notes + struct.pack('>6i', -1, 0, 0, 0, 0, 0)

def rifai(road, folder):
    """replaces the arrows block of an existing road.bin"""
    d = open(road, 'rb').read()
    at, n = struct.unpack_from('<II', d, 0)
    assert at == (0x80000000 | NOTES_AT)
    called = chiamate(folder)
    notes = blocco(called)
    open(road, 'wb').write(struct.pack('<II', at, len(notes)) + notes + d[8 + n:])
    return called

if __name__ == '__main__':
    qui = os.path.dirname(os.path.abspath(__file__))
    for t in sorted(glob.glob(os.path.join(qui, '..', 'segarally2', 'tracks', '*', ''))):
        stage_name = open(os.path.join(t, 'stage')).read().strip()
        folder = os.path.join(navigatore.PC, 'TENYEAR', stage_name)
        called = rifai(os.path.join(t, 'road.bin'), folder)
        print(os.path.basename(os.path.normpath(t)), len(called), ' '.join('%d:%s' % c for c in called))
