#!/usr/bin/env bash
# Shortcut for:  python3 install.py   (the real installer works on macOS, Windows and Linux)
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for c in python3 python "py -3"; do
  if $c -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    exec $c "$DIR/install.py" "$@"
  fi
done
echo "MISSING: Python 3.9 or newer (python.org)" >&2; exit 1
