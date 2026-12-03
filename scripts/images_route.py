"""Fallback when there is no website: clone from screenshots / images of the font.

  fontcloner images_route capture <config.json> --out <capture-dir>
  fontcloner images_route overlay <capture-dir> <font.otf> --out <proof-dir>

config.json (write it after looking at the images):
  {"original_family": "Name of the font in the images, if known", "weight": 400, "style": "normal",
   "images": [{"path": "/abs/caps.png", "text": "ABCDEFGHIJ"},
              {"path": "/abs/mixed.png", "text": "Hamburg 2024"},  ...],
   "cap_em": 0.7,            # optional: cap height as a share of the em (only sets overall size)
   "x_height_ratio": null}   # optional: lowercase x-height / cap height, if no image shows both
Each image = ONE line of text, glyphs in reading order; spaces in "text" mark word gaps (used to measure
the space). If an image's shapes can't be matched to its text automatically, add
"groups": [[0], [1, 2], ...] (component indices left to right, as `components` lists them) and re-run.
A component left out of "groups" is dropped (stray specks, a cut-off neighbour letter at the edge).
ALWAYS Read <capture-dir>/glyph-sheet.png afterwards: the overlay re-sets the same glyphs, so it cannot catch
a wrongly assigned letter; the labelled sheet can.
Writes the same capture-dir format as `fc capture`, so trace / build / verify work unchanged."""
import argparse, os, sys
import numpy as np, cv2
from PIL import Image
from common import load_gray, read_json, write_json, char_file, UPM

FLAT_BOTTOM = set('EFHIKLMNPRTXZhiklmnrxz1247')
FLAT_TOP_CAPS = set('BDEFHIKLMNPRTZ')
FLAT_TOP_LOWER = set('vwxyz')
DESCENDS = set('gjpqyQJ,;()[]{}|/\\_$@')
WARN = []

def components(g, drop_edges=True):
    """shapes in reading order. Tiny specks (labels, noise) are ignored; shapes cut by the left/right edge are
    dropped (a neighbouring letter cut off by the screenshot) and returned separately"""
    n, lab, st, _ = cv2.connectedComponentsWithStats((g > 0.5).astype(np.uint8), 8)
    H, W = g.shape
    big = [i for i in range(1, n) if st[i][4] > max(12, (0.02 * H) ** 2)]
    cut = [i for i in big if drop_edges and (st[i][0] <= 0 or st[i][0] + st[i][2] >= W)]
    keep = [i for i in big if i not in cut]
    keep.sort(key=lambda i: st[i][0] + st[i][2] / 2)
    return lab, st, keep, cut

