"""The replay cameras of a PC stage: <stage>.pcm (or .acm/.cam/.vsc) -> DESERT's replay table in the ROM.

  python camere.py <stage> <track folder> [pcm|acm|cam|vsc]     adds the block to <track folder>\\road.bin

PC file (CAM_DATA): "CAM_DATA", u32 n, then n records of 108 bytes (little endian):
  float x, y, z           camera position (PC coordinates)
  u32 n                   (1-3, not studied)
  8 float                 four corners (x, z) of the zone where this camera is the one (the car drives through it)
  u32 + 14 values         type, 0, 0.8, ..., the zoom (8th field after the corners: 1, 12, 20, 60...), rest not studied
The arcade's table (program ROM, big endian), one a course, DESERT's at 0x135840:
  28-byte entries {from, to, 3|0, type, x, y, z} (from/to = track point 0..255 along the racing line), the first {0, 10, 3, 0, ...}
  and the last {239, 255, 3, 0, 0, 0, 0} are start and finish, ended by {-1, -1, -1, -1, 0, 0, 0}. 19 entries in all.
  Here: the middle entries become fixed cameras (0, 1) at the PC position, with the track points where the line crosses
  that camera's zone. The meaning of the types (0..5) is only guessed from the positions.
"""
import os, struct, sys
import numpy as np
import strada

QUI = os.path.dirname(os.path.abspath(__file__))
from paths import TENYEAR as PC
TABELLA = 0x135840          # DESERT's table, in the program ROM
VOCI = 19                   # the final one included
SECTORS = strada.SECTORS if hasattr(strada, 'SECTORS') else 256


def dentro(p, quad):
    """point (x, z) inside the quadrilateral (4 corners, in order)"""
    s = 0
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        c = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        s += int(c > 0) - int(c < 0)
    return abs(s) == 4


def leggi(folder, name, ext):
    d = open(os.path.join(folder, name + '.' + ext), 'rb').read()
    n = struct.unpack_from('<I', d, 8)[0]
    out = []
    for i in range(n):
        w = struct.unpack_from('<27f', d, 12 + 108 * i)
        out.append(dict(pos=list(w[0:3]), quad=[(w[4 + 2 * k], w[5 + 2 * k]) for k in range(4)],
                        mode=struct.unpack_from('<I', d, 12 + 108 * i + 0x40)[0], zoom=w[20]))
    # height 0.00 = not given (6 of SEA CLIFF's 20: they were under the map): the nearest ground + 2 m
    if any(c['pos'][1] == 0.0 for c in out):
        T = strada.pc_ground(folder)[0].reshape(-1, 3)
        for c in out:
            if c['pos'][1] == 0.0:
                near = T[np.argmin((T[:, 0] - c['pos'][0]) ** 2 + (T[:, 2] - c['pos'][2]) ** 2)]
                c['pos'][1] = float(near[1]) + 2.0
    return out


def tabella(stage, ext='pcm'):
    folder = os.path.join(PC, stage)
    ground, path = strada.pc_ground(folder)
    move, zero = strada.placement(ground, path)
    cams = leggi(folder, stage, ext)
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    L = s[-1]
    # the 256 track points: as in strada.py, the first section starts half a section before the start line
    pts = []
    for k in range(SECTORS):
        q = ((k + 0.5) / SECTORS * L) % L
        pts.append((np.interp(q, s, loop[:, 0]), np.interp(q, s, loop[:, 1])))
    voci = []
    for c in cams:
        inside = [k for k in range(SECTORS) if dentro(pts[k], c['quad'])]
        if not inside: continue
        # the longest run of consecutive points (not across the lap: from 11 to 238 for the middle entries)
        inside = [k for k in inside if 11 <= k <= 238]
        if not inside: continue
        run, best = [inside[0]], []
        for k in inside[1:]:
            if k == run[-1] + 1: run.append(k)
            else:
                if len(run) > len(best): best = run
                run = [k]
        if len(run) > len(best): best = run
        g = move(np.array([[c['pos'][0], c['pos'][2]]]))[0]
        voci.append([best[0], best[-1], (float(g[0]), float(c['pos'][1]) - zero, float(g[1]))])
    # the start camera: the one whose zone holds points 0-10 (the first)
    tabella.start = None
    for c in cams:
        if any(dentro(pts[k], c['quad']) for k in range(0, 11)):
            g = move(np.array([[c['pos'][0], c['pos'][2]]]))[0]
            tabella.start = (float(g[0]), float(c['pos'][1]) - zero, float(g[1]))
            break
    voci.sort(key=lambda v: v[0])
    # no overlaps: each begins after the previous ends; gaps = the previous one carries on
    out = []
    for v in voci:
        if out and v[0] <= out[-1][1]: v[0] = out[-1][1] + 1
        if v[0] > v[1]: continue
        out.append(v)
    while len(out) > VOCI - 3:        # too many: drop the shortest
        out.pop(min(range(len(out)), key=lambda i: out[i][1] - out[i][0]))
    for i, v in enumerate(out):       # no gaps
        v[0] = 11 if i == 0 else out[i - 1][1] + 1
    if out: out[-1][1] = 238
    return out


