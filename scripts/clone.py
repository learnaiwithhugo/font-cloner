"""One command, whole clone: capture -> trace -> build -> verify, for every weight/style asked for.

  fontcloner clone <url> --family "<css family>" --name "<New Name>" --out <folder>
           [--weights 400,700] [--styles normal,italic] [--chars basic+typographic] [--mode auto] [--size 16]

Every weight x every style is attempted; a combination the page doesn't have is skipped (and listed), the rest
still build.

Folder layout written:
  <out>/fonts/        the font files (.otf .ttf .woff2) for every weight
  <out>/specimen.html a type tester page for the finished font
  <out>/proof/<style>/ verify.md, browser-side-by-side.png, browser-overlay.png, glyphs-weakest.png
  <out>/work/<style>/  the capture (glyph images, measurements, outlines) — safe to delete afterwards"""
import argparse, os, shlex, subprocess, sys
from common import style_name, read_json

SWITCH = 6

def switch_to_screenshots(reason):
    print('\nSWITCH TO SCREENSHOTS: %s' % reason, flush=True); sys.exit(SWITCH)

HERE = os.path.dirname(os.path.abspath(__file__))

def run(script, *args):
    print('\n$ fontcloner %s %s' % (script, shlex.join(args)), flush=True)
    return subprocess.run([sys.executable, os.path.join(HERE, script + '.py')] + list(args)).returncode

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('url'); ap.add_argument('--family', required=True)
    ap.add_argument('--name', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--weights', default='400'); ap.add_argument('--styles', default='normal')
    ap.add_argument('--chars', default='basic+typographic'); ap.add_argument('--mode', default='auto')
    ap.add_argument('--size', help='css px size whose design to capture (fonts with optical sizing)')
    a = ap.parse_args()
    fonts = os.path.join(a.out, 'fonts')
    combos = [(int(w), st.strip()) for w in a.weights.split(',') for st in a.styles.split(',')]
    tags = [style_name(w, st != 'normal').replace(' ', '') for w, st in combos]
    if len(set(tags)) != len(tags): sys.exit('two requested weights would get the same style name: %s' % tags)
    summary, skipped = [], []
    for (w, st), tag in zip(combos, tags):
        work, proof = os.path.join(a.out, 'work', tag), os.path.join(a.out, 'proof', tag)
        extra = ['--size', a.size] if a.size else []
        rc = run('capture', a.url, '--family', a.family, '--weight', str(w), '--style', st, '--chars', a.chars,
                 '--mode', a.mode, '--out', work, *extra)
        if rc == SWITCH:
            switch_to_screenshots('the website route failed for %s (see above). Nothing was built from it.' % tag)
        if rc:
            skipped.append('%s (capture refused or failed, see above)' % tag); continue
        if run('trace', work) or run('build', work, '--name', a.name, '--out', fonts):
            skipped.append('%s (trace/build failed)' % tag); continue
        run('verify', work, fonts, '--out', proof, '--label', '%s %s' % (a.name, style_name(w, st != 'normal')))
        if os.path.exists(os.path.join(proof, 'verify.json')):
            summary.append((tag, read_json(os.path.join(proof, 'verify.json'))))
    print('\n=== %s ===' % a.name)
    for tag, v in summary:
        g, b = v['glyphs'], v.get('browser') or {}
        print('%-12s glyphs: median %.2f%% / worst %.2f%%   browser ink match: %s   OTS: %s' % (
            tag, g['median'], g['worst'], ('%.2f%%' % b['ink_match']) if 'ink_match' in b else 'n/a',
            'pass' if all(x == 'pass' for x in v['ots'].values()) else 'FAIL'))
    for s_ in skipped: print('skipped: %s' % s_)
    if summary:
        run('specimen', fonts, '--name', a.name, '--out', os.path.join(a.out, 'specimen.html'))
    print('fonts: %s' % fonts)
    if not summary: sys.exit(1)

if __name__ == '__main__':
    main()