def owned(g, lab, ids):
    """coverage belonging to these components (anti-aliased edge pixels go to the nearest component)"""
    inv = (lab == 0).astype(np.uint8)
    _, near = cv2.distanceTransformWithLabels(inv, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    ys, xs = np.nonzero(lab); lut = np.zeros(near.max() + 1, dtype=lab.dtype); lut[near[ys, xs]] = lab[ys, xs]
    dist = cv2.distanceTransform(inv, cv2.DIST_L2, 5)
    return np.where(np.isin(lut[near], ids) & (dist < 4), g, 0.0)

# characters drawn as several side-by-side pieces (stacked pieces like i ! : are merged automatically)
PARTS = {'"': 2, '“': 2, '”': 2, '„': 2, '«': 2, '»': 2, '…': 3, '%': 3, '‰': 4}

def as_boxes(st, groups):
    return [dict(ids=list(grp), x0=int(min(st[i][0] for i in grp)), x1=int(max(st[i][0] + st[i][2] for i in grp))) for grp in groups]

def split_touching(lab, boxes, n_expected):
    """letters that touch come out as one shape: cut the widest at its thinnest column until the count matches"""
    while len(boxes) < n_expected:
        widths = [b['x1'] - b['x0'] for b in boxes]; k = int(np.argmax(widths)); b = boxes[k]
        colsum = np.isin(lab, b['ids'])[:, b['x0']:b['x1']].sum(0).astype(float); n = len(colsum)
        lo, hi = int(n * 0.2), int(n * 0.8)
        if hi <= lo: break
        cut = b['x0'] + lo + int(np.argmin(colsum[lo:hi]))
        boxes[k:k + 1] = [dict(b, x1=cut, cut_hi=cut), dict(b, x0=cut, cut_lo=cut)]
    return boxes

def assign(lab, st, keep, chars, override):
    """component groups -> one group per character. Returns (groups, notes) or (None, reason)"""
    if override:
        return as_boxes(st, [[keep[i] for i in grp] for grp in override]), ['groups taken from the config']
    notes = []
    boxes = as_boxes(st, [[i] for i in keep])
    ov = lambda p, q: min(p['x1'], q['x1']) - max(p['x0'], q['x0'])
    # 1. stacked pieces (dots on i/j, colon, !, ?, accents)
    k = 0
    while k < len(boxes) - 1:
        p, q = boxes[k], boxes[k + 1]
        if ov(p, q) > 0.6 * min(p['x1'] - p['x0'], q['x1'] - q['x0']):
            boxes[k] = dict(ids=p['ids'] + q['ids'], x0=min(p['x0'], q['x0']), x1=max(p['x1'], q['x1'])); boxes.pop(k + 1)
        else:
            k += 1
    need = sum(PARTS.get(c, 1) for c in chars)
    # 2. too many: merge neighbours whose boxes overlap (a detached K arm), most-overlapping first
    while len(boxes) > need:
        cand = [(ov(boxes[k], boxes[k + 1]) / max(1, min(boxes[k]['x1'] - boxes[k]['x0'], boxes[k + 1]['x1'] - boxes[k + 1]['x0'])), k)
                for k in range(len(boxes) - 1) if ov(boxes[k], boxes[k + 1]) > 0]
        if not cand:
            return None, 'found %d shapes but the text needs %d; add "groups" (see `components`)' % (len(boxes), need)
        _, k = max(cand); p, q = boxes[k], boxes[k + 1]
        notes.append('merged overlapping shapes at x %d-%d into one character' % (p['x0'], q['x1']))
        boxes[k] = dict(ids=p['ids'] + q['ids'], x0=min(p['x0'], q['x0']), x1=max(p['x1'], q['x1'])); boxes.pop(k + 1)
    # 3. too few: letters touching each other
    if len(boxes) < need:
        before = len(boxes); boxes = split_touching(lab, boxes, need)
        notes.append('split %d touching shape(s) at their thinnest point' % (len(boxes) - before))
        if len(boxes) != need:
            return None, 'found %d shapes but the text needs %d; add "groups"' % (len(boxes), need)
    # 4. hand out pieces in reading order
    out, i = [], 0
    for c in chars:
        n = PARTS.get(c, 1); grp = boxes[i:i + n]; i += n
        g = dict(ids=sum((b['ids'] for b in grp), []), x0=min(b['x0'] for b in grp), x1=max(b['x1'] for b in grp))
        for b in grp:
            if 'cut_lo' in b and b is grp[0]: g['cut_lo'] = b['cut_lo']
            if 'cut_hi' in b and b is grp[-1]: g['cut_hi'] = b['cut_hi']
        out.append(g)
    return out, notes

def edges(cov, which):
    """sub-pixel top (or bottom) edge of the glyph's flat outer edge: the outermost cluster of column edges,
    so an H's crossbar or a serif step never drags it inwards"""
    vals = []
    for x in range(cov.shape[1]):
        col = cov[:, x]
        if (col > 0.98).sum() < 2: continue
        nz = np.nonzero(col > 0.1)[0]
        vals.append(nz[0] + 1 - min(col[nz[0]], 1) if which == 'top' else nz[-1] + min(col[nz[-1]], 1))
    if not vals: return None
    v = np.array(vals); ext = v.min() if which == 'top' else v.max()
    near = v[np.abs(v - ext) < 0.75]
    return float(near.mean()) if len(near) >= 3 else float(np.median(v))

def ink_lr(cov):
    """sub-pixel left/right ink edge; ignores faint compression ringing (under 10% coverage)"""
    c = cov.max(0); xs = np.nonzero(c > 0.1)[0]
    return xs[0] + 1 - c[xs[0]], xs[-1] + c[xs[-1]]

def stems(cov):
    """widths of the vertical strokes cut by a few rows through the middle of the glyph"""
    ys = np.nonzero(cov.max(1) > 0.5)[0]
    if len(ys) < 6: return []
    out = []
    for y in np.linspace(ys[0] + 0.4 * (ys[-1] - ys[0]), ys[0] + 0.6 * (ys[-1] - ys[0]), 5).astype(int):
        row = cov[y]; on = row > 0.5; i = 0
        while i < len(row):
            if on[i]:
                j = i
                while j < len(row) and on[j]: j += 1
                out.append(float(row[max(i - 1, 0):j + 1].sum())); i = j
            else: i += 1
    return out

def depth(cov, s, lo_px, hi_px, side):
    """mean white depth from the bbox edge inside the zone, in units (for the spacing model)"""
    l, r = ink_lr(cov); rows = cov[int(max(lo_px, 0)):int(max(hi_px, 1))]
    dmax = 0.4 * (hi_px - lo_px); out = []
    for row in rows:
        on = np.nonzero(row > 0.5)[0]
        if not len(on): out.append(dmax); continue
        out.append(min((on[0] - l) if side == 0 else (r - on[-1] - 1), dmax))
    return float(np.mean(out)) * s if out else 0.0

def label(idx, path):
    return 'image %d (%s)' % (idx + 1, os.path.basename(path))

def list_components(cfg):
    for idx, im in enumerate(cfg['images']):
        g = load_gray(im['path']); lab, st, keep, cut = components(g)
        print('%s, text "%s":' % (label(idx, im['path']), im['text']))
        for i, k in enumerate(keep):
            print('   %2d: x %d-%d  y %d-%d  area %d' % (i, st[k][0], st[k][0] + st[k][2], st[k][1], st[k][1] + st[k][3], st[k][4]))
        for k in cut:
            print('   dropped (cut off by the image edge): x %d-%d' % (st[k][0], st[k][0] + st[k][2]))

def capture(cfg, out):
    cap_u = cfg.get('cap_em', 0.7) * UPM
    try: int(cfg.get('weight', 400))
    except ValueError: sys.exit('config "weight" must be a number like 400 or 700')
    os.makedirs(os.path.join(out, 'glyphs'), exist_ok=True)
    ims = []
    for idx, im in enumerate(cfg['images']):
        g = load_gray(im['path']); lab, st, keep, cut = components(g)
        chars = [c for c in im['text'] if c != ' ']
        if not keep: sys.exit('%s: found no shapes at all (is it blank, or is the text the same colour as the background?)' % label(idx, im['path']))
        for k in cut: print('%s: dropped a shape cut off by the image edge (x %d-%d)' % (label(idx, im['path']), st[k][0], st[k][0] + st[k][2]))
        grps, notes = assign(lab, st, keep, chars, im.get('groups'))
        if grps is None:
            print('%s: %s. Shapes left to right:' % (label(idx, im['path']), notes))
            for i, k in enumerate(keep): print('   %d: x %d-%d y %d-%d area %d' % (i, st[k][0], st[k][0] + st[k][2], st[k][1], st[k][1] + st[k][3], st[k][4]))
            sys.exit('add "groups" for this image to the config (one list of shape numbers per character; leave out shapes to drop) and run again')
        for n_ in notes: print('%s: %s' % (label(idx, im['path']), n_))
        glyphs = []
        for ch, grp in zip(chars, grps):
            cov = owned(g, lab, grp['ids'])
            if 'cut_lo' in grp or 'cut_hi' in grp:            # a split letter: keep only its side of the cut
                cov = cov.copy()
                if 'cut_lo' in grp: cov[:, :grp['cut_lo']] = 0
                if 'cut_hi' in grp: cov[:, grp['cut_hi']:] = 0
            ys, xs = np.nonzero(cov > 0.004)
            y0, x0 = max(ys.min() - 6, 0), max(xs.min() - 6, 0); y1, x1 = min(ys.max() + 7, g.shape[0]), min(xs.max() + 7, g.shape[1])
            crop = cov[y0:y1, x0:x1]; l, r = ink_lr(crop)
            glyphs.append(dict(ch=ch, pos=len(glyphs), crop=crop, x0=x0, y0=y0, left=x0 + l, right=x0 + r, area=float(crop.sum()), stems=stems(crop),
                               top=y0 + (edges(crop, 'top') or ys.min() - y0), bottom=y0 + (edges(crop, 'bottom') or ys.max() - y0 + 1)))
        # word gaps: which glyph pairs had a space between them
        spaced, k = set(), -1
        for c in im['text']:
            if c == ' ': spaced.add(k)
            else: k += 1
        dh = [gl['bottom'] - gl['top'] for gl in glyphs if gl['ch'].isdigit()]
        oldstyle = len(dh) >= 4 and (max(dh) - min(dh)) > 0.15 * max(dh)        # old-style numbers: 3-9 rise and drop
        fb = (FLAT_BOTTOM - set('3456789')) if oldstyle else FLAT_BOTTOM
        flatb = [gl['bottom'] for gl in glyphs if gl['ch'] in fb]
        base = float(np.median(flatb)) if flatb else float(np.median([gl['bottom'] for gl in glyphs if gl['ch'] not in DESCENDS] or [gl['bottom'] for gl in glyphs]))
        med = lambda S: float(np.median([base - gl['top'] for gl in glyphs if gl['ch'] in S])) if any(gl['ch'] in S for gl in glyphs) else None
        ims.append(dict(i=idx, glyphs=glyphs, base=base, spaced=spaced, cap=med(FLAT_TOP_CAPS), x=med(FLAT_TOP_LOWER),
                        fig=None if oldstyle else (med(set('57')) or med(set('1234567890'))), oldstyle=oldstyle,
                        bang=med(set('!')), s=None))
    # x-height / cap height: measured where an image shows both, else given, else linked through shared glyphs
    mixed = [im['x'] / im['cap'] for im in ims if im['cap'] and im['x']]
    xr = float(np.median(mixed)) if mixed else cfg.get('x_height_ratio')
    for im in ims:
        if im['cap']: im['s'] = cap_u / im['cap']
    def link():
        changed = True
        while changed:
            changed = False
            for a in ims:
                if a['s'] is None: continue
                for b in ims:
                    if b['s'] is not None: continue
                    shared = [(ga, gb) for ga in a['glyphs'] for gb in b['glyphs'] if ga['ch'] == gb['ch']]
                    if shared:
                        b['s'] = float(np.median([a['s'] * np.sqrt(ga['area'] / gb['area']) for ga, gb in shared])); changed = True
    link()
    if xr is None and any(im['s'] is None and im['x'] for im in ims):
        xr = 0.70; WARN.append('No image shows capitals and lowercase together, so lowercase size is ESTIMATED (x-height = 70% of '
                               'cap height). One screenshot of mixed text like "Hamburg" fixes this exactly.')
    for im in ims:
        if im['s'] is None and im['x'] and xr: im['s'] = xr * cap_u / im['x']
    link()
    ref = lambda cond: [w * im['s'] for im in ims if im['s'] for gl in im['glyphs'] for w in gl['stems'] if cond(gl['ch'])]
    caps_ref, low_ref = ref(str.isupper), ref(str.islower)
    for im in ims:
        if im['s'] is not None: continue
        oldstyle = im['oldstyle']
        lower = sum(gl['ch'].islower() for gl in im['glyphs']) > len(im['glyphs']) / 2
        # lowercase stems are a little lighter than capitals: compare like with like when possible
        refw = low_ref if (lower and low_ref) else ([w * 0.95 for w in caps_ref] if lower else (caps_ref or low_ref))
        ref_stem = float(np.median(refw)) if refw else None
        px_stems = [w for gl in im['glyphs'] for w in gl['stems']]
        if (oldstyle or not im['fig']) and ref_stem and px_stems:
            im['s'] = ref_stem / float(np.median(px_stems))
            kind = 'old-style numbers of mixed heights' if oldstyle else ('lowercase with no v w x y z and no letter shared with a sized image' if lower else 'nothing else to size it by')
            WARN.append('%s: sized by matching stroke thickness to %s letters (%s); check its overlay.' % (
                label(im['i'], cfg['images'][im['i']]['path']), 'lowercase' if lower and low_ref else 'the', kind))
        elif im['fig']:
            im['s'] = cap_u / im['fig']; WARN.append('%s: numbers assumed to be capital height.' % label(im['i'], cfg['images'][im['i']]['path']))
        if im['s'] is None and im['bang']:
            im['s'] = cap_u / im['bang']; WARN.append('%s: "!" assumed to be capital height.' % label(im['i'], cfg['images'][im['i']]['path']))
        if im['s'] is None:
            sys.exit('%s has nothing to size it by (no flat-topped capitals, x z v w y, numbers, "!" or a letter shared with another image)' % label(im['i'], cfg['images'][im['i']]['path']))
    link()
    # spacing: gaps between neighbours = right side of one + left side of the next. Split by a shape model
    obs, dep = [], {}
    for im in ims:
        s, gl = im['s'], im['glyphs']
        zone = (im['cap'] or (im['x'] / (xr or 0.7) if im['x'] else None) or 0.7 * UPM / s)
        for g_ in gl:
            c = g_['crop']; lo = (im['base'] - zone) - g_['y0']; hi = im['base'] - g_['y0']
            dep.setdefault(g_['ch'], (depth(c, s, lo, hi, 0), depth(c, s, lo, hi, 1)))
        for k in range(len(gl) - 1):
            if k in im['spaced']: continue
            obs.append((gl[k]['ch'], gl[k + 1]['ch'], (gl[k + 1]['left'] - gl[k]['right']) * s))
    A = np.array([[2, -(dep[x][1] + dep[y][0])] for x, y, _ in obs]) if obs else np.zeros((0, 2))
    if len(obs) >= 4:
        (aa, bb), *_ = np.linalg.lstsq(A, np.array([o[2] for o in obs]), rcond=None); bb = float(np.clip(bb, 0, 1))
        aa = float(np.mean([(g + bb * (dep[x][1] + dep[y][0])) / 2 for x, y, g in obs]))
    else:
        aa, bb = 0.05 * UPM, 0.3; WARN.append('Too few letter pairs to measure spacing; spacing is estimated.')
    pred = lambda ch, side: aa - bb * dep[ch][side]
    keys = sorted({(x, 1) for x, _, _ in obs} | {(y, 0) for _, y, _ in obs})
    col = {k: i for i, k in enumerate(keys)}
    rows, rhs = [], []
    for x, y, gap in obs:                         # observed gaps (strong)
        r = np.zeros(len(keys)); r[col[(x, 1)]] = 1; r[col[(y, 0)]] = 1; rows.append(r * 10); rhs.append(gap * 10)
    for k in keys:                                # shape model (weak prior)
        r = np.zeros(len(keys)); r[col[k]] = 1; rows.append(r * 0.1); rhs.append(pred(*k) * 0.1)
    sol = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)[0] if keys else []
    fitted = {k: float(sol[col[k]]) for k in keys}
    side = lambda ch, sd: fitted.get((ch, sd), pred(ch, sd))
    spaces = []
    for im in ims:
        for k in im['spaced']:
            if 0 <= k < len(im['glyphs']) - 1:
                a_, b_ = im['glyphs'][k], im['glyphs'][k + 1]
                spaces.append((b_['left'] - a_['right']) * im['s'] - side(a_['ch'], 1) - side(b_['ch'], 0))
    space = float(np.median(spaces)) if spaces else 0.25 * UPM
    if not spaces: WARN.append('No word gaps in the images; the space is set to 0.25 em.')
    # keep the sharpest copy of each character (most pixels per unit)
    best = {}
    for im in ims:
        for gl in im['glyphs']:
            if gl['ch'] not in best or im['s'] < best[gl['ch']][0]['s']: best[gl['ch']] = (im, gl)
    gmeta, ymax, ymin = {}, 0, 0
    for ch, (im, gl) in best.items():
        s = im['s']; lsb, rsb = side(ch, 0), side(ch, 1)
        Image.fromarray((np.clip(gl['crop'], 0, 1) * 255).astype(np.uint8)).save(os.path.join(out, 'glyphs', char_file(ch)))
        ox = gl['left'] - gl['x0'] - lsb / s; by = im['base'] - gl['y0']
        adv = lsb + (gl['right'] - gl['left']) * s + rsb
        gmeta[ch] = dict(file=char_file(ch), ox=ox, by=by, units_per_px=s, adv_units=adv,
                         src=dict(image=im['i'], x0=gl['x0'], y0=gl['y0']))
        ymax = max(ymax, (im['base'] - gl['top']) * s); ymin = min(ymin, (im['base'] - gl['bottom']) * s)
    asc, desc = max(ymax, 0.8 * cap_u / 0.7), max(-ymin, 0.2 * UPM)
    meta = dict(source='images', family=cfg.get('original_family', ''), weight=cfg.get('weight', 400), style=cfg.get('style', 'normal'),
                mode='images', upm=UPM, em_px=None, units_per_px=None, ascent=asc, descent=desc,
                lineGap=max(0.0, 1.2 * UPM - asc - desc), capHeight=cap_u, xHeight=(xr or 0.7) * cap_u,
                space=space, nbsp=space, glyphs=gmeta, missing=[], kerning=[], ligatures={},
                images=[dict(path=im_['path'], text=im_['text'], s=ims[i]['s'], base=ims[i]['base'],
                             first_left=ims[i]['glyphs'][0]['left'], first_char=ims[i]['glyphs'][0]['ch'])
                        for i, im_ in enumerate(cfg['images'])],
                warnings=WARN, spacing_model=dict(a=aa, b=bb, pairs=len(obs)))
    # shapes that can't be right (two letters glued together, a speck, a stray mark above the line)
    xh = (xr or 0.7) * cap_u
    widths = {ch: (gl['right'] - gl['left']) * im['s'] for ch, (im, gl) in best.items()}
    heights = {ch: ((gl['bottom'] - gl['top']) * im['s'], (im['base'] - gl['top']) * im['s']) for ch, (im, gl) in best.items()}
    letters = [w for ch, w in widths.items() if ch.isalnum()]
    medw = float(np.median(letters)) if letters else 0.55 * UPM
    for ch in best:
        w, (h, top) = widths[ch], heights[ch]
        why = []
        if w > 2.3 * medw: why.append('%.1fx wider than a typical letter (two characters glued together?)' % (w / medw))
        if ch.isalnum() and w < 0.12 * medw and ch not in 'iIl1|j!': why.append('far too narrow (a sliver or a speck?)')
        if ch in 'acemnorsuvwxz' and top > 1.3 * xh: why.append('taller than a lowercase letter should be')
        if ch in '.,-_' and h > 0.6 * cap_u: why.append('taller than this mark should be')
        if top > 1.6 * cap_u: why.append('reaches far above the capitals (a stray mark joined it?)')
        if why: WARN.append('glyph "%s": %s. Check glyph-sheet.png and fix with "groups" if it is wrong.' % (ch, '; '.join(why)))
    meta['warnings'] = WARN
    write_json(os.path.join(out, 'meta.json'), meta)
    glyph_sheet(best, os.path.join(out, 'glyph-sheet.png'), cfg)
    print('captured %d glyphs from %d images; spacing from %d letter pairs' % (len(gmeta), len(ims), len(obs)))
    print('READ glyph-sheet.png now: every captured shape with the character it was assigned to.')
    for w in WARN: print('WARNING: ' + w)