def blocco(voci):
    b = b''
    b += struct.pack('>4I3f', 0, 10, 3, 0, 10.1, 5.78, 221.34)          # DESERT's start, as it is
    for a, z, p in voci:
        b += struct.pack('>4I3f', a, z, 0, 1, *p)
    b += struct.pack('>4I3f', 239, 255, 3, 0, 0.0, 0.0, 0.0)
    b += struct.pack('>4i3f', -1, -1, -1, -1, 0.0, 0.0, 0.0)
    b += b'\0' * (28 * VOCI - len(b))
    assert len(b) == 28 * VOCI
    return b


START = 0x134968           # the start camera (same structure)
STRUCT = 0x1349b8           # DESERT's 4 cameras (after the start one at 0x134968): structures of 0x50 bytes, the position (3 floats) first


def scrivi(road, blk, voci):
    d = open(road, 'rb').read()
    mine = [0x80000000 | TABELLA, 0x80000000 | START] + [0x80000000 | (STRUCT + 0x50 * k) for k in range(4)]
    out, p = b'', 0
    while p + 8 <= len(d):
        a, n = struct.unpack_from('<II', d, p)
        if a not in mine: out += d[p:p + 8 + n]
        p += 8 + n
    out += struct.pack('<II', 0x80000000 | TABELLA, len(blk)) + blk
    if tabella.start:
        out += struct.pack('<II', 0x80000000 | START, 12) + struct.pack('>3f', *tabella.start)
    # the game's 4 replay cameras (fixed structures): 4 of the PC ones, spread over the lap
    scelte = [voci[min(len(voci) - 1, int((k + 0.5) * len(voci) / 4))][2] for k in range(4)]
    for k in range(4):
        v = scelte[k]
        out += struct.pack('<II', 0x80000000 | (STRUCT + 0x50 * k), 12) + struct.pack('>3f', *v)
    open(road, 'wb').write(out)


def applica(stage, folder, ext='pcm'):
    """the replay's cameras of a stage into <folder>/road.bin and <folder>/cams"""
    v = tabella(stage, ext)
    assert v, 'no camera on the lap'
    for a, z, p in v: print('    points %3d-%3d  camera (%.1f %.1f %.1f)' % (a, z, *p))
    scrivi(os.path.join(folder, 'road.bin'), blocco(v), v)
    # every PC camera (not only those on the lap) for the replay: x y z and the four corners (x z), in game coordinates
    pcf = os.path.join(PC, stage)
    ground, path = strada.pc_ground(pcf)
    move, zero = strada.placement(ground, path)
    with open(os.path.join(folder, 'cams'), 'w') as f:
        n = 0
        for c in leggi(pcf, stage, ext):
            g = move(np.array([[c['pos'][0], c['pos'][2]]]))[0]
            q = move(np.array(c['quad'], dtype=float))
            f.write('%.2f %.2f %.2f ' % (g[0], float(c['pos'][1]) - zero, g[1]) + ' '.join('%.2f %.2f' % (x, z) for x, z in q) + ' %d %.2f\n' % (c['mode'], c['zoom']))
            n += 1
    print('cams: %d cameras in %s' % (n, os.path.join(folder, 'cams')))
    print('cameras: %d entries in %s' % (len(v), os.path.join(folder, 'road.bin')))


if __name__ == '__main__':
    stage, folder = sys.argv[1], sys.argv[2]
    ext = sys.argv[3] if len(sys.argv) > 3 else next((e for e in ('pcm', 'cam', 'acm', 'vsc') if os.path.exists(os.path.join(PC, stage, stage + '.' + e))), 'pcm')
    applica(stage, folder, ext)
