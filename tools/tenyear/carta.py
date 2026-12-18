# The SELECT COURSE card of an imported track: a picture of the stage with the name's band.
#   python carta.py <PC stage folder> <output.png>
import sys, os, struct
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import stage

def views(folder):
    name, T, tid, tex = stage.load(folder)
    d = open(os.path.join(folder, name + '.lin'), 'rb').read()
    n = struct.unpack_from('<I', d, 4)[0]
    path = np.array([struct.unpack_from('<4f', d, 8 + 16 * i) for i in range(n)])[:, [0, 2]]
    G = T[:, :, :3].reshape(-1, 3)[T[:, :, 4].reshape(-1) > 0.9] if False else T[:, :, :3].reshape(-1, 3)
    def view(frac, W=1448, H=724):
        i = int(frac * n) % n
        a, b = path[i], path[(i + 8) % n]
        f = np.array([b[0] - a[0], 0, b[1] - a[1]]); f /= np.linalg.norm(f)
        q = (G[:, 0] - a[0]) ** 2 + (G[:, 2] - a[1]) ** 2
        ground = np.percentile(G[np.argsort(q)[:24], 1], 25)
        eye = np.array([a[0], ground + 2.4, a[1]])
        r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r); u = np.cross(r, f); r = -r
        C = (T[:, :, :3] - eye) @ np.stack([r, u, f], 1)
        see = np.where((C[:, :, 2] > 0.5).any(1) & (C[:, :, 2].min(1) < 500))[0]
        cam = lambda v: (np.stack([W / 2 + v[:, 0] / v[:, 2] * W / 2.2, H * 0.52 - v[:, 1] / v[:, 2] * W / 2.2], 1), 1 / v[:, 2], 1 / v[:, 2])
        return stage.render(T[see], tid[see], tex, C[see], cam, W, H, True)
    return view

def card(photo, out, name='TROPICAL', sub='10 YEARS  1-1'):
    W, H = 1448, 1086
    im = Image.new('RGB', (W, H))
    im.paste(photo.filter(ImageFilter.GaussianBlur(0.8)).resize((W, 724)), (0, 0))
    rng = np.random.default_rng(3)
    streak = np.repeat(rng.random((362, 24)) ** 2, 1, 0)
    band = np.array(Image.fromarray((streak * 255).astype(np.uint8)).resize((W, 362), Image.BICUBIC), np.float32)
    band = band * 0.55 * (0.4 + 0.6 * np.sin(np.linspace(0, np.pi, 362))[:, None])
    im.paste(Image.fromarray(np.stack([band] * 3, -1).astype(np.uint8)), (0, 724))
    font = lambda s: ImageFont.truetype('C:/Windows/Fonts/ariblk.ttf', s)
    size = 150
    while font(size).getlength(name) > W - 180: size -= 4
    texts = (((80, 780), name, size), ((85, 955), sub, 66))
    glow = Image.new('L', (W, H), 0); g = ImageDraw.Draw(glow)
    for xy, text, size in texts:
        g.text(xy, text, font=font(size), fill=255, stroke_width=6)
    halo = glow.filter(ImageFilter.GaussianBlur(16))
    im.paste(Image.new('RGB', (W, H), (255, 150, 20)), (0, 0), halo.point(lambda v: min(255, int(v * 1.8))))
    d = ImageDraw.Draw(im)
    for xy, text, size in texts:
        d.text(xy, text, font=font(size), fill=(255, 255, 255))
    im.save(out)

