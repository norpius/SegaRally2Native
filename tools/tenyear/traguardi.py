# Finish and checkpoint arch of a PC stage.
#   python traguardi.py <PC stage folder> <port track folder>      (writes <track>/gates)
#
# What the files say (stage folder, 10 Year exe @0x462440):
#   finish.mdl     arch reading FINISH. Its position record is a copy of another stage's
#                  (107 50 -384 appears in 1_1, 2_4, 5_3...), so not data: the arch stands on the start
#                  of the line (.lin point 0), across the road.
#   cp_1..cp_7.mdl 7 places round the lap. The 416-byte ones are only a zone (circle of radius +0x13c);
#                  the one of about 3.9 KB (arch reading CHECK POINT) is the real checkpoint: the game has
#                  one a stage (index table at 0x49dc14, 0 = none: 1_4, 2_1, 4_4, 7_1).
#   Records in the .mdl, at len-0x60: x y z (float), at +0x14 the turn about y (u16, 65536 = a turn; the
#   driving direction is (sin, cos)). The lettering is in finish.txr (64x64: CHECK POINT / FINISH).
import os, struct, sys
import numpy as np
import stage, strada
def record(d):
    o = len(d) - 0x60
    x, y, z = struct.unpack_from('<3f', d, o)
    return np.array([x, y, z]), struct.unpack_from('<H', d, o + 0x14)[0] * 2 * np.pi / 65536
def heading(path, s0=0.0):
    """driving direction (angle as in the .mdl) and point of the racing line at the start"""
    f = path[2] - path[-2]
    return np.arctan2(f[0], f[1]) % (2 * np.pi)
def ground_y(T, x, z):
    v = T.reshape(-1, 3)
    return float(v[np.argmin((v[:, 0] - x) ** 2 + (v[:, 2] - z) ** 2)][1])
def gates(folder):
    """[(kind, file name, PC position, turn)]: the finish and the checkpoint arches"""
    T, path = strada.pc_ground(folder)
    out = []
    p = path[0]
    out.append(('finish', 'finish.mdl', np.array([p[0], ground_y(T, p[0], p[1]), p[1]]), heading(path)))
    for i in range(1, 8):
        f = os.path.join(folder, 'cp_%d.mdl' % i)
        if os.path.exists(f) and os.path.getsize(f) > 1000:
            d = open(f, 'rb').read(); pos, yaw = record(d)
            if pos[1] == 0: pos[1] = ground_y(T, pos[0], pos[2])
            out.append(('cp', 'cp_%d.mdl' % i, pos, yaw))
    return out, path
def models(folder, tex):
    """an arch's pieces: [(triangles (n,3,8), texture index)], with finish.txr's textures added to tex"""
    base = len(tex)
    tex += stage.textures(os.path.join(folder, 'finish.txr'))
    cache = {}
    def load(name):
        if name not in cache:
            d = open(os.path.join(folder, name), 'rb').read()
            ms, parts = stage.meshes(d), []
            for o in range(0, len(d) - 16, 32):
                a, b, _, t = struct.unpack_from('<4I', d, o)
                if a in ms and b == a + 0x20 and t < 2: parts.append((ms[a], base + t))
            cache[name] = parts
        return cache[name]
    return load
def instances(folder, tex):
    """the arches' triangles in PC coordinates, like stage.load's trees: (tris, tid)"""
    gs, path = gates(folder)
    load = models(folder, tex)
    tris, tid = [], []
    for kind, name, pos, yaw in gs:
        c, s = np.cos(yaw), np.sin(yaw)
        for m, t in load(name):
            v = m.copy().astype(np.float64)
            p = v[:, :, :3].copy()
            v[:, :, 0] = p[:, :, 0] * c + p[:, :, 2] * s + pos[0]
            v[:, :, 1] = p[:, :, 1] + pos[1]
            v[:, :, 2] = -p[:, :, 0] * s + p[:, :, 2] * c + pos[2]
            tris.append(v); tid += [t] * len(v)
    # the advertising bands of the start (start_parts.mdl): drawn ALREADY in the stage's orientation (the long
    # axis is the road's: x on 1_1, z on 1_2 and 2_1), a narrow corridor (+-3..5 m) opening as a funnel
    # at both ends: no turn, only a shift. The centre is finish.mdl's position record when
    # it falls within 25 m of the line's start (1_2), else the line's start (the record is often zero
    # or a copy of another stage's).
    f = os.path.join(folder, 'start_parts.mdl')
    if os.path.exists(f) and os.path.exists(os.path.join(folder, 'start_parts.txr')):
        base = len(tex); tex += stage.textures(os.path.join(folder, 'start_parts.txr'))
        pos = gs[0][2].copy()
        fm = os.path.join(folder, 'finish.mdl')
        if os.path.exists(fm):
            rp, _ = record(open(fm, 'rb').read())
            if np.hypot(rp[0] - pos[0], rp[2] - pos[2]) < 25 and abs(rp[0]) + abs(rp[2]) > 1: pos[[0, 2]] = rp[[0, 2]]
        pos[1] = ground_y(strada.pc_ground(folder)[0], pos[0], pos[2])
        d = open(f, 'rb').read()
        ms = list(stage.meshes(d).values())
        # usually the bands start at height 0; on 6_4 the file has them at road height already (29.7 m) and adding it
        # un'altra volta volavano a 60 m
        low = min((m[:, :, 1].min() for m in ms), default=0.0)
        if abs(low - pos[1]) < abs(low): pos[1] = 0.0
        for m in ms:
            v = m.copy().astype(np.float64)
            v[:, :, 0] += pos[0]; v[:, :, 1] += pos[1]; v[:, :, 2] += pos[2]
            tris.append(v); tid += [base] * len(v)
    return tris, tid

def main(folder, out):
    """<track>/gates: a line per arch 'cp <track point 0..256>' + 'lap 256'.
    Track point = length along the line / step + 0.5 (as strada.py's sectors: the first is centred on -0.5)"""
    gs, path = gates(folder)
    loop = np.vstack([path, path[:1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))]
    step = s[-1] / strada.SECTORS
    lines = []
    for kind, name, pos, yaw in gs:
        if kind != 'cp': continue
        q = pos[[0, 2]]
        a, b = loop[:-1], loop[1:]
        ab = b - a; u = np.clip(((q - a) * ab).sum(1) / (ab * ab).sum(1).clip(1e-9), 0, 1)
        d = np.linalg.norm(a + ab * u[:, None] - q, axis=1); i = int(np.argmin(d))
        arc = s[i] + u[i] * np.linalg.norm(ab[i])
        lines.append('cp %.2f' % ((arc / step + 0.5) % strada.SECTORS))
        print('checkpoint %s: %.0f m from the start (%.1f m off the line), point %.1f' % (name, arc, d[i], arc / step + 0.5))
    lines.append('lap %d' % strada.SECTORS)
    open(os.path.join(out, 'gates'), 'w').write('\n'.join(lines) + '\n')
if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
