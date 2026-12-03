"""Type tester page for a finished font: every weight and style, text you can type over, a size slider.

  fontcloner specimen <fonts-folder> --name "<Font Name>" [--out <file.html>]

Uses the .woff2 files in the folder (falls back to .otf/.ttf). Writes <fonts-folder>/../specimen.html by default.
Opens in any browser, no internet needed."""
import argparse, glob, html, os, re
from fontTools.ttLib import TTFont

FORMATS = {'.woff2': 'woff2', '.otf': 'opentype', '.ttf': 'truetype'}


def faces(folder):
    by_stem = {}
    for p in sorted(glob.glob(os.path.join(folder, '*'))):
        stem, ext = os.path.splitext(p)
        if ext in FORMATS and (stem not in by_stem or list(FORMATS).index(ext) < list(FORMATS).index(os.path.splitext(by_stem[stem])[1])):
            by_stem[stem] = p
    out = []
    for p in by_stem.values():
        f = TTFont(p, lazy=True)
        w = f['OS/2'].usWeightClass
        italic = bool(f['OS/2'].fsSelection & 1) or bool(f['head'].macStyle & 2)
        label = f['name'].getDebugName(17) or f['name'].getDebugName(2) or ''
        out.append(dict(path=p, weight=w, italic=italic, label=label))
    return sorted(out, key=lambda x: (x['weight'], x['italic']))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('fonts'); ap.add_argument('--name', required=True)
    ap.add_argument('--out')
    a = ap.parse_args()
    fs = faces(a.fonts)
    if not fs:
        raise SystemExit('no .woff2/.otf/.ttf files in %s' % a.fonts)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.fonts.rstrip('/\\'))), 'specimen.html')
    fam = re.sub(r'[\'"\\]', '', a.name)
    css = '\n'.join("@font-face{font-family:'%s';src:url('%s') format('%s');font-weight:%d;font-style:%s}" % (
        fam, os.path.relpath(f['path'], os.path.dirname(out)).replace(os.sep, '/'),
        FORMATS[os.path.splitext(f['path'])[1]], f['weight'], 'italic' if f['italic'] else 'normal') for f in fs)
    rows = '\n'.join(
        '<section><div class="lab">%s</div><div class="t" contenteditable spellcheck="false" style="font-weight:%d;'
        'font-style:%s">The quick brown fox jumps over the lazy dog</div></section>' % (
            html.escape(f['label'] or str(f['weight'])), f['weight'], 'italic' if f['italic'] else 'normal') for f in fs)
    chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789 !?&@#%()[]{}.,:;"\'-–—…'
    page = '''<!doctype html><html><head><meta charset="utf-8"><title>%(n)s</title><style>
%(css)s
body{margin:0;background:#fff;color:#111;font-family:system-ui,sans-serif}
header{position:sticky;top:0;background:#fff;display:flex;gap:24px;align-items:center;padding:20px 40px;border-bottom:1px solid #eee}
h1{font:600 20px/1 '%(f)s',system-ui;margin:0;flex:1}
input[type=range]{width:220px}
section{padding:28px 40px;border-bottom:1px solid #f0f0f0}
.lab{font-size:12px;color:#888;letter-spacing:.06em;text-transform:uppercase;margin-bottom:10px}
.t{font-family:'%(f)s';font-size:var(--s,64px);line-height:1.15;outline:none;word-break:break-word}
.chars{font-family:'%(f)s';font-size:40px;line-height:1.5;padding:28px 40px;word-break:break-all}
</style></head><body>
<header><h1>%(n)s</h1><span id="v">64 px</span><input type="range" min="12" max="200" value="64"
oninput="document.body.style.setProperty('--s',this.value+'px');v.textContent=this.value+' px'"></header>
%(rows)s
<div class="chars">%(chars)s</div>
</body></html>''' % dict(n=html.escape(a.name), f=fam, css=css, rows=rows, chars=html.escape(chars))
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write(page)
    print('specimen: %s (%d styles)' % (out, len(fs)))


if __name__ == '__main__':
    main()
