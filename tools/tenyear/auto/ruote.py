# Where a 10 Year car's wheel hubs are, read from its body: the arches are the holes in the flank.
# The .mdl has no positions (the wheels are models centred on the origin): the right flank's triangles are projected
# on (z, y) and the two gaps near the lower edge looked for; a gap's centre (at wheel radius height) is the hub.
import numpy as np
from PIL import Image, ImageDraw

def etichetta(m):
    # connected components (4 neighbours) of a boolean mask, without scipy
    H, W = m.shape; lab = np.zeros((H, W), int); n = 0
    for y in range(H):
        for x in range(W):
            if m[y, x] and not lab[y, x]:
                n += 1; pila = [(y, x)]; lab[y, x] = n
                while pila:
                    cy, cx = pila.pop()
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < H and 0 <= nx < W and m[ny, nx] and not lab[ny, nx]:
                            lab[ny, nx] = n; pila.append((ny, nx))
    return lab, n

def mozzi(v, t, raggio=0.31, res=0.02):
    """v: the body's vertices (n,8), t: triangles. Returns (z_front, z_rear, x_hub, wheel_height, debug)."""
    xmax = np.abs(v[:, 0]).max()
    pos = v[:, :3]
    z0, z1 = pos[:, 2].min() - 0.1, pos[:, 2].max() + 0.1
    y0, y1 = -0.1, 1.0
    W, H = int((z1 - z0) / res), int((y1 - y0) / res)
    img = Image.new('L', (W, H), 0); d = ImageDraw.Draw(img)
    for a, b, c in t:
        p = pos[[a, b, c]]
        if p[:, 0].min() < 0.55 * xmax: continue          # the right flank only (outer side)
        d.polygon([((q[2] - z0) / res, H - (q[1] - y0) / res) for q in p], fill=255)
    cov = np.array(img) > 0
    # profile of the flank's lower edge: per z column the lowest covered height; the arches are where the edge rises
    basso = np.full(W, np.nan)
    for x in range(W):
        r = np.nonzero(cov[:, x])[0]
        if len(r): basso[x] = y1 - r.max() * res
    ymin = np.nanmin(basso)
    alto = ~(basso < ymin + 0.14)           # columns where the edge rose (an arch) or is empty
    zz = z0 + (np.arange(W) + 0.5) * res
    dentro = (zz > pos[:, 2].min() + 0.35) & (zz < pos[:, 2].max() - 0.35)   # fuori dai paraurti
    alto &= dentro
    ints = []; k = 0
    while k < W:
        if alto[k]:
            j = k
            while j < W and alto[j]: j += 1
            ints.append((zz[k], zz[j - 1])); k = j
        else: k += 1
    ints = [(a, b) for a, b in ints if b - a > 0.45]
    return ints
