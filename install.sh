#!/bin/bash
# Fedora installs under /usr from the RPM. A user install uses $HOME/.local.
set -euo pipefail
cd "$(dirname "$0")"
prefix=${PREFIX:-"$HOME/.local"}
dest=${DESTDIR:-}$prefix
app=ceo.villa.MattyPlasma
dir="$dest/share/matty-plasma"
install -d "$dir/matty"
cp -R matty/. "$dir/matty/"
find "$dir/matty" -type d -name __pycache__ -prune -exec rm -r -- {} +
install -Dm755 matty-plasma "$dest/bin/matty-plasma"
install -Dm644 matty/matty.svg "$dest/share/icons/hicolor/scalable/apps/$app.svg"
install -Dm644 "data/$app.desktop" "$dest/share/applications/$app.desktop"
for file in data/icons/*.png; do
    size=$(basename "$file" .png)
    install -Dm644 "$file" "$dest/share/icons/hicolor/${size}x${size}/apps/$app.png"
done
install -Dm644 "data/$app.metainfo.xml" "$dest/share/metainfo/$app.metainfo.xml"
install -Dm644 data/matty-plasma.notifyrc "$dest/share/knotifications6/matty-plasma.notifyrc"
if [ "$prefix" != /usr ] && [ -z "${DESTDIR:-}" ]; then
    sed -i "s|^Exec=matty-plasma|Exec=\"$prefix/bin/matty-plasma\"|" "$dest/share/applications/$app.desktop"
    touch "$dest/share/icons/hicolor"
    if command -v kbuildsycoca6 >/dev/null && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
        kbuildsycoca6 --noincremental >/dev/null 2>&1 || echo "Refresh the KDE application cache after login." >&2
    fi
    update-desktop-database "$dest/share/applications" 2>/dev/null || true
fi
printf 'Installed %s/bin/matty-plasma\n' "$dest"
