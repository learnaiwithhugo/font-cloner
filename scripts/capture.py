"""Capture a font from a website by rendering it in the page that already uses it.

  fontcloner capture <url> --family "<css family>" --weight 400 [--style normal|italic]
             [--chars basic+typographic] --out <capture-dir> [--mode auto|canvas|dom] [--em 1000] [--size 16]

Draws every character huge (default 1000 px per em) with the page's own loaded font and records
the font's real advance widths, kerning pairs, ascent/descent/line gap, x-height and cap height.
Nothing is guessed: positions are exact, so the trace sits at the right size and place.
Modes: canvas (default, fastest, sub-pixel exact) and dom (screenshots of real page text, the fallback).
--size N: for fonts that change shape with size (variable optical size): capture the design used at N css px.
Never saves the font file itself."""
import argparse, base64, io, os, sys
import numpy as np
from PIL import Image
from browser import as_url, open_page, UA, SiteBlocked, switch_to_screenshots
from common import UPM, charset, char_file, write_json

FACE_JS = r"""async ({family, weight, style, chars, em}) => {
  const norm = s => s.replace(/^["']|["']$/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const font = `${style} ${weight} ${em}px "${family}"`;
  try { await document.fonts.load(font, chars); } catch (e) {}
  await document.fonts.ready;
  const faces = Array.from(document.fonts).filter(f => norm(f.family) === norm(family));
  const kw = {normal: 400, bold: 700, lighter: 100, bolder: 900};
  const wOk = f => { const p = String(f.weight).trim().split(/\s+/).map(v => kw[v] !== undefined ? kw[v] : Number(v));
                     return p.length > 1 ? (weight >= p[0] && weight <= p[1]) : Math.abs(p[0] - weight) < 1; };
  const sOk = f => (style === 'normal') ? f.style === 'normal' : /italic|oblique/.test(f.style);
  const match = faces.filter(f => wOk(f) && sOk(f));
  return {faces: faces.map(f => ({weight: f.weight, style: f.style, status: f.status})),
          matched: match.length, loaded: match.filter(f => f.status === 'loaded').length,
          check: document.fonts.check(font, chars)};
}"""

CANVAS_JS = r"""async ({family, weight, style, chars, em, kernSet, shapes}) => {
  const font = `${style} ${weight} ${em}px "${family}"`;
  const c = document.createElement('canvas'); let ctx = c.getContext('2d');
  const setFont = (f, k) => { ctx.font = f; ctx.fontKerning = k || 'none'; ctx.textBaseline = 'alphabetic'; };
  // which characters does this font really have? (a missing one falls back, and the fallbacks differ)
  const has = ch => {
    setFont(`${style} ${weight} 200px "${family}", monospace`); const a = ctx.measureText(ch).width;
    setFont(`${style} ${weight} 200px "${family}", serif`); const b = ctx.measureText(ch).width;
    setFont(`${style} ${weight} 200px monospace`); const m = ctx.measureText(ch).width;
    return Math.abs(a - b) < 1e-3 && !(Math.abs(a - m) < 1e-3 && ch.trim() === '');
  };
  const present = {};
  for (const ch of chars) present[ch] = has(ch);
  const hasH = has('H'), hasX = has('x');          // (has() changes the font: measure everything else after it)
  setFont(font);
  const H = ctx.measureText('H'), X = ctx.measureText('x');
  const metrics = {ascent: H.fontBoundingBoxAscent, descent: H.fontBoundingBoxDescent,
                   capHeight: hasH ? H.actualBoundingBoxAscent : null,
                   xHeight: hasX ? X.actualBoundingBoxAscent : null,
                   space: ctx.measureText(' ').width, nbsp: ctx.measureText(' ').width};
  // line gap: a line-height:normal box is ascent + descent + lineGap
  const d = document.createElement('div');
  d.style.cssText = `position:absolute;left:-99999px;top:0;font:${font};line-height:normal;white-space:pre;letter-spacing:0;text-transform:none`;
  d.textContent = 'H'; document.body.appendChild(d);
  metrics.lineHeightNormal = d.getBoundingClientRect().height; d.remove();
  // ligature probe (reported only)
  setFont(font, 'none');
  const lig = {};
  for (const s of ['fi', 'fl', 'ff', 'ffi']) lig[s] = ctx.measureText(s).width - [...s].reduce((t, ch) => t + ctx.measureText(ch).width, 0);
  // glyphs
  const glyphs = [];
  const pad = Math.ceil(em * 0.02) + 4;
  for (const ch of (shapes === false ? [] : chars)) {
    if (!present[ch]) continue;
    setFont(font);
    const m = ctx.measureText(ch);
    const L = Math.ceil(m.actualBoundingBoxLeft) + pad, R = Math.ceil(m.actualBoundingBoxRight) + pad;
    const A = Math.ceil(m.actualBoundingBoxAscent) + pad, D = Math.ceil(m.actualBoundingBoxDescent) + pad;
    c.width = Math.max(L + R, 8); c.height = Math.max(A + D, 8);
    ctx = c.getContext('2d'); setFont(font);
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, c.width, c.height);
    ctx.fillStyle = '#fff'; ctx.fillText(ch, L, A);
    glyphs.push({ch, ox: L, by: A, w: c.width, h: c.height, adv: m.width, png: c.toDataURL('image/png')});
  }
  // kerning: width with kerning on minus width with it off (ligatures cancel out)
  const kern = [];
  const ks = [...kernSet].filter(ch => present[ch] || ch === ' ');
  for (const a of ks) for (const b of ks) {
    setFont(font, 'normal'); const on = ctx.measureText(a + b).width;
    setFont(font, 'none'); const off = ctx.measureText(a + b).width;
    if (Math.abs(on - off) > em * 0.00025) kern.push([a, b, on - off]);
  }
  return {present, metrics, glyphs, kern, lig};
}"""

