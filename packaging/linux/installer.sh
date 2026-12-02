#!/bin/sh
# Custom Image Manager - installer for Linux (the portable build plus this script).
#
#   sh CustomImageManager-v<version>-linux-<arch>.run                 # asks how it should start
#   sh CustomImageManager-...run --yes --mode service                 # no questions
#   sudo sh CustomImageManager-...run                                 # for everyone, in /opt
#   ~/.local/share/customimagemanager/uninstall.sh [--purge]          # remove (--purge: your library too)
#
# Installs into a folder of its own (writable by you: modules install their deps there):
#   as you:   ~/.local/share/customimagemanager, `customimagemanager` in ~/.local/bin,
#             an app-menu entry in ~/.local/share/applications
#   as root:  /opt/customimagemanager owned by the account that ran sudo,
#             /usr/local/bin/customimagemanager, /usr/share/applications
# then sets up how it starts (service.py install --mode ...):
#   none      when you open it from the app menu or run `customimagemanager`
#   logon     when you sign in (systemd user unit; XDG autostart without systemd)
#   startup   at boot, from your crontab (@reboot)
#   service   at boot as a service that restarts on failure (systemd; as root a system
#             unit running as you, else a user unit with lingering on)
# Running it again over an install updates it: your library, settings and start mode stay.
#
# Options: --prefix DIR  --mode none|logon|startup|service  --port N  --yes  --help
set -eu

MODE=""; PREFIX=""; PORT=""; YES=0
while [ $# -gt 0 ]; do
    case "$1" in
        --prefix) PREFIX="$2"; shift 2 ;;
        --prefix=*) PREFIX="${1#*=}"; shift ;;
        --mode) MODE="$2"; shift 2 ;;
        --mode=*) MODE="${1#*=}"; shift ;;
        --port) PORT="$2"; shift 2 ;;
        --port=*) PORT="${1#*=}"; shift ;;
        --yes|-y) YES=1; shift ;;
        --help|-h) sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1 (--help)" >&2; exit 2 ;;
    esac
done
case "$MODE" in ""|none|logon|startup|service) ;; *) echo "--mode: none, logon, startup or service" >&2; exit 2 ;; esac

if [ "$(id -u)" = 0 ]; then
    OWNER="${SUDO_USER:-root}"
    : "${PREFIX:=/opt/customimagemanager}"
    BIN=/usr/local/bin; APPS=/usr/share/applications; ICONS=/usr/share/icons/hicolor/256x256/apps
else
    OWNER="$(id -un)"
    : "${PREFIX:=$HOME/.local/share/customimagemanager}"
    BIN="$HOME/.local/bin"; APPS="$HOME/.local/share/applications"; ICONS="$HOME/.local/share/icons/hicolor/256x256/apps"
fi
# where the command / menu entry / icon go (the tests point these at a temp folder)
BIN="${CIM_INSTALL_BIN:-$BIN}"; APPS="${CIM_INSTALL_APPS:-$APPS}"; ICONS="${CIM_INSTALL_ICONS:-$ICONS}"
OWNER_HOME="$(getent passwd "$OWNER" 2>/dev/null | cut -d: -f6)"; : "${OWNER_HOME:=$HOME}"

# as the owner (root installing for its sudo user): their crontab / user units, not root's
as_owner() {
    if [ "$(id -u)" = 0 ] && [ "$OWNER" != root ]; then
        uid="$(id -u "$OWNER")"
        if command -v runuser >/dev/null 2>&1; then
            runuser -u "$OWNER" -- env HOME="$OWNER_HOME" XDG_RUNTIME_DIR="/run/user/$uid" "$@"
        else
            sudo -u "$OWNER" env HOME="$OWNER_HOME" XDG_RUNTIME_DIR="/run/user/$uid" "$@"
        fi
    else
        "$@"
    fi
}

UPDATE=0; [ -f "$PREFIX/service.py" ] && UPDATE=1
PY="$PREFIX/python/bin/python3"

if [ -z "$MODE" ]; then
    if [ "$UPDATE" = 1 ]; then
        MODE="$(sed -n 's/.*"mode": *"\([a-z]*\)".*/\1/p' "$PREFIX/data/service.json" 2>/dev/null | head -1)"
    fi
    if [ -z "$MODE" ] && [ "$YES" = 0 ] && [ -t 0 ]; then
        echo "Custom Image Manager will be installed in $PREFIX"
        echo "When should it run?"
        echo "  1) only when I open it (app menu / customimagemanager)"
        echo "  2) when I sign in"
        echo "  3) when the computer starts (crontab @reboot)"
        echo "  4) as a service: at boot, restarted if it stops"
        printf "choice [1]: "; read -r c || c=1
        case "$c" in 2) MODE=logon ;; 3) MODE=startup ;; 4) MODE=service ;; *) MODE=none ;; esac
    fi
    : "${MODE:=none}"
