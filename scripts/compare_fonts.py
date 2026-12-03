"""Ground-truth test: compare a clone against the real font file (for testing the skill on free fonts).

  fontcloner compare_fonts <clone.otf> <reference.ttf> [--wght 400] [--px 200]

Per glyph: shape error (% of the glyph's ink that differs when both are drawn at --px per em on the
same origin), advance width difference, kerning differences, vertical metrics."""
import argparse, numpy as np
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import RecordingPen
from raster import rasterize, record_glyph

def load(path, wght):
    f = TTFont(path)
    if 'fvar' in f:
        from fontTools.varLib.instancer import instantiateVariableFont
        f = instantiateVariableFont(f, {a.axisTag: (wght if a.axisTag == 'wght' else a.defaultValue) for a in f['fvar'].axes})
    return f

def draw(font, gname, px, H, W, base, x0):
    gs = font.getGlyphSet(); s = px / font['head'].unitsPerEm
    return rasterize([(op, [(x0 + x * s, base - y * s) for x, y in a]) for op, a in record_glyph(gs, gname)], H, W)

def kern_pairs(font):
    """pair adjustments from a GPOS kern feature (format 1 pairs and format 2 classes)"""
    out = {}
    if 'GPOS' not in font: return out
    for lookup in font['GPOS'].table.LookupList.Lookup:
        for st in lookup.SubTable:
            if lookup.LookupType == 9: st = st.ExtSubTable
            if getattr(st, 'LookupType', lookup.LookupType) != 2 and lookup.LookupType not in (2, 9): continue
            if not hasattr(st, 'Format'): continue
            if not hasattr(st, 'Coverage'): continue
            cov = st.Coverage.glyphs
            if st.Format == 1:
                for i, g in enumerate(cov):
                    for pvr in st.PairSet[i].PairValueRecord:
                        v = pvr.Value1.XAdvance if pvr.Value1 and hasattr(pvr.Value1, 'XAdvance') else 0
                        out.setdefault((g, pvr.SecondGlyph), v)
            elif st.Format == 2:
                c1 = st.ClassDef1.classDefs; c2 = st.ClassDef2.classDefs
                allg = font.getGlyphOrder()
                for g in cov:
                    r1 = st.Class1Record[c1.get(g, 0)]
                    for g2 in allg:
                        rec = r1.Class2Record[c2.get(g2, 0)]
                        v = rec.Value1.XAdvance if rec.Value1 and hasattr(rec.Value1, 'XAdvance') else 0
                        if v: out.setdefault((g, g2), v)
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('clone'); ap.add_argument('reference')
    ap.add_argument('--wght', type=float, default=400); ap.add_argument('--px', type=int, default=200)
    a = ap.parse_args()
    C, R = load(a.clone, a.wght), load(a.reference, a.wght)
    cs, rs = C['head'].unitsPerEm, R['head'].unitsPerEm
    ccmap, rcmap = C.getBestCmap(), R.getBestCmap()
    H = int(a.px * 1.6); W = int(a.px * 2.2); base = int(a.px * 1.15); x0 = a.px * 0.4
    rows = []
    for u, cg in sorted(ccmap.items()):
        if u not in rcmap or u == 0x20: continue
        rg = rcmap[u]
        rc, rr = draw(C, cg, a.px, H, W, base, x0), draw(R, rg, a.px, H, W, base, x0)
        ink = max(rr.sum(), 1e-9)
        err = np.abs(rc - rr).sum() / ink * 100                       # shape AND left side bearing
        lc, lr = (lambda m: np.nonzero(m.max(0) > 0.5)[0])(rc), (lambda m: np.nonzero(m.max(0) > 0.5)[0])(rr)
        shift = int(lr[0] - lc[0]) if len(lc) and len(lr) else 0
        err_shape = min(np.abs(np.roll(rc, shift + d, axis=1) - rr).sum() for d in (-2, -1, 0, 1, 2)) / ink * 100   # shape alone
        dadv = C['hmtx'][cg][0] / cs - R['hmtx'][rg][0] / rs
        rows.append((chr(u), err, dadv * 1000, err_shape))
    e = np.array([r[1] for r in rows]); d = np.array([r[2] for r in rows])
    print('%d glyphs compared at %d px per em' % (len(rows), a.px))
    es = np.array([r[3] for r in rows])
    print('shape error, ink aligned (%% of ink): median %.2f, 90th pct %.2f, worst %.2f' % (np.median(es), np.percentile(es, 90), es.max()))
    print('   worst: ' + ' '.join('%s:%.1f' % (r[0], r[3]) for r in sorted(rows, key=lambda r: -r[3])[:8]))
    print('shape + placement on the pen position (%% of ink): median %.2f, 90th pct %.2f' % (np.median(e), np.percentile(e, 90)))
    print('advance width difference (1/1000 em): median abs %.2f, max abs %.2f' % (np.median(np.abs(d)), np.abs(d).max()))
    kc, kr = kern_pairs(C), kern_pairs(R)
    inv_c = {v: k for k, v in ccmap.items()}; inv_r = {v: k for k, v in rcmap.items()}
    kc_u = {(inv_c.get(x), inv_c.get(y)): v / cs * 1000 for (x, y), v in kc.items()}
    kr_u = {(inv_r.get(x), inv_r.get(y)): v / rs * 1000 for (x, y), v in kr.items() if inv_r.get(x) in ccmap and inv_r.get(y) in ccmap}
    keys = set(kc_u) | set(kr_u)
    diffs = np.array([kc_u.get(k, 0) - kr_u.get(k, 0) for k in keys]) if keys else np.zeros(1)
    print('kerning: clone %d pairs, reference %d pairs (among cloned characters); difference median abs %.2f, max abs %.2f (1/1000 em)' % (
        len(kc_u), len([k for k in kr_u if kr_u[k]]), np.median(np.abs(diffs)), np.abs(diffs).max()))
    for tag in ('ascender', 'descender', 'lineGap'):
        print('hhea %s: clone %.1f  reference %.1f  (1/1000 em)' % (tag, getattr(C['hhea'], tag) / cs * 1000, getattr(R['hhea'], tag) / rs * 1000))

if __name__ == '__main__':
    main()
