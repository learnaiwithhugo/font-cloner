"""Build the font files from a capture (meta.json + outlines.json).

  fontcloner build <capture-dir> --name "My Font" --out <fonts-dir>

Writes <Name>-<Style>.otf (master, for Mac apps), .ttf (Windows and other apps) and .woff2 (websites).
Spacing, kerning, ascent/descent/line gap, x-height and cap height all come from the capture."""
import argparse, math, os, re, sys
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from common import read_json, write_json, glyph_name, style_name, safe_name, UPM
from raster import flatten

def signed_area(poly):
    p = np.array(poly); x, y = p[:, 0], p[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)

def ccw_outer(ops):
    """CFF wants outer contours counter-clockwise (y up)"""
    polys = flatten(ops)
    if not polys: return ops
    if signed_area(max(polys, key=lambda p: abs(signed_area(p)))) < 0:
        rp = RecordingPen(); r = ReverseContourPen(rp)
        for op, a in ops: getattr(r, op)(*a)
        return rp.value
    return ops

def bounds(ops):
    bp = BoundsPen(None)
    for op, a in ops: getattr(bp, op)(*a)
    return bp.bounds

def italic_angle(outl):
    """slant of the l / I stem from the outline, in degrees (negative = leaning right)"""
    for ch in ('l', 'I', '|'):
        if ch not in outl or not outl[ch]: continue
        pts = np.array([p for poly in flatten(outl[ch]) for p in poly])
        lo, hi = np.percentile(pts[:, 1], [20, 80])
        a = pts[np.abs(pts[:, 1] - lo) < 15]; b = pts[np.abs(pts[:, 1] - hi) < 15]
        if len(a) and len(b):
            dx = b[:, 0].min() - a[:, 0].min(); dy = hi - lo
            return -math.degrees(math.atan2(dx, dy))
    return 0.0

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('capture'); ap.add_argument('--name', required=True)
    ap.add_argument('--out', required=True); ap.add_argument('--formats', default='otf,ttf,woff2')
    a = ap.parse_args()
    meta = read_json(os.path.join(a.capture, 'meta.json')); outl = read_json(os.path.join(a.capture, 'outlines.json'))
    squash = lambda t: re.sub(r'[^a-z0-9]', '', t.lower())
    if meta.get('family') and squash(a.name) == squash(meta['family']):
        sys.exit('STOP: the clone needs its own name, not the original family name "%s".' % meta['family'])
    if not outl:
        sys.exit('STOP: no glyphs were captured, nothing to build.')
    weight, italic = int(meta.get('weight', 400)), meta.get('style', 'normal') != 'normal'
    style = style_name(weight, italic)
    glyphs, metrics, cmap = {}, {}, {}
    for ch, ops in outl.items():
        g = meta['glyphs'][ch]
        ops = [(op, [(round(x), round(y)) for x, y in args]) for op, args in ccw_outer(ops)]
        name = glyph_name(ch)
        b = bounds(ops)
        glyphs[name] = ops; metrics[name] = (int(round(g['adv_units'])), int(b[0]) if b else 0); cmap[ord(ch)] = name
    glyphs['space'] = []; metrics['space'] = (int(round(meta['space'])), 0); cmap[0x20] = 'space'
    if meta.get('nbsp'):
        glyphs['uni00A0'] = []; metrics['uni00A0'] = (int(round(meta['nbsp'])), 0); cmap[0xA0] = 'uni00A0'
    cap = meta.get('capHeight') or 0.7 * UPM
    nd = [('moveTo', [(100, 0)]), ('lineTo', [(100, int(cap))]), ('lineTo', [(600, int(cap))]), ('lineTo', [(600, 0)]), ('closePath', []),
          ('moveTo', [(180, 80)]), ('lineTo', [(520, 80)]), ('lineTo', [(520, int(cap) - 80)]), ('lineTo', [(180, int(cap) - 80)]), ('closePath', [])]
    glyphs['.notdef'] = nd; metrics['.notdef'] = (700, 100)
    order = ['.notdef', 'space'] + sorted(n for n in glyphs if n not in ('.notdef', 'space'))
    allb = [bounds(o) for o in glyphs.values() if o]
    ymax = max(b[3] for b in allb); ymin = min(b[1] for b in allb)
    asc, desc, gap = int(round(meta['ascent'])), int(round(meta['descent'])), int(round(meta.get('lineGap', 0)))
    fam_slug = safe_name(a.name)
    ribbi = weight in (400, 700)
    names = {'familyName': a.name if ribbi else '%s %s' % (a.name, style.replace(' Italic', '')),
             'styleName': style if ribbi else ('Italic' if italic else 'Regular'),
             'fullName': '%s %s' % (a.name, style), 'psName': '%s-%s' % (fam_slug, safe_name(style)),
             'uniqueFontIdentifier': '%s-%s;1.000' % (fam_slug, safe_name(style)), 'version': 'Version 1.000'}
    if not ribbi:
        names.update(typographicFamily=a.name, typographicSubfamily=style)
    angle = italic_angle(outl) if italic else 0.0
    os.makedirs(a.out, exist_ok=True)
    written = []
    for flavor in [f for f in ('otf', 'ttf') if f in a.formats or (f == 'ttf' and 'woff2' in a.formats)]:
        fb = FontBuilder(UPM, isTTF=(flavor == 'ttf'))
        fb.setupGlyphOrder(order); fb.setupCharacterMap(cmap)
        if flavor == 'otf':
            cs = {}
            for n in order:
                pen = T2CharStringPen(metrics[n][0], None)
                for op, args in glyphs[n]: getattr(pen, op)(*args)
                cs[n] = pen.getCharString()
            fb.setupCFF(names['psName'], {'FullName': names['fullName'], 'FamilyName': a.name, 'Weight': style}, cs, {})
        else:
            gl = {}
            for n in order:
                pen = TTGlyphPen(None); qp = Cu2QuPen(ReverseContourPen(pen), max_err=1.0, reverse_direction=False)
                for op, args in glyphs[n]: getattr(qp, op)(*args)
                gl[n] = pen.glyph()
            fb.setupGlyf(gl)
        mets = dict(metrics)
        if flavor == 'ttf':
            for n, g in gl.items():
                if getattr(g, 'numberOfContours', 0):
                    g.recalcBounds(fb.font['glyf']); mets[n] = (metrics[n][0], g.xMin)
        fb.setupHorizontalMetrics(mets)
        fb.setupHorizontalHeader(ascent=asc, descent=-desc, lineGap=gap)
        fb.setupNameTable(names)
        bold = weight >= 700 and ribbi
        fs = (0x01 if italic else 0) | (0x20 if bold else 0) | (0x40 if not (bold or italic) else 0) | 0x80
        fb.setupOS2(version=4, usWeightClass=weight, fsSelection=fs, sTypoAscender=asc, sTypoDescender=-desc,
                    sTypoLineGap=gap, usWinAscent=max(asc, int(ymax)), usWinDescent=max(desc, int(-ymin)),
                    sxHeight=int(round(meta.get('xHeight') or 0)), sCapHeight=int(round(cap)), achVendID='NONE')
        fb.setupPost(italicAngle=angle)
        fb.font['head'].macStyle = (1 if bold else 0) | (2 if italic else 0)
        kern = [(glyph_name(x), glyph_name(y), int(round(v))) for x, y, v in meta.get('kerning', [])
                if abs(v) >= 1 and glyph_name(x) in glyphs and glyph_name(y) in glyphs]
        if kern:
            fea = 'languagesystem DFLT dflt;\nlanguagesystem latn dflt;\nfeature kern {\n' + \
                  ''.join('    pos %s %s %d;\n' % k for k in kern) + '} kern;\n'
            addOpenTypeFeaturesFromString(fb.font, fea)
        path = os.path.join(a.out, '%s-%s.%s' % (fam_slug, safe_name(style), flavor))
        if flavor in a.formats:
            fb.save(path); written.append(path)
        if flavor == 'ttf' and 'woff2' in a.formats:
            fb.font.flavor = 'woff2'; w2 = path[:-4] + '.woff2'; fb.font.save(w2); written.append(w2)
    write_json(os.path.join(a.capture, 'built.json'), dict(name=a.name, style=style, files=[os.path.abspath(p) for p in written]))
    print('built %s %s: %d glyphs, %d kerning pairs, ascent %d descent %d line gap %d%s' % (
        a.name, style, len(order), len(kern), asc, desc, gap, ', italic angle %.1f' % angle if italic else ''))
    for p in written: print('  ' + p)

if __name__ == '__main__':
    main()
