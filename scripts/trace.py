"""Trace every captured glyph into outlines in font units.

  fontcloner trace <capture-dir>          -> <capture-dir>/outlines.json

Each glyph image is enlarged (cubic), cut at half coverage (the true edge of anti-aliased text) and
traced with potrace. Uses the native potrace binary when installed, else the pure-Python port."""
import argparse, os, re, shutil, subprocess, tempfile
from concurrent.futures import ProcessPoolExecutor
import numpy as np, cv2
from PIL import Image
from common import read_json, write_json

def upsample_for(em_px):
    return max(2, int(round(3000.0 / em_px)))          # ~3000 px per em after enlarging

def bitmap(cov, up):
    big = cv2.resize(cov.astype(np.float32), (cov.shape[1] * up, cov.shape[0] * up), interpolation=cv2.INTER_CUBIC)
    return big >= 0.5

def potrace_bin():
    """potrace on PATH, or the copy install.py downloaded into ~/.font-cloner/potrace (Windows)"""
    home = os.environ.get('FONT_CLONER_HOME') or os.path.join(os.path.expanduser('~'), '.font-cloner')
    local = os.path.join(home, 'potrace', 'potrace.exe' if os.name == 'nt' else 'potrace')
    return shutil.which('potrace') or (local if os.path.exists(local) else None)

def trace_native(bit, alphamax, opttol, turd):
    h, w = bit.shape
    with tempfile.TemporaryDirectory() as d:
        pbm, svg = os.path.join(d, 'g.pbm'), os.path.join(d, 'g.svg')
        with open(pbm, 'wb') as fh:
            fh.write(b'P4\n%d %d\n' % (w, h)); fh.write(np.packbits(bit, axis=1).tobytes())
        subprocess.run([potrace_bin(), '-b', 'svg', '-u', '100', '-t', str(turd), '-a', str(alphamax), '-O', str(opttol),
                        '-o', svg, pbm], check=True)
        txt = open(svg, encoding='utf-8').read()
    from fontTools.svgLib.path import parse_path
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.pens.transformPen import TransformPen
    tx, ty, sx, sy = map(float, re.search(r'translate\(([-\d.]+),([-\d.]+)\) scale\(([-\d.]+),([-\d.]+)\)', txt).groups())
    rec = RecordingPen(); pen = TransformPen(rec, (sx, 0, 0, sy, tx, ty))      # -> bitmap px, y down
    for dd in re.findall(r'<path d="([^"]+)"', txt, re.S): parse_path(dd, pen)
    return rec.value

def trace_python(bit, alphamax, opttol, turd):
    import potrace
    bit = ~bit                                          # potracer inverts its input (it expects dark ink on white)
    try:
        path = potrace.Bitmap(bit).trace(turdsize=turd, alphamax=alphamax, opticurve=True, opttolerance=opttol)
    except (ValueError, ZeroDivisionError):
        # the pure-Python potrace has a maths bug in its curve-joining step on some shapes (C potrace doesn't);
        # tracing without that step gives the same outline with a few more points
        path = potrace.Bitmap(bit).trace(turdsize=turd, alphamax=alphamax, opticurve=False, opttolerance=opttol)
    ops = []
    for curve in path:
        sp = curve.start_point; ops.append(('moveTo', [(sp.x, sp.y)]))
        for seg in curve.segments:
            if seg.is_corner:
                ops.append(('lineTo', [(seg.c.x, seg.c.y)])); ops.append(('lineTo', [(seg.end_point.x, seg.end_point.y)]))
            else:
                ops.append(('curveTo', [(seg.c1.x, seg.c1.y), (seg.c2.x, seg.c2.y), (seg.end_point.x, seg.end_point.y)]))
        ops.append(('closePath', []))
    return ops

def trace_one(job):
    path, ox, by, upp, up, alphamax, opttol = job
    cov = np.asarray(Image.open(path).convert('L')).astype(np.float64) / 255.0
    if cov.max() < 0.5:
        return []                                       # blank glyph (e.g. a space-like character)
    bit = bitmap(cov, up)
    turd = max(2, int((up * up) * 0.5))
    ops = (trace_native if potrace_bin() and not os.environ.get('FC_PY_POTRACE') else trace_python)(
        bit, alphamax, opttol, turd)
    # bitmap px (enlarged) -> source px -> font units (y up, origin on the baseline at the pen position)
    return [(op, [((x / up - ox) * upp, (by - y / up) * upp) for x, y in args]) for op, args in ops]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('capture')
    ap.add_argument('--alphamax', type=float, default=1.0); ap.add_argument('--opttolerance', type=float, default=0.2)
    a = ap.parse_args()
    meta = read_json(os.path.join(a.capture, 'meta.json'))
    jobs, chars = [], []
    for ch, g in meta['glyphs'].items():
        upp = g.get('units_per_px', meta.get('units_per_px'))
        em_px = meta['upm'] / upp
        jobs.append((os.path.join(a.capture, 'glyphs', g['file']), g['ox'], g['by'], upp, upsample_for(em_px),
                     a.alphamax, a.opttolerance))
        chars.append(ch)
    with ProcessPoolExecutor(max_workers=max(1, min(8, (os.cpu_count() or 2) - 1))) as ex:
        outs = list(ex.map(trace_one, jobs, chunksize=4))
    write_json(os.path.join(a.capture, 'outlines.json'), {ch: o for ch, o in zip(chars, outs)})
    print('traced %d glyphs -> %s' % (len(chars), os.path.join(a.capture, 'outlines.json')))

if __name__ == '__main__':
    main()