def scritta(name):
    """the name in the same squared lettering as the logo (letters, digits, space and hyphen)"""
    S, lw, lh, t, gap = 4, 72, 74, 19, 9
    word = Image.new('L', (S * len(name) * (lw + 16 + gap), S * lh), 0)
    d = ImageDraw.Draw(word)
    o = 0
    def rr(x0, y0, x1, y1, rad=0, fill=255):
        d.rounded_rectangle([(o + x0) * S, y0 * S, (o + x1) * S - 1, y1 * S - 1], rad * S, fill=fill)
    def box(x0, y0, x1, y1): rr(x0, y0, x1, y1)
    def cut(x0, y0, x1, y1, rad=0): rr(x0, y0, x1, y1, rad, 0)
    def poly(*pts): d.polygon([((o + x) * S, y * S) for x, y in pts], fill=255)
    def ring(): rr(0, 0, lw, lh, 16); cut(t, t - 3, lw - t, lh - t + 3, 5)
    def bowl(h): rr(0, 0, lw, h, 16); box(0, 0, 20, h); cut(t, t - 3, lw - t, h - t + 3, 5); box(0, 0, t, lh)
    mid = lh / 2
    for ch in name.upper():
        w = lw
        if ch == 'A': rr(0, 0, lw, lh, 16); box(0, 30, lw, lh); cut(t, t - 3, lw - t, 40, 5); cut(t, 56, lw - t, lh + 4)
        elif ch == 'B': rr(0, 0, lw, lh, 14); box(0, 0, 20, lh); cut(t, 16, lw - t, 30, 4); cut(t, 45, lw - t, 58, 4)
        elif ch == 'C': ring(); cut(lw - t - 6, t - 3, lw, lh - t + 3)
        elif ch == 'D': rr(0, 0, lw, lh, 22); box(0, 0, 24, lh); cut(t, t - 3, lw - t, lh - t + 3, 7)
        elif ch in 'EF':
            box(0, 0, t, lh); box(0, 0, lw, 16); box(0, mid - 8, lw - 8, mid + 8)
            if ch == 'E': box(0, lh - 16, lw, lh)
        elif ch == 'G': ring(); cut(lw - t - 6, t - 3, lw, mid - 3); box(lw / 2, mid - 5, lw, mid + 11)
        elif ch == 'H': box(0, 0, t, lh); box(lw - t, 0, lw, lh); box(0, mid - 9, lw, mid + 9)
        elif ch == 'I': w = t; box(0, 0, t, lh)
        elif ch == 'J': rr(0, 0, lw, lh, 16); cut(0, 0, lw - t, lh - t - 14); cut(t, 0, lw - t, lh - t + 3, 5); box(lw - t, 0, lw, mid)
        elif ch == 'K': box(0, 0, t, lh); poly((t, 30), (lw - 24, 0), (lw, 0), (t, 48)); poly((22, 36), (44, 26), (lw, lh), (lw - 26, lh))
        elif ch == 'L': box(0, 0, t, lh); box(0, lh - t + 2, lw, lh)
        elif ch in 'MW':
            w = lw + 16
            box(0, 0, t, lh); box(w - t, 0, w, lh); box(w / 2 - 8, 0, w / 2 + 8, lh)
            box(0, 0, w, t - 2) if ch == 'M' else box(0, lh - t + 2, w, lh)
        elif ch == 'N': box(0, 0, t, lh); box(lw - t, 0, lw, lh); poly((0, 0), (24, 0), (lw, lh), (lw - 24, lh))
        elif ch in 'O0': ring()
        elif ch == 'P': bowl(52)
        elif ch == 'Q': ring(); poly((34, 44), (54, 44), (lw, lh), (lw - 20, lh))
        elif ch == 'R': bowl(50); poly((30, 46), (52, 46), (lw, lh), (lw - 24, lh))
        elif ch == '2':
            rr(0, 0, lw, mid + 8, 12); rr(0, mid - 8, lw, lh, 12)
            cut(-1, 16, lw - t, mid - 8, 3); cut(t, mid + 8, lw + 1, lh - 16, 3)
        elif ch in 'S5':
            rr(0, 0, lw, mid + 8, 12); rr(0, mid - 8, lw, lh, 12)
            cut(t, 16, lw + 1, mid - 8, 3); cut(-1, mid + 8, lw - t, lh - 16, 3)
        elif ch == 'T': box(0, 0, lw, t - 2); box((lw - t) / 2, 0, (lw + t) / 2, lh)
        elif ch == 'U': rr(0, 0, lw, lh, 16); box(0, 0, lw, 20); cut(t, 0, lw - t, lh - t + 3, 5)
        elif ch == 'V': poly((0, 0), (22, 0), (lw / 2, lh - 22), (lw - 22, 0), (lw, 0), (lw / 2 + 13, lh), (lw / 2 - 13, lh))
        elif ch == 'X': poly((0, 0), (23, 0), (lw, lh), (lw - 23, lh)); poly((lw - 23, 0), (lw, 0), (23, lh), (0, lh))
        elif ch == 'Y':
            poly((0, 0), (22, 0), (lw / 2 + 4, 34), (lw / 2 - 10, 46)); poly((lw - 22, 0), (lw, 0), (lw / 2 + 10, 46), (lw / 2 - 4, 34))
            box((lw - t) / 2, 36, (lw + t) / 2, lh)
        elif ch == 'Z': box(0, 0, lw, 16); box(0, lh - 16, lw, lh); poly((lw - 25, 14), (lw, 14), (25, lh - 14), (0, lh - 14))
        elif ch == '1': w = 40; box(w - t, 0, w, lh); box(0, 0, w, 16)
        elif ch == '3': rr(0, 0, lw, lh, 14); cut(-1, 16, lw - t, mid - 8, 3); cut(-1, mid + 8, lw - t, lh - 16, 3)
        elif ch == '4': box(lw - t - 8, 0, lw - 8, lh); box(0, 44, lw, 60); poly((0, 44), (lw - 34, 0), (lw - 12, 0), (22, 46))
        elif ch == '6': rr(0, 0, lw, lh, 14); cut(t, 16, lw + 1, mid - 8, 3); cut(t, mid + 8, lw - t, lh - 16, 3)
        elif ch == '7': box(0, 0, lw, 16); poly((lw - 25, 14), (lw, 14), (42, lh), (17, lh))
        elif ch == '8': rr(0, 0, lw, lh, 14); cut(t, 16, lw - t, mid - 8, 4); cut(t, mid + 8, lw - t, lh - 16, 4)
        elif ch == '9': rr(0, 0, lw, lh, 14); cut(t, 16, lw - t, mid - 8, 3); cut(-1, mid + 8, lw - t, lh - 16, 3)
        elif ch == '-': w = 40; box(0, mid - 9, w, mid + 9)
        elif ch == ' ': w = 36
        elif ch == '!': w = t; box(0, 0, w, lh - 27); box(0, lh - 19, w, lh)
        else: raise ValueError('letter not drawn: ' + ch)
        o += w + gap
    return word.crop((0, 0, S * (o - gap), S * lh)).resize((int(o - gap), lh), Image.LANCZOS)