DOM_JS = r"""({family, weight, style, ch, em}) => {
  let host = document.getElementById('__fc_host');
  if (!host) { host = document.createElement('div'); host.id = '__fc_host';
    host.style.cssText = 'position:fixed;left:0;top:0;background:#000;z-index:2147483647;padding:0;margin:0';
    document.body.appendChild(host); }
  host.innerHTML = '';
  const line = document.createElement('div');
  line.style.cssText = `font:${style} ${weight} ${em}px "${family}";line-height:${em * 1.6}px;color:#fff;white-space:pre;` +
                       `padding:0 ${em * 0.4}px;font-kerning:none;font-feature-settings:"liga" 0, "calt" 0;letter-spacing:0;` +
                       `-webkit-font-smoothing:antialiased`;
  const span = document.createElement('span'); span.textContent = ch;
  const mark = document.createElement('span'); mark.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
  line.appendChild(span); line.appendChild(mark); host.appendChild(line);
  const r = span.getBoundingClientRect(), b = mark.getBoundingClientRect(), h = host.getBoundingClientRect();
  return {ox: r.left, by: b.bottom, adv: r.width, w: h.width, h: h.height};
}"""

DOM_METRICS_JS = r"""async ({family, weight, style, chars, em, kernSet}) => {
  const mk = (txt, extra) => { const e = document.createElement('span');
    e.style.cssText = `position:absolute;left:0;top:0;white-space:pre;font:${style} ${weight} ${em}px "${family}";` + (extra || '');
    e.textContent = txt; document.body.appendChild(e); return e; };
  const width = (txt, fam, kern) => { const e = mk(txt, `font-family:${fam};font-kerning:${kern || 'none'};font-feature-settings:"liga" 0,"calt" 0`);
    const w = e.getBoundingClientRect().width; e.remove(); return w; };
  const present = {};
  for (const ch of chars) present[ch] = Math.abs(width(ch, `"${family}", monospace`) - width(ch, `"${family}", serif`)) < 1e-3;
  // inline content box = ascent + descent; an empty inline-block sits on the baseline
  const box = document.createElement('div'); box.style.cssText = `position:absolute;left:0;top:0;font:${style} ${weight} ${em}px "${family}";line-height:normal;white-space:pre`;
  const sp = document.createElement('span'); sp.textContent = 'Hx'; const mark = document.createElement('span');
  mark.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
  box.appendChild(sp); box.appendChild(mark); document.body.appendChild(box);
  const r = sp.getBoundingClientRect(), b = mark.getBoundingClientRect(), bx = box.getBoundingClientRect(); box.remove();
  const metrics = {ascent: b.bottom - r.top, descent: r.bottom - b.bottom, lineHeightNormal: bx.height,
                   space: width(' ', `"${family}"`), nbsp: width(' ', `"${family}"`), capHeight: null, xHeight: null};
  const kern = [];
  const ks = [...kernSet].filter(ch => present[ch] || ch === ' ');
  const e = mk('', `font-feature-settings:"liga" 0,"calt" 0`);
  for (const a of ks) for (const c of ks) {
    e.textContent = a + c; e.style.fontKerning = 'normal'; const on = e.getBoundingClientRect().width;
    e.style.fontKerning = 'none'; const off = e.getBoundingClientRect().width;
    if (Math.abs(on - off) > em * 0.00025) kern.push([a, c, on - off]);
  }
  e.remove();
  return {present, metrics, kern, lig: {}};
}"""


