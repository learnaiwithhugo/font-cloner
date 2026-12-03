"""font-cloner installer: one Python environment + a headless browser + potrace, kept outside the skill
folder so updates never wipe it. Works on macOS, Windows and Linux. Safe to run again (it only adds what's
missing).

  python3 install.py          (Windows: py -3 install.py)

Everything goes into ~/.font-cloner (change it with FONT_CLONER_HOME). Prints "font-cloner ready" at the end."""
import os, platform, shutil, subprocess, sys, urllib.request, zipfile

HOME_DIR = os.environ.get('FONT_CLONER_HOME') or os.path.join(os.path.expanduser('~'), '.font-cloner')
VENV = os.path.join(HOME_DIR, 'venv')
WIN = os.name == 'nt'
PACKAGES = ['fonttools', 'brotli', 'numpy', 'scipy', 'pillow', 'opencv-python-headless', 'scikit-image',
            'freetype-py', 'playwright', 'potracer', 'opentype-sanitizer']
POTRACE_WIN = 'https://potrace.sourceforge.net/download/1.16/potrace-1.16.win64.zip'


def venv_python():
    return os.path.join(VENV, 'Scripts', 'python.exe') if WIN else os.path.join(VENV, 'bin', 'python')


def run(cmd, quiet=True):
    print('  $ ' + ' '.join(cmd[1:] if cmd[0] == venv_python() else cmd), flush=True)
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL if quiet else None, stderr=subprocess.PIPE if quiet else None,
                       text=True)
    if r.returncode and quiet:
        print((r.stderr or '')[-1500:])
    return r.returncode


def potrace():
    """native potrace is about 50x faster than the pure-Python fallback (potracer, always installed)"""
    if shutil.which('potrace'):
        return 'potrace: native'
    local = os.path.join(HOME_DIR, 'potrace', 'potrace.exe' if WIN else 'potrace')
    if os.path.exists(local):
        return 'potrace: native (%s)' % local
    if WIN:
        try:
            z = os.path.join(HOME_DIR, 'potrace.zip')
            urllib.request.urlretrieve(POTRACE_WIN, z)
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.lower().endswith('potrace.exe'):
                        os.makedirs(os.path.dirname(local), exist_ok=True)
                        with open(local, 'wb') as fh:
                            fh.write(zf.read(n))
            os.remove(z)
            if os.path.exists(local):
                return 'potrace: native (downloaded from potrace.sourceforge.net)'
        except Exception as e:
            return 'potrace: python fallback (download failed: %s)' % e
        return 'potrace: python fallback'
    if platform.system() == 'Darwin' and shutil.which('brew'):
        if subprocess.run(['brew', 'install', 'potrace'], capture_output=True).returncode == 0:
            return 'potrace: native (installed with Homebrew)'
    hint = 'sudo apt install potrace' if platform.system() == 'Linux' else 'brew install potrace'
    return 'potrace: python fallback (slower; for speed run: %s)' % hint


def main():
    if sys.version_info < (3, 9):
        sys.exit('MISSING: Python 3.9 or newer (python.org)')
    os.makedirs(HOME_DIR, exist_ok=True)
    ready = os.path.join(HOME_DIR, '.ready')
    if os.path.exists(ready):
        os.remove(ready)
    print('Installing font-cloner into %s (a few minutes, once)' % HOME_DIR, flush=True)
    if not os.path.exists(venv_python()):
        if run([sys.executable, '-m', 'venv', VENV]):
            sys.exit('MISSING: could not create a Python environment. On Ubuntu/Debian: sudo apt install python3-venv')
    py = venv_python()
    run([py, '-m', 'pip', 'install', '-q', '--upgrade', 'pip'])
    if run([py, '-m', 'pip', 'install', '-q'] + PACKAGES):
        sys.exit('FAILED: the Python packages did not install (see the error above)')
    # headless browser for capturing fonts from websites
    if run([py, '-m', 'playwright', 'install', 'chromium']):
        sys.exit('MISSING: the headless browser did not install. Run:  "%s" -m playwright install chromium' % py)
    print(potrace(), flush=True)
    check = 'import fontTools, numpy, cv2, skimage, freetype, playwright, potrace, ots'
    if run([py, '-c', check]):
        sys.exit('FAILED: a package installed but will not load (see the error above)')
    # Linux servers often lack the browser's system libraries; a 2-second launch test catches it here, not mid-clone
    test = ('from playwright.sync_api import sync_playwright\n'
            'with sync_playwright() as p: p.chromium.launch(headless=True).close()')
    if run([py, '-c', test]):
        sys.exit('MISSING: the headless browser installed but will not start. On Linux run:  sudo "%s" -m playwright '
                 'install-deps chromium' % py)
    open(ready, 'w').close()
    print('font-cloner ready: %s' % VENV)


if __name__ == '__main__':
    main()