def start(folder, forest, out, name='TROPICAL'):
    """the track's START!! screen (textures/2d/pc_<track>_start.png), with the lettering of FOREST's
    when an HD texture pack provides it, else with its own in the same places"""
    W, H = 1256, 942
    ph = views(folder)(0.02, 2 * W, 2 * H).resize((W, H), Image.LANCZOS)
    a = np.array(ph, np.float32)
    sky = np.abs(a - (151, 185, 221)).sum(-1) < 14          # the software drawing's flat sky
    rng = np.random.default_rng(11)
    cl = np.array(Image.fromarray((rng.random((12, 20)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC), np.float32) / 255
    cl = np.clip((cl - 0.45) * 2.4, 0, 1)[..., None]
    a = np.where(sky[..., None], a * (1 - cl) + 252 * cl, a)
    a = np.clip((a - 100) * 1.08 + 122, 0, 255)
    ph = Image.fromarray(a.astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.4))
    zoom = sum(np.array(ph.resize((int(W * k), int(H * k)), Image.BILINEAR).crop(
        (int(W * (k - 1) / 2), int(H * (k - 1) / 2), int(W * (k - 1) / 2) + W, int(H * (k - 1) / 2) + H)), np.float32)
        for k in np.linspace(1, 1.09, 8)) / 8
    y, x = np.mgrid[0:H, 0:W]
    r = np.hypot((x - W / 2) / (W / 2), (y - H / 2) / (H / 2))
    edge = np.clip((r - 0.45) / 0.45, 0, 1)[..., None]
    a = np.array(ph, np.float32) * (1 - edge) + zoom * edge          # mosso verso i bordi
    white = np.clip((r - 0.72) / 0.36, 0, 1)[..., None]
    a = a * (1 - white) + 255 * white
    im = Image.fromarray(a.astype(np.uint8))

    if os.path.exists(forest):
        f = np.array(Image.open(forest).convert('RGB').resize((W, H)), np.float32)
        red = np.clip((f[..., 0] - f[..., 1:].max(-1) - 90) / 90, 0, 1)
        grey = np.clip((150 - f[..., 0]) / 60, 0, 1) * (np.ptp(f, axis=-1) < 30)
    else:
        def text(s, x, y, w, h):
            m = np.zeros((H, W), np.float32)
            m[y:y + h, x:x + w] = np.array(scritta(s).resize((w, h), Image.LANCZOS), np.float32) / 255
            return m
        red = text('START!!', 148, 660, 962, 126)
        red[281:289, 150:] = 1
        grey = text('SEGA RALLY 2', 150, 153, 600, 26)
    def paste(mask, colour, box, shadow=12):
        m = np.zeros((H, W), np.float32); x0, y0, x1, y1 = box; m[y0:y1, x0:x1] = mask[y0:y1, x0:x1]
        m = Image.fromarray((m * 255).astype(np.uint8))
        if shadow:
            s = Image.new('L', (W, H), 0); s.paste(m, (shadow, shadow))
            im.paste((20, 10, 8), (0, 0), s.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.85)))
        im.paste(colour, (0, 0), m)
    paste(red, (250, 2, 4), (0, 640, W, 800))                       # START!!
    paste(grey, (84, 84, 86), (130, 145, 770, 184), 0)              # SEGA RALLY 2
    paste(red, (250, 2, 4), (130, 278, W, 296))                     # la riga

    word = scritta(name)
    if word.width > W - 200: word = word.resize((W - 200, word.height), Image.LANCZOS)
    m = np.zeros((H, W), np.float32)
    m[195:195 + word.height, 150:150 + word.width] = np.array(word, np.float32) / 255
    paste(m, (250, 2, 4), (0, 0, W, H))
    im.save(out)

if __name__ == '__main__':
    view = views(sys.argv[1])
    card(view(float(sys.argv[3]) if len(sys.argv) > 3 else 0.2), sys.argv[2])
