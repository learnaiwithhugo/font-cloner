"""Blind A/B sheets for independent reviewers.

  fontcloner blind_sheets <capture-dir> <font.otf> --out <sheets-dir> --key <key.json> [--sheets 3]

Each numbered cell shows one character twice, A and B: the captured original and the clone (drawn by
FreeType from the real font file), in random order. One cell per sheet is a hidden control where the
clone was deliberately altered (stretched, thickened or narrowed), so you can tell whether a reviewer
actually looks. Keep --key OUTSIDE the sheets folder; reviewers must never see it."""
import argparse, json, os, random
import numpy as np, cv2, freetype
from PIL import Image, ImageDraw
from common import read_json, write_json
from verify import label_font

def crop(a):
    ys, xs = np.nonzero(a > 0.02)
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else a

def render(face, ch, em_px):
    face.set_char_size(int(round(em_px * 64)))
    face.load_char(ch, freetype.FT_LOAD_NO_HINTING | freetype.FT_LOAD_RENDER)
    bm = face.glyph.bitmap
    return crop(np.array(bm.buffer, dtype=float).reshape(bm.rows, bm.pitch)[:, :bm.width] / 255.0)

CONTROLS = {'stretched 5%': lambda a: cv2.resize(a, (int(a.shape[1] * 1.05), a.shape[0]), interpolation=cv2.INTER_CUBIC),
            'narrowed 5%': lambda a: cv2.resize(a, (int(a.shape[1] * 0.95), a.shape[0]), interpolation=cv2.INTER_CUBIC),
            'thickened': lambda a: np.clip(cv2.dilate(a, np.ones((max(3, a.shape[0] // 60),) * 2)), 0, 1)}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('capture'); ap.add_argument('font')
    ap.add_argument('--out', required=True); ap.add_argument('--key', required=True); ap.add_argument('--sheets', type=int, default=3,
                    help='split the pairs over this many sheets, one per reviewer (default 3)')
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args()
    if os.path.abspath(a.key).startswith(os.path.abspath(a.out) + os.sep):
        raise SystemExit('put --key outside the sheets folder')
    rnd = random.Random(a.seed)
    meta = read_json(os.path.join(a.capture, 'meta.json')); face = freetype.Face(a.font)
    cells = []
    for ch, g in meta['glyphs'].items():
        src = crop(np.asarray(Image.open(os.path.join(a.capture, 'glyphs', g['file'])).convert('L')).astype(float) / 255)
        if src.size < 4: continue
        try: fnt = render(face, ch, meta['upm'] / g.get('units_per_px', meta['units_per_px']))
        except Exception: continue
        if fnt.size < 4 or fnt.max() < 0.1: continue
        cells.append([ch, src, fnt, None])
    rnd.shuffle(cells)
    os.makedirs(a.out, exist_ok=True)
    key, CELL, W, H, lf = {}, 200, 480, 300, label_font(24)
    per = max(1, -(-len(cells) // max(1, a.sheets)))          # ceil: every pair lands on one of the N sheets
    sheets = [cells[i:i + per] for i in range(0, len(cells), per)]
    for si, sheet in enumerate(sheets, 1):
        k = rnd.randrange(len(sheet)); name = rnd.choice(list(CONTROLS)); sheet[k][2] = CONTROLS[name](sheet[k][2]); sheet[k][3] = name
        cols = 6; canvas = Image.new('L', (cols * W, ((len(sheet) + cols - 1) // cols) * H), 0); d = ImageDraw.Draw(canvas)
        for n, (ch, src, fnt, ctrl) in enumerate(sheet):
            scale = min(CELL / max(src.shape[0], fnt.shape[0]), 210 / max(src.shape[1], fnt.shape[1]))
            left_src = rnd.random() < 0.5
            A, B = (src, fnt) if left_src else (fnt, src)
            r, c = divmod(n, cols); x0, y0 = c * W, r * H; base = y0 + 50 + CELL
            for i, arr in enumerate((A, B)):
                im = Image.fromarray((arr * 255).astype(np.uint8)).resize((max(1, round(arr.shape[1] * scale)), max(1, round(arr.shape[0] * scale))), Image.LANCZOS)
                canvas.paste(im, (x0 + 15 + i * 230 + (220 - im.width) // 2, base - im.height))
            d.text((x0 + 10, y0 + 8), 'Pair %d' % (n + 1), fill=210, font=lf)
            d.text((x0 + 115, base + 14), 'A', fill=150, font=lf); d.text((x0 + 345, base + 14), 'B', fill=150, font=lf)
            d.rectangle([x0, y0, x0 + W - 1, y0 + H - 1], outline=60)
            key.setdefault('sheet-%d' % si, {})[n + 1] = dict(char=ch, original='A' if left_src else 'B', control=ctrl)
        canvas.save(os.path.join(a.out, 'sheet-%d.png' % si))
    write_json(a.key, key)
    print('%d sheets, %d pairs, one hidden control per sheet; key -> %s' % (len(sheets), len(cells), a.key))

if __name__ == '__main__':
    main()