DOM_JS = r"""({family, weight, style, ch, em, vs}) => {
  let host = document.getElementById('__fc_host');
  if (!host) { host = document.createElement('div'); host.id = '__fc_host';
    host.style.cssText = 'position:fixed;left:0;top:0;background:#000;z-index:2147483647;padding:0;margin:0';
    document.body.appendChild(host); }
  host.innerHTML = '';
  const line = document.createElement('div');
  line.style.cssText = `font:${style} ${weight} ${em}px "${family}";line-height:${em * 1.6}px;color:#fff;white-space:pre;` +
                       `padding:0 ${em * 0.4}px;font-kerning:none;font-feature-settings:"liga" 0, "calt" 0;letter-spacing:0;` +
                       `text-transform:none;-webkit-font-smoothing:antialiased;font-synthesis:none;${vs}`;
  const span = document.createElement('span'); span.textContent = ch;
  const mark = document.createElement('span'); mark.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
  line.appendChild(span); line.appendChild(mark); host.appendChild(line);
  const r = span.getBoundingClientRect(), b = mark.getBoundingClientRect(), h = host.getBoundingClientRect();
  return {ox: r.left, by: b.bottom, adv: r.width, w: h.width, h: h.height};
}"""

DOM_METRICS_JS = r"""async ({family, weight, style, chars, em, kernSet, vs}) => {
  const base = `position:absolute;left:0;top:0;white-space:pre;letter-spacing:0;word-spacing:0;text-transform:none;font-synthesis:none;` +
               `font:${style} ${weight} ${em}px "${family}";${vs}`;
  const mk = (txt, extra) => { const e = document.createElement('span'); e.style.cssText = base + (extra || '');
    e.textContent = txt; document.body.appendChild(e); return e; };
  const width = (txt, fam, kern) => { const e = mk(txt, `font-family:${fam};font-kerning:${kern || 'none'};font-feature-settings:"liga" 0,"calt" 0`);
    const w = e.getBoundingClientRect().width; e.remove(); return w; };
  const present = {};
  for (const ch of chars) present[ch] = Math.abs(width(ch, `"${family}", monospace`) - width(ch, `"${family}", serif`)) < 1e-3;
  // an inline box's content area = ascent + descent; an empty inline-block sits on the baseline
  const box = document.createElement('div'); box.style.cssText = base.replace('position:absolute;left:0;top:0;', 'position:absolute;left:0;top:0;line-height:normal;');
  const sp = document.createElement('span'); sp.textContent = 'Hx'; const mark = document.createElement('span');
  mark.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
  box.appendChild(sp); box.appendChild(mark); document.body.appendChild(box);
  const r = sp.getBoundingClientRect(), b = mark.getBoundingClientRect(), bx = box.getBoundingClientRect(); box.remove();
  const metrics = {ascent: b.bottom - r.top, descent: r.bottom - b.bottom, lineHeightNormal: bx.height,
                   space: width(' ', `"${family}"`), nbsp: width(' ', `"${family}"`), capHeight: null, xHeight: null};
  const kern = [];
  const ks = [...kernSet].filter(ch => present[ch] || ch === ' ');
  const e = mk('', `font-feature-settings:"liga" 0,"calt" 0`);
  for (const a of ks) for (const c of ks) {
    e.textContent = a + c; e.style.fontKerning = 'normal'; const on = e.getBoundingClientRect().width;
    e.style.fontKerning = 'none'; const off = e.getBoundingClientRect().width;
    if (Math.abs(on - off) > em * 0.00025) kern.push([a, c, on - off]);
  }
  e.remove();
  return {present, metrics, kern, lig: {}, glyphs: []};
}"""