def glyph_sheet(best, path, cfg):
    """every captured glyph, labelled with its character and source image (each enlarged to fill its cell)"""
    from PIL import ImageDraw
    from verify import label_font
    items = sorted(best.items(), key=lambda kv: (kv[1][0]['i'], kv[1][1]['pos']))
    cell, cols = 180, 10
    sheet = Image.new('RGB', (cols * cell, ((len(items) + cols - 1) // cols) * (cell + 30)), (25, 25, 25))
    d = ImageDraw.Draw(sheet); f = label_font(22)
    for n, (ch, (im, gl)) in enumerate(items):
        c = gl['crop']; k = min((cell - 20) / max(c.shape), 1e9)
        g = Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)).resize((max(1, int(c.shape[1] * k)), max(1, int(c.shape[0] * k))))
        x, y = (n % cols) * cell, (n // cols) * (cell + 30)
        sheet.paste(Image.merge('RGB', (g, g, g)), (x + (cell - g.width) // 2, y + 30 + (cell - 20 - g.height) // 2))
        d.text((x + 6, y + 4), '"%s"  img %d' % (ch, im['i'] + 1), fill=(120, 200, 255), font=f)
        d.rectangle([x, y, x + cell - 1, y + cell + 29], outline=(70, 70, 70))
    sheet.save(path)

def overlay(cap, font_path, out):
    """re-set every source line in the clone at the image's own size and position, and overlay it"""
    from fontTools.ttLib import TTFont
    from raster import rasterize, record_glyph
    meta = read_json(os.path.join(cap, 'meta.json')); f = TTFont(font_path); gs = f.getGlyphSet(); cmap = f.getBestCmap(); hm = f['hmtx']
    os.makedirs(out, exist_ok=True); rows = []
    for i, im in enumerate(meta['images']):
        g = load_gray(im['path']); H, W = g.shape; s = im['s']
        # start the line at its first assigned letter's measured ink edge, then let the font's widths do the rest
        first = im['first_char']
        from fontTools.pens.boundsPen import BoundsPen
        bp = BoundsPen(gs); gs[cmap[ord(first)]].draw(bp)
        pen = im['first_left'] - ((bp.bounds[0] if bp.bounds else 0) / s)
        render = np.zeros_like(g)
        for c in im['text']:
            if c == ' ':
                pen += hm['space'][0] / s; continue
            name = cmap.get(ord(c))
            if not name: continue
            ops = record_glyph(gs, name)
            render = np.maximum(render, rasterize([(op, [(pen + x / s, im['base'] - y / s) for x, y in a]) for op, a in ops], H, W))
            pen += hm[name][0] / s
        # only the part of the image the text covers (drops cut-off neighbours at the edges)
        cols = np.nonzero(render.max(0) > 0.02)[0]
        lo, hi = max(cols[0] - 4, 0), min(cols[-1] + 5, W)
        gg, rr = g[:, lo:hi], render[:, lo:hi]
        m = (gg > 0.1) | (rr > 0.1)
        best = min((float(np.abs(np.roll(rr, d, 1) - gg)[m].mean()), d) for d in range(-8, 9))
        rows.append((os.path.basename(im['path']), float(np.abs(rr - gg)[m].mean() * 100),
                     float(((gg > .5) & (rr > .5)).sum() / max(((gg > .5) | (rr > .5)).sum(), 1) * 100), best[1]))
        panel = np.concatenate([np.stack([g] * 3, -1), np.stack([g, render, render], -1)], 0)
        Image.fromarray((np.clip(panel, 0, 1) * 255).astype(np.uint8)).save(os.path.join(out, 'overlay-%02d.png' % i))
    for r in rows:
        print('%-34s error on ink %.2f%%  ink match %.2f%%%s' % (r[0], r[1], r[2], '' if abs(r[3]) <= 1 else
              '   (lines up %+d px better: spacing drift, not shape)' % r[3]))
    print('Note: this re-sets the same letters, so it cannot catch a wrongly assigned letter. glyph-sheet.png can.')
    write_json(os.path.join(out, 'overlay.json'), rows)

def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('capture'); c.add_argument('config'); c.add_argument('--out', required=True)
    l = sub.add_parser('components'); l.add_argument('config')
    o = sub.add_parser('overlay'); o.add_argument('capture'); o.add_argument('font'); o.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.cmd == 'capture': capture(read_json(a.config), a.out)
    elif a.cmd == 'components': list_components(read_json(a.config))
    else: overlay(a.capture, a.font, a.out)

if __name__ == '__main__':
    main()
