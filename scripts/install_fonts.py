"""Open (or install) finished fonts on this computer.

  fontcloner install_fonts <fonts-folder or font files...> [--install]

macOS: opens each .otf in Font Book (click Install). Windows: opens each .otf in the font viewer (click Install).
Linux: --install copies them to ~/.local/share/fonts and refreshes the font cache; without it, just lists them.
Only .otf files are opened (one per style); .ttf is used if a style has no .otf."""
import argparse, glob, os, platform, shutil, subprocess, sys


def pick(paths):
    files = []
    for p in paths:
        files += sorted(glob.glob(os.path.join(p, '*'))) if os.path.isdir(p) else [p]
    by_stem = {}
    for f in files:
        stem, ext = os.path.splitext(f)
        if ext.lower() in ('.otf', '.ttf') and (stem not in by_stem or ext.lower() == '.otf'):
            by_stem[stem] = f
    return list(by_stem.values())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('paths', nargs='+'); ap.add_argument('--install', action='store_true')
    a = ap.parse_args()
    fonts = pick(a.paths)
    if not fonts:
        sys.exit('no .otf or .ttf files found')
    system = platform.system()
    for f in fonts:
        if system == 'Darwin':
            subprocess.run(['open', f])
        elif system == 'Windows':
            os.startfile(f)                                         # noqa: the Windows font viewer, with Install
        elif a.install:
            dest = os.path.join(os.path.expanduser('~'), '.local', 'share', 'fonts')
            os.makedirs(dest, exist_ok=True); shutil.copy2(f, dest)
        print(f)
    if system == 'Linux':
        if a.install:
            subprocess.run(['fc-cache', '-f'], capture_output=True)
            print('installed to ~/.local/share/fonts')
        else:
            print('run again with --install to install them')
    else:
        print('opened %d font file(s): click Install in each window' % len(fonts))


if __name__ == '__main__':
    main()
