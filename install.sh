#!/usr/bin/env bash
# MONSTRONION HOST installer - by Monsif Hmouri
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${PREFIX:-}" == *com.termux* ]]; then
    APP="$PREFIX/share/monstronion-host"; BIN="$PREFIX/bin"
elif [[ $EUID -eq 0 ]]; then
    APP="/opt/monstronion-host"; BIN="/usr/local/bin"
else
    APP="$HOME/.local/share/monstronion-host"; BIN="$HOME/.local/bin"
fi

command -v python3 >/dev/null || { echo "[x] python3 is required."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "[x] Python 3.8+ is required."; exit 1; }

if [[ "$SRC" != "$APP" ]]; then
    rm -rf "$APP"
    mkdir -p "$APP"
    cp -R "$SRC/monstronion" "$SRC/bin" "$SRC/docs" "$APP/"
    cp "$SRC/LICENSE" "$SRC/uninstall.sh" "$APP/"
fi
chmod +x "$APP/bin/monstronion"
mkdir -p "$BIN"
ln -sf "$APP/bin/monstronion" "$BIN/monstronion"

echo "[+] Installed: $BIN/monstronion"
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) echo "[!] Add to your PATH:  export PATH=\"$BIN:\$PATH\"" ;;
esac
echo "[*] Next:  monstronion install   then   monstronion"
echo "[*] Help:  monstronion docs"
