"""A PC stage's navigator: the zones of <stage>.nav and the PC game's voices (WAV).

  python navigatore.py <stage> <track folder>     writes <track folder>\\nav (the zones, game coordinates)
  python navigatore.py voci                       copies the WAVs into <game>/res/navi/m and /f (once)

.nav: 72-byte zones = float x, y, z, radius, then 14 ints: [flag, 0, bend kind, next kind, distance, words..., -1, ...].
The distance indexes the same table as the words (0 = 30 m, 1 = 50, 2 = 70, 3 = 100, 4 = 150, 5 = 200, 6 = 300,
7 = 400, 8 = 500, 9 = 600; 13 = none). The words index the 71-entry table in the PC game's executable
(SEGA RALLY 2.exe @0xcc7fc: the 71 male `m` first, then the 71 female `f`: from 71 up it is the same word as
that index minus 71, in the same voice). The phrase = the distance (if any), then the words in order.
(The grammar is deduced from the data of all 41 stages, not from the game's code: the order "distance, words" and
the meaning of the bend kinds should be checked by ear.)

nav (text, a zone a line):  x z radius d p1 p2 ...    (d = distance word or -1; p = indices 0-70)
"""
import os, shutil, struct, sys
import numpy as np
import strada

QUI = os.path.dirname(os.path.abspath(__file__))
from paths import PORT
from paths import BINDATA as PC
NOMI = """030 050 070 100 150 200 300 400 500 600 700 800 900 beaut bridge bump caution checkp concen congra crest doublet
easyl easyr excell finish go great hairpinl hairpinr hazard hurry ice in_gra in_tar jump keep_l keep_r k_left k_right long
maybe med_l med_r narrow no oh ohno one open outstan ov_bump ov_cres o_h_l o_h_r perfect slip sudden three th_kink tighten
turn_ar two v_l v_v_l water wide wow w_done w_out ydgreat""".split()     # (the files' order in the exe; 'concen' is mcocen)

def voci():
    for g in 'mf':
        src = os.path.join(PC, 'SEDATA', 'Navi_' + g)
        dst = os.path.join(PORT, 'res', 'navi', g)
        os.makedirs(dst, exist_ok=True)
        for n in NOMI:
            f = g + ('cocen' if n == 'concen' and g == 'm' else n) + '.wav'
            if g == 'f' and n == 'concen': f = 'fconcen.wav'
            for cand in (f, f.replace('cocen', 'concen')):
                p = os.path.join(src, cand)
                if os.path.exists(p): shutil.copy(p, os.path.join(dst, g + n + '.wav')); break
            else: print('missing', f)
    print('voices copied to', os.path.join(PORT, 'res', 'navi'))

def zone(stage, out):
    folder = os.path.join(PC, 'TENYEAR', stage)
    ground, path = strada.pc_ground(folder)
    move = strada.mover(path)
    n = open(os.path.join(folder, stage + '.nav'), 'rb').read()
    righe = []
    for k in range(len(n) // 72):
        r = n[k * 72:(k + 1) * 72]
        x, y, z, raggio = struct.unpack('<4f', r[:16])
        ints = struct.unpack('<14i', r[16:])
        p = move(np.array([[x, z]], dtype=float))[0]
        dist = ints[4] if 0 <= ints[4] <= 12 else -1
        parole = []
        for v in ints[5:]:
            if v < 0: break
            parole.append(v % 71)
        righe.append('%.2f %.2f %.1f %d %s' % (p[0], p[1], raggio, dist, ' '.join(map(str, parole))))
    open(out, 'w').write('\n'.join(righe) + '\n')
    print('navigatore: %d zone in %s' % (len(righe), out))
    for l in righe:
        a = l.split(); print('  ', ' '.join(([NOMI[int(a[3])]] if int(a[3]) >= 0 else []) + [NOMI[int(i)] for i in a[4:]]))

if __name__ == '__main__':
    if sys.argv[1:] == ['voci']: voci()
    else: zone(sys.argv[1], os.path.join(sys.argv[2], 'nav'))
