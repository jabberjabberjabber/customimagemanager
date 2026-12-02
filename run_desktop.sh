#!/usr/bin/env bash
# Start the desktop app. It connects to the server at --url (default: the last one,
# else http://127.0.0.1:8000) and, when none is running on this machine, starts one
# on 127.0.0.1 and stops it again when the window closes (--keep-server keeps it).
# --no-local only connects. Other arguments: python -m desktop --help.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
PY=venv/bin/python
[ -x "$PY" ] || PY=python/bin/python     # a portable release
[ -x "$PY" ] || PY=python3
[ -d tools ] && export PATH="$PWD/tools:$PATH"
"$PY" -c "import dearpygui" 2>/dev/null || {
    echo "==> installing the desktop app's deps (requirements-desktop.txt)"
    "$PY" -m pip install -r requirements-desktop.txt
}
exec "$PY" -m desktop "$@"