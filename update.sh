#!/usr/bin/env bash
# git pull, then re-install the python deps for the mode you installed with.
# Never touches system packages (no sudo): that's install.sh's first-run job.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
PY=venv/bin/python; [ -x "$PY" ] || PY=python/bin/python; [ -x "$PY" ] || PY=python3
if [ ! -d .git ] && [ -d python ]; then
    # a portable release: the newest release's archive unpacked over this folder
    # (media, data, models and settings kept), then its new Python swapped in
    python/bin/python portable.py update
    if [ -d python.new ]; then rm -rf python && mv python.new python; fi
    echo "==> restart: ./run.sh (enabled modules reinstall their deps on start)"
    exit 0
fi
git pull --ff-only
# a compiled module older than its pulled source is dropped; install.sh
# rebuilds those alone (the rest stay compiled: no full rebuild per update)
$PY native_build.py --check
MODE=$($PY -c "import json;print(json.load(open('app_config.json')).get('install',{}).get('mode','cpu'))" 2>/dev/null || echo cpu)
bash ./install.sh "$MODE" --no-system
echo "==> restart: ./run.sh"