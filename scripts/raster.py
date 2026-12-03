"""Exact coverage rasterizer for outlines (pen-recording ops) in pixel coordinates, x right, y down.
Point-samples sub-pixel centres with an even-odd scanline fill, so edges are not inflated."""
import numpy as np
SS = 8

def flatten(rec, steps=24):
    polys, cur = [], []
    for op, args in rec:
        if op == 'moveTo':
            if cur: polys.append(cur)
            cur = [tuple(args[0])]
        elif op == 'lineTo':
            cur.append(tuple(args[0]))
        elif op == 'curveTo':
            p0 = np.array(cur[-1]); p1, p2, p3 = (np.array(a) for a in args[-3:])
            t = np.linspace(0, 1, steps + 1)[1:, None]
            cur.extend(map(tuple, (1-t)**3*p0 + 3*(1-t)**2*t*p1 + 3*(1-t)*t**2*p2 + t**3*p3))
        elif op == 'qCurveTo':
            p0 = np.array(cur[-1]); pts = [np.array(a) for a in args]
            ctrl, end = pts[:-1], pts[-1]
            for k, c in enumerate(ctrl):
                e = end if k == len(ctrl) - 1 else (c + ctrl[k+1]) / 2
                t = np.linspace(0, 1, steps + 1)[1:, None]
                cur.extend(map(tuple, (1-t)**2*p0 + 2*(1-t)*t*c + t**2*e)); p0 = e
        elif op in ('closePath', 'endPath'):
            if cur: polys.append(cur); cur = []
    if cur: polys.append(cur)
    return [p for p in polys if len(p) > 2]

def rasterize(rec, H, W):
    """coverage (H x W, 0..1) of an outline given in pixel coordinates (non-zero winding, like real renderers)"""
    out = np.zeros((H*SS, W*SS), bool)
    edges = [np.concatenate([np.array(p)*SS, np.roll(np.array(p)*SS, -1, 0)], 1) for p in flatten(rec)]
    if not edges: return np.zeros((H, W))
    e = np.concatenate(edges); e = e[e[:, 1] != e[:, 3]]
    ylo = np.minimum(e[:, 1], e[:, 3]); yhi = np.maximum(e[:, 1], e[:, 3])
    for row in range(int(max(np.floor(ylo.min()), 0)), int(min(np.ceil(yhi.max()), H*SS))):
        yc = row + 0.5
        m = (ylo <= yc) & (yhi > yc)
        if not m.any(): continue
        x0, y0, x1, y1 = e[m].T
        xs = x0 + (yc - y0) * (x1 - x0) / (y1 - y0)
        d = np.where(y1 > y0, 1, -1)
        o = np.argsort(xs); xs, d = xs[o], d[o]
        wind = np.cumsum(d)
        inside = wind[:-1] != 0                     # span between crossing i and i+1 is filled
        if not inside.any(): continue
        a = np.clip(np.ceil(xs[:-1][inside] - 0.5), 0, W*SS).astype(int)
        b = np.clip(np.ceil(xs[1:][inside] - 0.5), 0, W*SS).astype(int)
        acc = np.zeros(W*SS + 1, np.int32); np.add.at(acc, a, 1); np.add.at(acc, b, -1)
        out[row] = np.cumsum(acc)[:W*SS] > 0
    return out.reshape(H, SS, W, SS).mean(axis=(1, 3))


def record_glyph(glyphset, name):
    """draw a glyph from any font (CFF or TrueType, with components) as moveTo/lineTo/curveTo/closePath ops"""
    from fontTools.pens.basePen import BasePen

    class _Rec(BasePen):
        def __init__(self, gs):
            super().__init__(gs); self.ops = []
        def _moveTo(self, p): self.ops.append(('moveTo', [p]))
        def _lineTo(self, p): self.ops.append(('lineTo', [p]))
        def _curveToOne(self, a, b, c): self.ops.append(('curveTo', [a, b, c]))
        def _closePath(self): self.ops.append(('closePath', []))
        def _endPath(self): self.ops.append(('closePath', []))
    pen = _Rec(glyphset); glyphset[name].draw(pen)
    return pen.ops
