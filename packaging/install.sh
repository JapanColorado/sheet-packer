#!/bin/sh
# Install the Sheet Packer launcher for the current user, so the app shows up
# in the app menu and under "Open With". Run it again if this folder moves.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
pixi=$(command -v pixi) || { echo "pixi was not found on PATH" >&2; exit 1; }
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

# pixi's environment has its own path baked in, and Qt won't start from a moved one.
qt_conf="$root/.pixi/envs/default/bin/qt6.conf"
if [ -f "$qt_conf" ] && ! grep -qxF "Prefix = $root/.pixi/envs/default" "$qt_conf"; then
    echo "This folder has moved: rebuilding its pixi environment"
    "$pixi" clean --manifest-path "$root/pixi.toml"
fi
"$pixi" install --locked --manifest-path "$root/pixi.toml"

mkdir -p "$apps"
cat > "$apps/sheet-packer.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Sheet Packer
Comment=Fit selected parts of documents onto as few printed sheets as possible
Exec="$pixi" run --manifest-path "$root/pixi.toml" sheet-packer %F
Icon=$root/assets/sheet-packer.svg
Terminal=false
Categories=Utility;
MimeType=application/pdf;image/png;image/jpeg;image/webp;image/gif;image/bmp;image/tiff;text/plain;
StartupWMClass=sheet-packer
DESKTOP
update-desktop-database "$apps" 2>/dev/null || true
echo "Installed $apps/sheet-packer.desktop"
