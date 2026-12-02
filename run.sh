#!/usr/bin/env bash

set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
PY=venv/bin/python; [ -x "$PY" ] || PY=python/bin/python
[ -x "$PY" ] || { echo "run ./install.sh first" >&2; exit 1; }
[ -d tools ] && export PATH="$PWD/tools:$PATH"
ARGS=()
for a in "$@"; do case "$a" in
    --no-auto-install) CIM_NO_AUTO_INSTALL=1 ;;
    *) ARGS+=("$a") ;;
esac; done
export PYTHON_JIT="${PYTHON_JIT:-1}"
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-4}"
# Settings > General > Restart server: the server exits 75 and starts again here
export CIM_RESTARTABLE=1
while :; do
    # same order as run.bat and the desktop app (desktop/server.py launch_steps)
    if [ -z "${CIM_NO_AUTO_INSTALL:-}" ]; then
        echo "==> checking module deps"
        "$PY" module_deps.py || echo "warn: module dep check failed; starting anyway" >&2
    fi
    "$PY" native_build.py --check
    rc=0
    "$PY" manager.py ${ARGS[@]+"${ARGS[@]}"} || rc=$?
    [ "$rc" -eq 75 ] || exit "$rc"
    echo "==> restarting"
done