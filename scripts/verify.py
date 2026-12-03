"""Prove the clone matches.

  fontcloner verify <capture-dir> <fonts-dir> --out <proof-dir> [--url <page>] [--text "sample text"] [--label "Clone"]

1. Every glyph: the clone drawn at the capture's exact size and position against the captured image.
2. Real browser: on the original page, the same text set in the original font and in the clone
   (same size, same CSS), screenshotted, overlaid and diffed. Skipped for clones made from images.
3. The OTS font sanitizer (what Chrome and Firefox run) on every font file.
Writes <proof-dir>/verify.md plus the images it mentions."""
import argparse, base64, glob, io, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from common import read_json, write_json, glyph_name, style_name
from raster import rasterize, record_glyph

def label_font(size):
    for p in ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/System/Library/Fonts/Helvetica.ttc',
              '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
        if os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def glyph_check(cap, font_path, out):
    meta = read_json(os.path.join(cap, 'meta.json'))
    f = TTFont(font_path); gs = f.getGlyphSet(); cmap = f.getBestCmap()
    rows, tiles = [], []
    for ch, g in meta['glyphs'].items():
        if ord(ch) not in cmap: continue
        src = np.asarray(Image.open(os.path.join(cap, 'glyphs', g['file'])).convert('L')).astype(float) / 255
        upp = g.get('units_per_px', meta['units_per_px'])
        ops = record_glyph(gs, cmap[ord(ch)])
        if not ops: continue
        H, W = src.shape
        r = rasterize([(op, [(g['ox'] + x / upp, g['by'] - y / upp) for x, y in a]) for op, a in ops], H, W)
        ink = max(src.sum(), 1e-9)
        err = np.abs(r - src).sum() / ink * 100
        rows.append((ch, err)); tiles.append((err, ch, src, r))
    if not rows: return dict(count=0, median=float('nan'), p90=float('nan'), worst=float('nan'), worst_chars=[])
    e = np.array([x[1] for x in rows])
    # contact sheet of the 12 weakest: captured | clone | difference x4 (red = only in capture, cyan = only in clone)
    tiles.sort(key=lambda t: -t[0])
    cells = []
    for err, ch, src, r in tiles[:12]:
        d = np.stack([np.clip(src - r, 0, 1), np.clip(r - src, 0, 1), np.clip(r - src, 0, 1)], -1) * 4
        row = np.concatenate([np.stack([src] * 3, -1), np.stack([r] * 3, -1), np.clip(d, 0, 1)], 1)
        im = Image.fromarray((row * 255).astype(np.uint8)); im.thumbnail((900, 260))
        c = Image.new('RGB', (900, 300), (20, 20, 20)); c.paste(im, (0, 40))
        ImageDraw.Draw(c).text((8, 8), '%s   %.2f%% of ink differs   (capture | clone | difference)' % (ch, err), fill=(230, 230, 230), font=label_font(20))
        cells.append(c)
    if cells:
        sheet = Image.new('RGB', (1800, 300 * ((len(cells) + 1) // 2)), (20, 20, 20))
        for i, c in enumerate(cells): sheet.paste(c, ((i % 2) * 900, (i // 2) * 300))
        sheet.save(os.path.join(out, 'glyphs-weakest.png'))
    return dict(count=len(rows), median=float(np.median(e)), p90=float(np.percentile(e, 90)), worst=float(e.max()),
                worst_chars=[(c, round(v, 2)) for c, v in sorted(rows, key=lambda x: -x[1])[:8]])

BROWSER_JS = r"""async ({family, weight, style, b64, text, size, vs}) => {
  const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const ff = new FontFace('__fc_clone', bin.buffer); await ff.load(); document.fonts.add(ff);
  await document.fonts.load(`${style} ${weight} ${size}px "${family}"`, text);
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:0;top:0;z-index:2147483647;background:#fff;padding:0;margin:0;width:max-content';
  const mk = (id, fam) => { const d = document.createElement('div'); d.id = id;
    d.style.cssText = `font-family:${fam};font-weight:${fam.includes('__fc_clone') ? 'normal' : weight};font-style:${fam.includes('__fc_clone') ? 'normal' : style};` +
      `font-size:${size}px;line-height:1.25;color:#000;background:#fff;padding:${size * 0.3}px ${size * 0.4}px;white-space:pre;` +
      `font-variant-ligatures:none;font-kerning:normal;letter-spacing:0;word-spacing:0;text-transform:none;-webkit-font-smoothing:antialiased;font-synthesis:none;` +
      (fam.includes('__fc_clone') ? '' : vs);
    d.textContent = text; host.appendChild(d); return d; };
  mk('__fc_orig', `"${family}"`); mk('__fc_copy', '"__fc_clone"');
  document.body.appendChild(host); window.scrollTo(0, 0);
  await new Promise(r => setTimeout(r, 300));
  const a = document.getElementById('__fc_orig').getBoundingClientRect(), b = document.getElementById('__fc_copy').getBoundingClientRect();
  return {a: [a.left, a.top, a.width, a.height], b: [b.left, b.top, b.width, b.height]};
}"""

def browser_check(meta, woff2, out, url, text, label):
    from browser import open_page
    style_tag = meta['style']; weight = meta['weight']
    pick = [woff2]
    b64 = base64.b64encode(open(pick[0], 'rb').read()).decode()
    with open_page(url, width=2400, height=1600, scale=2) as page:
        size = meta.get('size') or 72
        vs = ('font-optical-sizing:none;font-variation-settings:"opsz" %g;' % meta['size']) if meta.get('size') else ''
        r = page.evaluate(BROWSER_JS, dict(family=meta['family'], weight=weight, style=style_tag, b64=b64, text=text, size=size, vs=vs))
        W, H = max(r['a'][2], r['b'][2]), max(r['a'][3], r['b'][3])
        shots = []
        for k in ('a', 'b'):
            x, y = r[k][0], r[k][1]
            png = page.screenshot(clip={'x': x, 'y': y, 'width': W, 'height': H}, full_page=True)
            shots.append(1 - np.asarray(Image.open(io.BytesIO(png)).convert('L')).astype(float) / 255)
    A, B = shots
    h, w = min(A.shape[0], B.shape[0]), min(A.shape[1], B.shape[1]); A, B = A[:h, :w], B[:h, :w]
    ink = (A > 0.5) | (B > 0.5)
    iou = ((A > 0.5) & (B > 0.5)).sum() / max(ink.sum(), 1) * 100
    err = np.abs(A - B).sum() / max(A.sum(), 1e-9) * 100
    lf = label_font(36)
    def panel(arr, title):
        im = Image.fromarray(((1 - arr) * 255).astype(np.uint8)).convert('RGB')
        c = Image.new('RGB', (im.width, im.height + 70), (255, 255, 255)); c.paste(im, (0, 70))
        ImageDraw.Draw(c).text((24, 16), title, fill=(20, 20, 20), font=lf); return c
    pa, pb = panel(A, 'Original (%s)' % meta['family']), panel(B, 'Clone (%s)' % label)
    side = Image.new('RGB', (pa.width, pa.height + pb.height + 20), (230, 230, 230)); side.paste(pa, (0, 0)); side.paste(pb, (0, pa.height + 20))
    side.save(os.path.join(out, 'browser-side-by-side.png'))
    ov = np.stack([1 - A, 1 - B, 1 - B], -1)                 # black where both, red/cyan where only one
    Image.fromarray((np.clip(ov, 0, 1) * 255).astype(np.uint8)).save(os.path.join(out, 'browser-overlay.png'))
    return dict(ink_match=float(iou), error_pct_of_ink=float(err), font=os.path.basename(pick[0]))

def ots_check(files):
    res = {}
    for p in files:
        if not p.endswith(('.otf', '.ttf', '.woff2')): continue
        r = subprocess.run([sys.executable, '-m', 'ots', p], capture_output=True, text=True)
        res[os.path.basename(p)] = 'pass' if r.returncode == 0 else 'FAIL: ' + (r.stderr or r.stdout)[-300:]
    return res

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('capture'); ap.add_argument('fonts')
    ap.add_argument('--out', required=True); ap.add_argument('--url'); ap.add_argument('--label', default='Clone')
    ap.add_argument('--text', default='Hamburgefonstiv 0123456789\nThe quick brown fox jumps over\nthe lazy dog. AVATAR, Wave & “Yes?”')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    meta = read_json(os.path.join(a.capture, 'meta.json'))
    if not meta.get('glyphs'):
        sys.exit('STOP: the capture has no glyphs; re-run capture (wrong family name, or the font never loaded).')
    built = os.path.join(a.capture, 'built.json')
    if os.path.exists(built):
        files = read_json(built)['files']
    else:
        want = '-%s' % style_name(meta['weight'], meta.get('style', 'normal') != 'normal').replace(' ', '')
        files = sorted(glob.glob(os.path.join(a.fonts, '*%s.*' % want)))
    otf = next((p for p in files if p.endswith('.otf')), None) or next((p for p in files if p.endswith('.ttf')), None)
    woff2 = next((p for p in files if p.endswith('.woff2')), None)
    if not otf: sys.exit('no built font for this capture in %s (run build first)' % a.fonts)
    g = glyph_check(a.capture, otf, a.out)
    b = None
    url = a.url or (meta.get('source') if meta.get('mode') in ('canvas', 'dom') else None)
    # only characters the clone has, so missing ones never fall back to another font and skew the score
    have = set(meta['glyphs']) | {' ', '\n'}
    text = ''.join(c for c in a.text.replace('\\n', '\n') if c in have)
    if url and woff2 and text.strip():
        try: b = browser_check(meta, woff2, a.out, url, text, a.label)
        except Exception as e: b = dict(error=str(e))
    o = ots_check(files)
    report = dict(glyphs=g, browser=b, ots=o, font=otf, text=text)
    write_json(os.path.join(a.out, 'verify.json'), report)
    lines = ['# Clone check', '',
             '- **Every glyph vs the capture** (%d glyphs): median %.2f%% of the ink differs, 90%% of glyphs under %.2f%%, worst %.2f%% (%s). Weakest shown in glyphs-weakest.png.' % (
                 g['count'], g['median'], g['p90'], g['worst'], ' '.join('%s %.1f' % w for w in g['worst_chars'][:5]))]
    if b and 'error' not in b:
        lines.append('- **Same text in a real browser** (original vs clone, same CSS%s): %.2f%% of the ink matches, difference %.2f%% of the ink. browser-side-by-side.png, browser-overlay.png.' % (
            ', %g px with its optical size pinned' % meta['size'] if meta.get('size') else '', b['ink_match'], b['error_pct_of_ink']))
    elif b:
        lines.append('- Browser check could not run: %s' % b['error'])
    if g['median'] > 1.0 or (b and 'ink_match' in b and b['ink_match'] < 95):
        lines.append('- **LOW MATCH:** this clone is not close enough to deliver as a match. Say so plainly and '
                     'find the cause (references/lessons.md) before calling it done.')
    lines.append('- **Font sanitizer (OTS)**: ' + ', '.join('%s %s' % kv for kv in o.items()))
    open(os.path.join(a.out, 'verify.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))

if __name__ == '__main__':
    main()
