"""The CAR menu's picture of an imported car (cars/<NAME>/preview.jpg, 960x540): a front three-quarter view drawn
here from the converted model and its own textures, without starting the game."""
import os, struct
import numpy as np
from PIL import Image

W, H = 1920, 1080        # drawn at twice the size, then reduced


def read_car(car):
    """cars/<NAME>/car.bin (esporta_auto.py): (vertices, triangles, texture or None, colour, opacity) for each part,
    the wheels put at the two axles of hubs.txt, the dirt layers left out"""
    d = open(os.path.join(car, 'car.bin'), 'rb').read()
    tex = {k: np.array(Image.open(os.path.join(car, 'tex', n + '.png')).convert('RGB'), np.float32) for k, n in ((1, 'body'), (2, 'ta_tire'))}
    hubs = os.path.join(car, 'hubs.txt')
    hubs = [float(x) for x in open(hubs).read().split()] if os.path.exists(hubs) else [0.65, -1.0, 0.65, 1.0]
    parts, o = [], 8
    for _ in range(struct.unpack_from('<I', d, 4)[0]):
        kind, texture, rgba, nv, nt = struct.unpack_from('<5I', d, o); o += 20
        v = np.frombuffer(d, '<f4', nv * 8, o).reshape(nv, 8).astype(float); o += nv * 32
        t = np.frombuffer(d, '<u2', nt * 3, o).reshape(nt, 3); o += (nt * 6 + 3) // 4 * 4
        if texture == 4: continue
        colour = np.array([rgba & 255, rgba >> 8 & 255, rgba >> 16 & 255], np.float32)
        glass = texture == 3
        look = (tex.get(texture), np.array((70, 90, 110), np.float32) if glass else colour, 0.55 if glass else 1.0)
        for x, z in (((hubs[0], hubs[1]), (hubs[2], hubs[3])) if kind else ((0.0, 0.0),)):
            w = v.copy()
            w[:, 0] += -x if kind == 1 else x; w[:, 2] += z      # (kind 1: the rim faces -x)
            w[:, 0] *= -1; w[:, 3] *= -1            # (left-handed, as the PC game: else the writing comes out mirrored)
            parts.append((w, t, *look))
    return parts


def preview(car, out, yaw=35.0, pitch=14.0):
    parts = read_car(car)
    cy, sy, cp, sp = np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    R = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    V = np.concatenate([p[0][:, :3] for p in parts])
    mid = (V.max(0) + V.min(0)) / 2
    seen = (V - mid) @ R.T
    scale = min(0.82 * W / np.ptp(seen[:, 0]), 0.72 * H / np.ptp(seen[:, 1]))
    cx, cyy = (seen[:, 0].max() + seen[:, 0].min()) / 2, (seen[:, 1].max() + seen[:, 1].min()) / 2
    g = np.linspace(0, 1, H)[:, None, None]
    img = (np.array((46, 52, 62)) * (1 - g) + np.array((12, 14, 18)) * g) * np.ones((1, W, 1))
    zb = np.full((H, W), -np.inf)
    light = np.array((0.35, 0.75, 0.56))
    for v, tris, t, colour, alpha in parts:
        p = (v[:, :3] - mid) @ R.T
        n = v[:, 3:6] @ R.T
        xy = np.stack([W / 2 + (p[:, 0] - cx) * scale, H / 2 - (p[:, 1] - cyy) * scale], 1)
        for tri in tris:
            a, b, c = xy[tri]
            den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(den) < 1e-9: continue
            x0, y0 = np.maximum(np.floor(xy[tri].min(0)), 0).astype(int)
            x1, y1 = np.minimum(np.ceil(xy[tri].max(0)), (W - 1, H - 1)).astype(int)
            if x1 < x0 or y1 < y0: continue
            yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            w0 = ((b[1] - c[1]) * (xx - c[0]) + (c[0] - b[0]) * (yy - c[1])) / den
            w1 = ((c[1] - a[1]) * (xx - c[0]) + (a[0] - c[0]) * (yy - c[1])) / den
            w = np.stack([w0, w1, 1 - w0 - w1], -1)
            inside = (w >= -0.001).all(-1)
            if not inside.any(): continue
            w, px, py = w[inside], xx[inside], yy[inside]
            depth = w @ p[tri, 2]
            near = depth > zb[py, px]
            if not near.any(): continue
            w, px, py, depth = w[near], px[near], py[near], depth[near]
            normal = w @ n[tri]
            normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-9
            lit = 0.55 + 0.55 * np.abs(normal @ light)
            if t is None:
                rgb = np.tile(colour if colour is not None else np.array((20, 20, 22), np.float32), (len(px), 1))
            else:
                uv = w @ v[tri, 6:8]
                rgb = t[((uv[:, 1] % 1) * t.shape[0]).astype(int) % t.shape[0], ((uv[:, 0] % 1) * t.shape[1]).astype(int) % t.shape[1]]
            img[py, px] = img[py, px] * (1 - alpha) + np.clip(rgb * lit[:, None], 0, 255) * alpha
            if alpha >= 1.0: zb[py, px] = depth
    Image.fromarray(img.clip(0, 255).astype(np.uint8)).resize((W // 2, H // 2), Image.LANCZOS).save(out, quality=92)
