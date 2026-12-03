"""Find the fonts a website uses.

  fontcloner find_fonts <url> --out <dir>

Writes <dir>/fonts.json and fonts.md (every family, weight and style the page actually renders text in,
which elements use it, sample text, and where the font files come from) plus one screenshot per font
in use so you can show the person which is which. Never saves font files."""
import argparse, os, re, json
from collections import defaultdict
from browser import as_url, open_page, SiteBlocked, switch_to_screenshots
from common import write_json, slug

JS = r"""() => {
  const out = {used: [], faces: [], files: [], title: document.title};
  const norm = f => f.replace(/^["']|["']$/g, '').trim().toLowerCase();
  const webFams = new Set(Array.from(document.fonts).map(f => norm(f.family)));
  const loadedFams = new Set(Array.from(document.fonts).filter(f => f.status === 'loaded').map(f => norm(f.family)));
  // the family that actually renders: first in the stack that is a loaded web font, else first one that exists
  const rendered = stack => {
    const fams = stack.split(',').map(x => x.trim().replace(/^["']|["']$/g, ''));
    for (const f of fams) if (loadedFams.has(f.toLowerCase())) return {family: f, web: true};
    for (const f of fams) if (webFams.has(f.toLowerCase())) return {family: f, web: true};
    return {family: fams[0], web: false};
  };
  const seen = new Map();
  const add = (el, txt) => {
    const r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) return;
    const rf = rendered(cs.fontFamily);
    const key = [rf.family, cs.fontWeight, cs.fontStyle].join('|');
    const rec = seen.get(key) || {fontFamily: cs.fontFamily, rendered: rf.family, web: rf.web, weight: cs.fontWeight,
                                   style: cs.fontStyle, tags: {}, samples: [], sizes: {}, chars: 0, first: null};
    const t = el.tagName.toLowerCase();
    rec.tags[t] = (rec.tags[t] || 0) + 1; rec.sizes[cs.fontSize] = (rec.sizes[cs.fontSize] || 0) + 1; rec.chars += txt.length;
    if (rec.samples.length < 4 && txt.length > 3) rec.samples.push(txt.slice(0, 90));
    if (!rec.first && cs.position !== 'fixed' && cs.position !== 'sticky') {
      rec.first = {x: r.left, y: r.top + window.scrollY, w: Math.min(r.width, 1400), h: Math.min(r.height, 400)}; }
    seen.set(key, rec);
  };
  for (const el of document.querySelectorAll('body *')) {
    if (['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG'].includes(el.tagName)) continue;
    let txt = Array.from(el.childNodes).filter(n => n.nodeType === 3).map(n => n.textContent).join(' ').trim();
    if (!txt && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) txt = (el.value || el.placeholder || '').trim();
    if (txt) add(el, txt);
  }
  out.used = Array.from(seen.values()).sort((a, b) => b.chars - a.chars);
  document.fonts.forEach(f => out.faces.push({family: f.family.replace(/^["']|["']$/g, ''), weight: f.weight,
                                              style: f.style, status: f.status}));
  for (const sh of document.styleSheets) {
    let rules; try { rules = sh.cssRules; } catch (e) { continue; }
    for (const r of rules || []) if (r.constructor.name === 'CSSFontFaceRule') {
      out.faces.push({family: r.style.getPropertyValue('font-family').replace(/^["']|["']$/g, ''),
                      weight: r.style.getPropertyValue('font-weight') || 'normal', style: r.style.getPropertyValue('font-style') || 'normal',
                      src: r.style.getPropertyValue('src'), from: 'css'});
    }
  }
  for (const e of performance.getEntriesByType('resource'))
    if (/\.(woff2?|ttf|otf)(\?|$)/i.test(e.name)) out.files.push(e.name);
  return out;
}"""

GENERIC = {'serif', 'sans-serif', 'monospace', 'cursive', 'fantasy', 'system-ui', 'ui-sans-serif', 'ui-serif',
           'ui-monospace', '-apple-system', 'blinkmacsystemfont', 'emoji', 'math', 'fangsong'}

def first_family(stack):
    return stack.split(',')[0].strip().strip('"\'')

def clean_family(fam):
    """Next.js / bundler aliases like __Inter_d65c78 or 'Inter Fallback' -> Inter"""
    f = re.sub(r'^__', '', fam)
    f = re.sub(r'_[0-9a-f]{5,}$', '', f)
    f = re.sub(r'\s*Fallback$', '', f, flags=re.I)
    return f.replace('_', ' ').strip()

