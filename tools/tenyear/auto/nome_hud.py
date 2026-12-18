"""The imported car's name as the race HUD shows it, bottom right, in place of SUBARU IMPREZA (the car the game thinks
it has): cars/<NAME>/hudname.png, in the text atlas' own format and look (tools/make_text_atlas.py, set "carname": R the
letters, G their shadow, B the position in the top-to-bottom gradient). The port adds it to the atlas at startup."""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCALE, CELLS = 8, 20            # atlas pixels per screen pixel; the picture's width in the game's 8x8 cells
W, H = (CELLS * 8 + 2) * SCALE, (8 + 2) * SCALE     # (a pixel of margin all round, as each slot of the atlas)
RIGHT, TOP, BOTTOM = W - 4 * SCALE, 2 * SCALE, 8 * SCALE     # where the game's own names end and their capitals stand


def ink(text, font):
    """the coverage of `text`, its letters spread apart as the game's spaced capitals, cut to its ink"""
    boxes = [font.getbbox(c, anchor='ls') if c != ' ' else (0, 0, int(font.getlength(' ')), 0) for c in text]
    gap = 0.12 * font.size
    layer = Image.new('L', (int(sum(b[2] - b[0] + gap for b in boxes) + font.size), 2 * font.size), 0)
    d, x = ImageDraw.Draw(layer), font.size * 0.5
    for c, b in zip(text, boxes):
        if c != ' ': d.text((x - b[0], 1.5 * font.size), c, font=font, fill=255, anchor='ls')
        x += b[2] - b[0] + gap
    return layer.crop(layer.getbbox())


def hud_name(car, fonts):
    """cars/<NAME>/hudname.png from its name.txt"""
    path = os.path.join(car, 'name.txt')
    name = open(path).read().strip() if os.path.exists(path) else os.path.basename(car).upper()
    font = ImageFont.truetype(os.path.join(fonts, 'Exo2[wght].ttf'), 400)
    font.set_variation_by_axes([800])
    usual = ink('SUBARU IMPREZA', font)     # 89 screen pixels wide in the game: the other names to the same proportion
    k = (BOTTOM - TOP) / usual.height
    stretch = 89 * SCALE / (usual.width * k)
    a = ink(name, font)
    width = min(int(round(a.width * k * stretch)), RIGHT - 2 * SCALE)
    letter = np.zeros((H, W), np.float32)
    letter[TOP:BOTTOM, RIGHT - width:RIGHT] = np.asarray(a.resize((width, BOTTOM - TOP), Image.LANCZOS), np.float32) / 255.0
    # the shadow: the letters a little thicker, moved down and to the right
    r = int(round(0.3 * SCALE))
    edge = letter.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r: edge = np.maximum(edge, np.roll(letter, (dy, dx), (0, 1)))
    edge = np.roll(edge, (int(0.9 * SCALE), int(0.7 * SCALE)), (0, 1))
    grad = np.repeat(np.clip((np.arange(H) + 0.5 - TOP) / (BOTTOM - TOP), 0, 1)[:, None], W, 1)
    Image.fromarray((np.dstack([letter, edge, grad]) * 255 + 0.5).astype(np.uint8)).save(os.path.join(car, 'hudname.png'))
