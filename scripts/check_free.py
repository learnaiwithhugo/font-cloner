"""Is there a free, legal version of this font? Checks Google Fonts, Fontsource and Fontshare.

  fontcloner check_free "<family name>" [--download <dir>]

Prints the matches (source, licence, weights). With --download, saves the real font files from the
official source into <dir>. Exit codes: 0 = an exact free version exists, 3 = none found (probably a paid font),
4 = could not check (a catalogue was unreachable), 5 = only a close name matched (e.g. "Inter Variable" vs
"Inter"): compare it by eye, then download with --accept-close.
Google Fonts downloads are the official variable files (e.g. Inter[opsz,wght].ttf) plus static/ cuts when
Google provides them; Fontshare gives .ttf and .woff2. Quote file names with [ ] in the shell."""
import argparse, io, json, os, re, sys, urllib.request, zipfile, difflib

def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.lower())

def loose(s):
    """drops words sites add to family names (Variable, Web...). Matches on this are only suggestions."""
    s = re.sub(r'\b(variable|var|vf|web|webfont|wf)\b', ' ', s.lower())
    return re.sub(r'[^a-z0-9]', '', s)

def get(url, binary=False):
    req = urllib.request.Request(url, headers={'User-Agent': 'font-cloner'})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    return data if binary else json.loads(data)

def fontsource(name):
    out = []
    try:
        cat = get('https://api.fontsource.org/v1/fonts')
    except Exception as e:
        return [], 'fontsource unreachable: %s' % e
    n = norm(name)
    for f in cat:
        if norm(f['family']) == n or norm(f['id']) == n:
            out.append(dict(source='Google Fonts' if f['type'] == 'google' else 'Fontsource', family=f['family'],
                            id=f['id'], license=f.get('license'), weights=f.get('weights'), styles=f.get('styles'),
                            exact=True))
    if not out:
        l = loose(name)
        close = set(difflib.get_close_matches(l, [loose(f['family']) for f in cat], n=3, cutoff=0.85))
        for f in cat:
            if loose(f['family']) == l and l:
                out.append(dict(source='Google Fonts' if f['type'] == 'google' else 'Fontsource', family=f['family'],
                                id=f['id'], license=f.get('license'), weights=f.get('weights'), styles=f.get('styles'),
                                exact=False, close='same name without "Variable"/"Web"'))
            elif loose(f['family']) in close:
                out.append(dict(source='Google Fonts' if f['type'] == 'google' else 'Fontsource', family=f['family'],
                                id=f['id'], license=f.get('license'), weights=f.get('weights'), styles=f.get('styles'),
                                exact=False))
    return out, None

def fontshare(name):
    try:
        cat = get('https://api.fontshare.com/v2/fonts?limit=500')['fonts']
    except Exception as e:
        return [], 'fontshare unreachable: %s' % e
    n = norm(name)
    out = []
    for f in cat:
        if norm(f['name']) == n or norm(f['slug']) == n or (loose(f['name']) == loose(name) and loose(name)):
            out.append(dict(source='Fontshare', family=f['name'], id=f['slug'], license=f.get('license_type'),
                            **({} if (norm(f['name']) == n or norm(f['slug']) == n) else {'close': 'same name without "Variable"/"Web"'}),
                            weights=sorted({s.get('weight', {}).get('weight') for s in f.get('styles', []) if isinstance(s.get('weight'), dict)} - {None}),
                            exact=(norm(f['name']) == n or norm(f['slug']) == n)))
    return out, None

LICENCES = {'OFL-1.1': 'SIL Open Font License (free for any use, including commercial; can\'t be sold on its own)',
            'Apache-2.0': 'Apache License 2.0 (free for any use)', 'UFL-1.0': 'Ubuntu Font Licence (free to use)',
            'itf_ffl': 'ITF Free Font License (free for personal and commercial use)'}