def guess_source(files):
    hosts = defaultdict(int)
    for u in files:
        m = re.match(r'https?://([^/]+)', u); hosts[m.group(1) if m else u] += 1
    return dict(hosts)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('url'); ap.add_argument('--out', required=True)
    a = ap.parse_args(); a.url = as_url(a.url)
    os.makedirs(a.out, exist_ok=True)
    with open_page(a.url) as page:
        info = page.evaluate(JS)
        info['files'] = sorted(set(info['files']) | set(page.font_urls))
        page.screenshot(path=os.path.join(a.out, 'page.png'))
        # one cropped screenshot per font in use, at its first appearance
        for i, u in enumerate(info['used'][:12]):
            r = u['first']
            if not r: continue
            try:
                page.evaluate(f"window.scrollTo(0, {max(r['y'] - 100, 0)})"); page.wait_for_timeout(250)
                sy = page.evaluate('window.scrollY')
                clip = {'x': max(r['x'], 0), 'y': max(r['y'] - sy, 0), 'width': max(r['w'], 20), 'height': max(min(r['h'], 300), 12)}
                u['shot'] = 'font-%d.png' % (i + 1)
                page.screenshot(path=os.path.join(a.out, u['shot']), clip=clip)
            except Exception as e:
                u['shot'] = None
    merged = {}
    for u in info['used']:
        fam = u['rendered']
        if not u['web'] and fam.lower() in GENERIC: continue
        key = (fam, u['weight'], u['style'])
        f = merged.setdefault(key, dict(family=fam, clean=clean_family(fam), weight=u['weight'], style=u['style'], web=u['web'],
                                        stack=u['fontFamily'], tags={}, sizes={}, chars=0, samples=[], shot=u.get('shot')))
        for k, v in u['tags'].items(): f['tags'][k] = f['tags'].get(k, 0) + v
        for k, v in u['sizes'].items(): f['sizes'][k] = f['sizes'].get(k, 0) + v
        f['chars'] += u['chars']; f['samples'] = (f['samples'] + u['samples'])[:4]
        f['shot'] = f['shot'] or u.get('shot')
    fams = sorted(merged.values(), key=lambda f: -f['chars'])
    kw = {'normal': '400', 'bold': '700'}
    declared = {}
    for f in info['faces']:
        declared.setdefault(f['family'], set()).add('%s %s' % (kw.get(str(f['weight']).strip(), str(f['weight']).strip()), f['style'] or 'normal'))
    declared = {k: sorted(v) for k, v in declared.items()}
    loaded = [f for f in info['faces'] if f.get('status') == 'loaded' or f.get('from') == 'css']
    for f in fams: f['declared'] = declared.get(f['family'], [])
    report = dict(url=a.url, title=info['title'], fonts_in_use=fams, font_faces=loaded, declared_faces=declared,
                  font_files_hosts=guess_source(info['files']), font_files=sorted(set(info['files']))[:60])
    write_json(os.path.join(a.out, 'fonts.json'), report)
    lines = ['# Fonts on %s' % a.url, '']
    for i, f in enumerate(fams, 1):
        where = ', '.join('%s x%d' % kv for kv in sorted(f['tags'].items(), key=lambda kv: -kv[1])[:5])
        lines.append('%d. **%s** (clean name: %s) weight %s %s%s, used in %s at %s. Sample: "%s"%s%s' % (
            i, f['family'], f['clean'], f['weight'], f['style'], '' if f['web'] else ' [system font, not a web font]',
            where, ', '.join(sorted(f['sizes'], key=lambda k: -f['sizes'][k])[:3]), (f['samples'] or [''])[0][:60],
            '  [screenshot: %s]' % f['shot'] if f['shot'] else '',
            '\n   faces the page declares for it: ' + ', '.join(f['declared']) if f['declared'] else ''))
    lines += ['', 'Font files come from: ' + ', '.join('%s (%d)' % kv for kv in report['font_files_hosts'].items())]
    open(os.path.join(a.out, 'fonts.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))
    if not fams:
        switch_to_screenshots('the page loaded but shows no readable text (it may be all images, a video, a canvas, '
                              'or a page that needs a login)')
    if not any(f['web'] for f in fams):
        print('\nNOTE: this page only uses fonts already on the computer (system fonts), no web fonts. If the font they '
              'mean isn\'t one of these, it is drawn inside an image, logo or video: ask for screenshots.')

if __name__ == '__main__':
    try:
        main()
    except SiteBlocked as e:
        switch_to_screenshots(str(e))
