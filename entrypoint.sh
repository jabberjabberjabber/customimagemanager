#!/bin/sh
# Container entrypoint. The Android APK is baked into the image at
# static/app/cim-family.apk (served at /static/app/cim-family.apk); also drop
# a copy into the host-mounted data/ volume so it's reachable from the host
# without exec-ing into the container.
if [ -f /app/static/app/cim-family.apk ]; then
    mkdir -p /app/data && cp -f /app/static/app/cim-family.apk /app/data/cim-family.apk 2>/dev/null \
        && echo "Android app: /app/data/cim-family.apk (host: ./data/cim-family.apk) and http://<host>:8000/static/app/cim-family.apk"
else
    echo "Android app not built into this image (build with --build-arg BUILD_ANDROID=1)"
fi
export MALLOC_ARENA_MAX="${MALLOC_ARENA_MAX:-4}"
# as run.sh: install the pip deps of enabled modules (a module enabled in Settings ->
# Modules gets them on the next start; CIM_NO_AUTO_INSTALL=1 skips this), then drop
# stale compiled modules
if [ -z "${CIM_NO_AUTO_INSTALL:-}" ]; then
    echo "==> checking module deps"
    python module_deps.py || echo "warn: module dep check failed; starting anyway" >&2
fi
python native_build.py --check || echo "warn: native build check failed; starting anyway" >&2
exec python manager.py