fi
[ -n "$PORT" ] || PORT="$(sed -n 's/.*"port": *\([0-9]*\).*/\1/p' "$PREFIX/data/service.json" 2>/dev/null | head -1)"
: "${PORT:=8000}"

echo "==> unpacking"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
LINE="$(awk '/^__PAYLOAD_BELOW__$/ { print NR + 1; exit 0 }' "$0")"
tail -n +"$LINE" "$0" | tar -xzf - -C "$TMP"
SRC="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
[ -f "$SRC/service.py" ] || { echo "the installer is damaged (no service.py in it)" >&2; exit 1; }

if [ "$UPDATE" = 1 ]; then
    echo "==> updating $PREFIX (your library and settings stay)"
    # undo the old start mode as whoever set it up (a system unit: root)
    if grep -q '"scope": *"system"' "$PREFIX/data/service.json" 2>/dev/null; then
        "$PY" "$PREFIX/service.py" remove >/dev/null 2>&1 || true
    else
        as_owner "$PY" "$PREFIX/service.py" remove >/dev/null 2>&1 || true
    fi
    rm -rf "$PREFIX/python"                # a clean Python; modules reinstall their deps on start
else
    echo "==> installing into $PREFIX"
fi
mkdir -p "$PREFIX"
cp -a "$SRC/." "$PREFIX/"
for d in media data logs models; do mkdir -p "$PREFIX/$d"; done
cat > "$PREFIX/.installed-by-installer" <<EOF
bin=$BIN/customimagemanager
apps=$APPS
icon=$ICONS/customimagemanager.png
owner=$OWNER
EOF

# the command, the app-menu entries and the uninstaller
mkdir -p "$BIN" "$APPS" "$ICONS"
cat > "$BIN/customimagemanager" <<EOF
#!/bin/sh
# Custom Image Manager: customimagemanager [launch|stop|status|run|install --mode M|remove]
[ \$# -eq 0 ] && set -- launch
exec "$PY" "$PREFIX/service.py" "\$@"
EOF
chmod 755 "$BIN/customimagemanager"
[ -f "$SRC/customimagemanager.png" ] && cp "$SRC/customimagemanager.png" "$ICONS/" || true
cat > "$APPS/customimagemanager.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Custom Image Manager
Comment=Your photo library, in the browser (starts the server if it isn't running)
Exec="$BIN/customimagemanager" launch
Icon=customimagemanager
Terminal=false
Categories=Graphics;Photography;
Actions=desktop;stop;

[Desktop Action desktop]
Name=Desktop app
Exec="$PY" -m desktop
Path=$PREFIX

[Desktop Action stop]
Name=Stop the server
Exec="$BIN/customimagemanager" stop
EOF
cat > "$PREFIX/uninstall.sh" <<EOF
#!/bin/sh
# Remove Custom Image Manager. Your library (media/), settings and data stay in
# $PREFIX unless you add --purge.
if grep -q '"scope": *"system"' "$PREFIX/data/service.json" 2>/dev/null && [ "\$(id -u)" != 0 ]; then
    echo "it runs as a system service: run this with sudo" >&2; exit 1
fi
"$PY" "$PREFIX/service.py" remove || true
rm -f "$BIN/customimagemanager" "$APPS/customimagemanager.desktop" "$ICONS/customimagemanager.png"
if [ "\${1:-}" = --purge ]; then
    rm -rf "$PREFIX"
    echo "removed $PREFIX"
else
    cd "$PREFIX" && for f in *; do
        case "\$f" in media|data|models|logs|imports|app_config.json|tiers_config.json) ;; *) rm -rf "\$f" ;; esac
    done
    rm -f "$PREFIX/.installed-by-installer"
    echo "removed; your library and settings are still in $PREFIX (uninstall.sh --purge removes them)"
fi
EOF
chmod 755 "$PREFIX/uninstall.sh"
[ "$(id -u)" = 0 ] && [ "$OWNER" != root ] && chown -R "$OWNER": "$PREFIX"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS" >/dev/null 2>&1 || true

echo "==> start mode: $MODE"
if [ "$MODE" = service ] && [ "$(id -u)" = 0 ]; then
    "$PY" "$PREFIX/service.py" install --mode service --port "$PORT"
else
    as_owner "$PY" "$PREFIX/service.py" install --mode "$MODE" --port "$PORT"
fi

case ":$PATH:" in *":$BIN:"*) ;; *) echo "note: $BIN is not on your PATH; the app menu entry works either way" ;; esac
echo
echo "Custom Image Manager is installed. Open it from your app menu, or run: customimagemanager"
echo "It is at http://localhost:$PORT once running. Uninstall: $PREFIX/uninstall.sh"
exit 0
__PAYLOAD_BELOW__