PROBE_JS = r"""({family, weight, style, size, vs}) => {
  // does the font change shape with size (variable optical size axis)? compare width per em at 16 px and 1000 px
  const w = (px, extra) => { const e = document.createElement('span');
    e.style.cssText = `position:absolute;left:-99999px;white-space:pre;font:${style} ${weight} ${px}px "${family}";letter-spacing:0;text-transform:none;` + (extra || '');
    e.textContent = 'Hamburgefonstiv 0123'; document.body.appendChild(e); const r = e.getBoundingClientRect().width / px; e.remove(); return r; };
  return {small: w(16), big: w(1000), fixed_small: size ? w(16, vs) : null, fixed_big: size ? w(1000, vs) : null};
}"""

def decode_png(data_url):
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(',', 1)[1]))).convert('L')

def dom_shapes(browser, url, args, chars, present, out, dom_em, dsf, vs):
    """screenshots of real page text, one character at a time"""
    ctx = browser.new_context(viewport={'width': dom_em * 4, 'height': int(dom_em * 2.2)}, device_scale_factor=dsf, user_agent=UA)
    p = ctx.new_page(); p.goto(url, wait_until='domcontentloaded', timeout=60000)
    try: p.wait_for_load_state('networkidle', timeout=20000)
    except Exception: pass
    p.evaluate(FACE_JS, args)
    meta = {}
    for ch in chars:
        if not present.get(ch): continue
        r = p.evaluate(DOM_JS, dict(args, ch=ch, em=dom_em, vs=vs))
        shot = p.screenshot(clip={'x': 0, 'y': 0, 'width': r['w'], 'height': r['h']})
        Image.open(io.BytesIO(shot)).convert('L').save(os.path.join(out, 'glyphs', char_file(ch)))
        meta[ch] = dict(file=char_file(ch), ox=r['ox'] * dsf, by=r['by'] * dsf, adv=r['adv'] * dsf)
    ctx.close()
    return meta

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('url'); ap.add_argument('--family', required=True); ap.add_argument('--weight', type=int, default=400)
    ap.add_argument('--style', default='normal', choices=['normal', 'italic', 'oblique'])
    ap.add_argument('--chars', default='basic+typographic')
    ap.add_argument('--out', required=True); ap.add_argument('--mode', default='auto', choices=['auto', 'canvas', 'dom'])
    ap.add_argument('--em', type=int, default=1000); ap.add_argument('--allow-synthetic', action='store_true')
    ap.add_argument('--size', type=float, help='css px size whose design to capture (fonts with optical sizing)')
    a = ap.parse_args(); a.url = as_url(a.url)
    chars = charset(a.chars)
    os.makedirs(os.path.join(a.out, 'glyphs'), exist_ok=True)
    args = dict(family=a.family, weight=a.weight, style=a.style, chars=chars, em=a.em)
    vs = ('font-optical-sizing:none;font-variation-settings:"opsz" %g;' % a.size) if a.size else ''
    kern_set = ' ' + ''.join(ch for ch in chars if ch.isprintable() and not ch.isspace())
    with open_page(a.url) as page:
        face = page.evaluate(FACE_JS, args)
        seen = sorted({(f['weight'], f['style']) for f in face['faces']})
        print('faces declared for "%s" on the page: %s' % (a.family, ', '.join('%s %s' % ws for ws in seen) or 'none'))
        if face['matched'] == 0 and not a.allow_synthetic:
            sys.exit('STOP: the page has no %s %s face for "%s". The browser would fake it (synthetic bold/italic), '
                     'which is not the real design. Pick one of the faces listed above.' % (a.weight, a.style, a.family))
        if face['loaded'] == 0:
            print('warning: the matching face did not report "loaded"; check the glyph sheet carefully')
        probe = page.evaluate(PROBE_JS, dict(args, size=a.size, vs=vs))
        drift = probe['small'] / probe['big'] - 1
        res, mode = None, a.mode
        if a.size:
            # optical-size capture: everything from page text with the size's design pinned
            res = page.evaluate(DOM_METRICS_JS, dict(args, kernSet=kern_set, vs=vs)); mode = 'dom'
        else:
            try:
                res = page.evaluate(CANVAS_JS, dict(args, kernSet=kern_set, shapes=(a.mode != 'dom')))
                if a.mode != 'dom':
                    inked = [g for g in res['glyphs'][:12] if np.asarray(decode_png(g['png'])).max() >= 128]
                    if not inked: raise RuntimeError('canvas drew nothing')
                    mode = 'canvas'
                else:
                    mode = 'dom'
            except Exception as e:
                if a.mode == 'canvas': raise
                print('canvas text unavailable (%s); measuring and capturing from page text instead' % e)
                res = page.evaluate(DOM_METRICS_JS, dict(args, kernSet=kern_set, vs='')); mode = 'dom'
        present, metrics, kern, lig = res['present'], res['metrics'], res['kern'], res['lig']
        n_present = sum(1 for ch in chars if present.get(ch))
        if n_present < 0.5 * len(chars):
            print('only %d of %d characters rendered in "%s".' % (n_present, len(chars), a.family))
            switch_to_screenshots('the font never loaded in the automated browser (or the family name is wrong: '
                                  'use the exact name find_fonts printed, and try that once before switching)')
        if mode == 'canvas':
            glyph_meta = {}
            for g in res['glyphs']:
                decode_png(g['png']).save(os.path.join(a.out, 'glyphs', char_file(g['ch'])))
                glyph_meta[g['ch']] = dict(file=char_file(g['ch']), ox=g['ox'], by=g['by'], adv=g['adv'] * 1.0)
            em_px = a.em
        else:
            dom_em, dsf = min(a.em, 500), 2          # 500 css px per em at device scale 2 = 1000 px per em
            glyph_meta = dom_shapes(page.context.browser, a.url, args, chars, present, a.out, dom_em, dsf, vs)
            em_px = dom_em * dsf
    mu = UPM / float(a.em)            # metrics and kerning were measured at --em px per em
    upp = UPM / float(em_px)          # glyph images are at em_px
    m = metrics
    meta = dict(source=a.url, family=a.family, weight=a.weight, style=a.style, mode=mode, size=a.size, upm=UPM,
                em_px=em_px, units_per_px=upp,
                ascent=m['ascent'] * mu, descent=m['descent'] * mu,
                lineGap=max(0.0, m['lineHeightNormal'] - m['ascent'] - m['descent']) * mu,
                capHeight=(m['capHeight'] * mu) if m.get('capHeight') else None,
                xHeight=(m['xHeight'] * mu) if m.get('xHeight') else None,
                space=m['space'] * mu, nbsp=m['nbsp'] * mu,
                glyphs={ch: dict(g, adv_units=g['adv'] * upp) for ch, g in glyph_meta.items()},
                missing=[ch for ch in chars if not present.get(ch)],
                kerning=[[x, y, v * mu] for x, y, v in kern],
                ligatures={k: v * mu for k, v in lig.items()},
                optical_size_drift=drift)
    write_json(os.path.join(a.out, 'meta.json'), meta)
    print('captured %d glyphs (%s mode, %d px per em), %d kerning pairs, missing from the font: %s' % (
        len(glyph_meta), mode, em_px, len(kern), ''.join(meta['missing']) or 'none'))
    if any(abs(v) > 1 for v in meta['ligatures'].values()):
        print('note: the font has ligatures (%s); the clone sets those letters separately' %
              ', '.join(k for k, v in meta['ligatures'].items() if abs(v) > 1))
    if abs(drift) > 0.003 and not a.size:
        print('WARNING: this font changes shape with size (optical sizing: text is %.1f%% %s per em at 16 px than at 1000 px). '
              'This capture is its large-size design. For the design used at a specific size, run again with --size <css px> '
              '(e.g. the body text size find_fonts reported).' % (abs(drift) * 100, 'wider' if drift > 0 else 'narrower'))

if __name__ == '__main__':
    try:
        main()
    except SiteBlocked as e:
        switch_to_screenshots(str(e))
