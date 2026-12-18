# A PC stage's helicopter (HERI.MOT + heri.txr) for the port: tracks/<track>/actors.bin
#   used by esporta.py
# The file's data: the body (186 triangles), the rotor (8, plane y=0, child node at (0, 2, -0.65)), the tail rotor
# (2) and the FLIGHT TRACK: 461 positions (3 floats at 0x15a0) in stage coordinates, following the road
# from about 30% to 49% of the lap (1-25 m off the line, 2-15 m up). Attitude (nose = model's +z)
# and rotation from the file's track (decoded). FPS: at 60 fps the average speed would be 100 m/s (360 km/h), at 30
# fps 50 m/s (180 km/h), plausible for a helicopter: chosen for likelihood, the file does not say
# (the game's logic runs at a fixed 1/60 s, @0x5b2230, but the ticks per animation frame were not read).
# The tail rotor sits on the tail boom (position estimated). Texture: 64x64, as on PC.
import os, struct
import numpy as np
import stage

FPS = 30.0                     # frames a second of the flight (see above)
HUB = (0.0, 2.0, -0.65)        # the rotor's node in the file
TAIL = (0.15, 2.7, -8.8)       # stimato

def heli(folder, move, lift, line):
    """(texture, actors.bin as bytes without the texture index, which esporta adds) or None"""
    mot, txr = os.path.join(folder, 'HERI.MOT'), os.path.join(folder, 'heri.txr')
    if not (os.path.exists(mot) and os.path.exists(txr)): return None
    d = open(mot, 'rb').read(); ms = stage.meshes(d)
    tex = stage.textures(txr)[:1]
    def verts(key, pivot):
        v = ms[key].astype(np.float64).reshape(-1, 8)
        out = np.zeros(len(v), [('pos', '<f4', 3), ('uv', '<f4', 2), ('rgba', 'u1', 4)])
        out['pos'] = v[:, :3] + np.array(pivot) * 0 ; out['uv'] = v[:, 6:8]; out['rgba'] = 255
        return out
    keys = sorted(ms)       # body, main rotor, tail rotor (and a quad): in the file's order
    body, rotor, tail = verts(keys[0], HUB), verts(keys[1], HUB), verts(keys[2], TAIL)
    FRAMES, track = struct.unpack_from('<I', d, 8)[0], struct.unpack_from('<I', d, 0x24)[0]   # frame count and where the flight track starts
    P = np.frombuffer(d, '<f4', offset=track, count=3 * FRAMES).reshape(FRAMES, 3).astype(np.float64)
    G = np.zeros_like(P)
    G[:, [0, 2]] = move(P[:, [0, 2]]); G[:, 1] = P[:, 1] - lift
    # attitude: the file's rotation track (at +0x28: 3 angles of 16 bits a frame, 65536 = a turn) is the root
    # node's. Order and signs found by comparing with the flight direction on 1_1 and 1_2 (the nose, the model's +z, follows
    # the velocity; up stays up): M = Rz(c) * Ry(b) * Rx(a), (a, b, c) = the three columns. Then the same
    # turn of the plane the game applies to the stage (move).
    rot = struct.unpack_from('<I', d, 0x28)[0]
    A = np.frombuffer(d, '<i4', offset=rot, count=3 * FRAMES).reshape(FRAMES, 3).astype(np.int64)
    A = ((A + 32768) % 65536 - 32768) * 2 * np.pi / 65536
    def rx(a): c, s = np.cos(a), np.sin(a); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    def ry(a): c, s = np.cos(a), np.sin(a); return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    def rz(a): c, s = np.cos(a), np.sin(a); return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    ex, ez = move(np.array([[1.0, 0.0], [0.0, 1.0]])) - move(np.array([[0.0, 0.0], [0.0, 0.0]]))   # where the stage's x and z go
    plane = np.array([[ex[0], 0, ez[0]], [0, 1, 0], [ex[1], 0, ez[1]]])
    mats = np.array([plane @ rz(c) @ ry(b) @ rx(a) for a, b, c in A])
    frames = np.concatenate([G, mats.reshape(FRAMES, 9)], 1).astype('<f4')
    # the frame where the flight passes closest to the road (the tail of the path past half way does not count): the
    # game syncs on it with the car, so helicopter and car get there together
    dist = np.array([np.linalg.norm(line - g[[0, 2]], axis=1).min() for g in G])
    meet = int(np.argmin(dist[:max(2, int(FRAMES * 0.8))]))
    head = struct.pack('<3I6fIfI', len(body), len(rotor), len(tail), *HUB, *TAIL, FRAMES, FPS, meet)
    blob = head + body.tobytes() + rotor.tobytes() + tail.tobytes() + frames.tobytes()
    print('helicopter: %d frames, %d+%d+%d vertices, meets the lap at frame %d (%.0f m from the road)' % (FRAMES, len(body), len(rotor), len(tail), meet, dist[meet]))
    return tex, blob