def download(m, dest):
    os.makedirs(dest, exist_ok=True)
    saved = []
    if m['source'] == 'Fontshare':
        z = zipfile.ZipFile(io.BytesIO(get('https://api.fontshare.com/v2/fonts/download/%s' % m['id'], binary=True)))
        for n in z.namelist():
            if re.search(r'\.(otf|ttf|woff2)$', n, re.I) and '__MACOSX' not in n:
                p = os.path.join(dest, os.path.basename(n)); open(p, 'wb').write(z.read(n)); saved.append(p)
    elif m['source'] == 'Google Fonts':
        gid = re.sub(r'[^a-z0-9]', '', m['family'].lower())
        for lic in ('ofl', 'apache', 'ufl'):
            try:
                files = get('https://api.github.com/repos/google/fonts/contents/%s/%s' % (lic, gid))
            except Exception as e:
                if '403' in str(e): print('GitHub rate limit hit; downloading from Fontsource instead')
                continue
            for f in files:
                if f['name'].endswith('.ttf') or f['name'] in ('OFL.txt', 'LICENSE.txt', 'UFL.txt'):
                    p = os.path.join(dest, f['name']); open(p, 'wb').write(get(f['download_url'], binary=True)); saved.append(p)
            for f in files:   # static/ folder holds one file per weight
                if f['type'] == 'dir' and f['name'] == 'static':
                    for g in get(f['url']):
                        if g['name'].endswith('.ttf'):
                            os.makedirs(os.path.join(dest, 'static'), exist_ok=True)
                            p = os.path.join(dest, 'static', g['name']); open(p, 'wb').write(get(g['download_url'], binary=True)); saved.append(p)
            break
    if not saved:   # Fontsource (also the fallback for Google when GitHub refuses): one file per weight and style
        info = get('https://api.fontsource.org/v1/fonts/%s' % m['id'])
        subset = 'latin' if 'latin' in info['subsets'] else info.get('defSubset') or info['subsets'][0]
        name = re.sub(r'[^A-Za-z0-9]', '', m['family'])
        for w, styles in sorted(info['variants'].items(), key=lambda kv: int(kv[0])):
            for st, subs in styles.items():
                urls = subs.get(subset, {}).get('url', {})
                for ext in ('ttf', 'woff2'):
                    if ext in urls:
                        p = os.path.join(dest, '%s-%s-%s.%s' % (name, w, st, ext))
                        open(p, 'wb').write(get(urls[ext], binary=True)); saved.append(p)
        if saved:
            print('Fontsource splits fonts by language; these are the %s files (%s). For the official file with every '
                  'language, try again later.' % (subset, 'English and most Western European text' if subset == 'latin' else subset))
    return saved

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('family'); ap.add_argument('--download')
    ap.add_argument('--accept-close', action='store_true', help='download a close-name match')
    a = ap.parse_args()
    res, notes = [], []
    for fn in (fontsource, fontshare):
        r, note = fn(a.family); res += r
        if note: notes.append(note)
    for m in res: m['licence_in_words'] = LICENCES.get(m.get('license'), m.get('license'))
    exact = [m for m in res if m['exact']]
    close = [m for m in res if not m['exact'] and m.get('close')]
    print(json.dumps(dict(query=a.family, free_matches=res, notes=notes), indent=1, ensure_ascii=False))
    if not exact and not (close and a.accept_close):
        if notes:
            print('\nCould not check: %s. Try again before deciding it is paid.' % '; '.join(notes)); sys.exit(4)
        if close:
            print('\nOnly a close name matched: %s. Compare it by eye with the site, then rerun with --accept-close.' %
                  ', '.join('%s (%s)' % (m['family'], m['source']) for m in close)); sys.exit(5)
        print('\nNo exact free match for "%s". %s' % (a.family,
              'Similar names above are different fonts unless they look identical.' if res else 'It is most likely a paid font.'))
        sys.exit(3)
    m = (exact or close)[0]
    print('\nFree: %s on %s. Licence: %s' % (m['family'], m['source'], m['licence_in_words']))
    if a.download:
        saved = download(m, a.download)
        print('Downloaded %d files into %s' % (len(saved), a.download))
        for p in saved: print('  "%s"' % p)

if __name__ == '__main__':
    main()
