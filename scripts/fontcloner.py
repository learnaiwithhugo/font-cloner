"""Run a font-cloner script with its own Python, on macOS, Windows or Linux:

  python3 fontcloner.py <script> [args...]        (Windows: py -3 fontcloner.py ...)

Installs everything on first use (install.py) if it isn't there yet."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOME_DIR = os.environ.get('FONT_CLONER_HOME') or os.path.join(os.path.expanduser('~'), '.font-cloner')
SCRIPTS = ['find_fonts', 'check_free', 'capture', 'trace', 'build', 'verify', 'blind_sheets', 'clone',
           'images_route', 'specimen', 'install_fonts', 'compare_fonts']


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in SCRIPTS:
        sys.exit('usage: fontcloner <%s> [args]' % '|'.join(SCRIPTS))
    if not os.path.exists(os.path.join(HOME_DIR, '.ready')):
        print('font-cloner is not installed yet (or the last install did not finish). Installing now; this takes '
              'a few minutes once.', file=sys.stderr, flush=True)
        if subprocess.run([sys.executable, os.path.join(HERE, 'install.py')]).returncode:
            sys.exit('install failed: run  python3 "%s"  and read its output' % os.path.join(HERE, 'install.py'))
    py = os.path.join(HOME_DIR, 'venv', 'Scripts', 'python.exe') if os.name == 'nt' else \
        os.path.join(HOME_DIR, 'venv', 'bin', 'python')
    env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')   # Windows consoles default to cp1252
    sys.exit(subprocess.run([py, os.path.join(HERE, sys.argv[1] + '.py')] + sys.argv[2:], env=env).returncode)


if __name__ == '__main__':
    main()
