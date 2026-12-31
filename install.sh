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
for file in data/icons/*.png; do
    size=$(basename "$file" .png)
    install -Dm644 "$file" "$dest/share/icons/hicolor/${size}x${size}/apps/$app.png"
done
# A running Plasma shell can remember an earlier failed theme lookup. Point
# the launcher at the actual SVG while retaining the named icons for Qt.
# Use the runtime prefix here. DESTDIR is only the RPM staging directory.
install -d "$dest/share/applications" "$dest/share/kio/servicemenus"
python3 - "$prefix" "$app" "$dest/share/applications/$app.desktop" "$dest/share/applications/$app.Linked.desktop" "$dest/share/kio/servicemenus/matty-plasma-share.desktop" <<'PY'
import os
import sys
import tempfile
from pathlib import Path

prefix, name, target, linked, service = sys.argv[1:]
prefix = Path(prefix).absolute()
svg = prefix / "share/icons/hicolor/scalable/apps" / (name + ".svg")
def launcher(file):
    entry = Path("data", file).read_text(encoding="utf-8")
    return entry.replace("Icon=" + name + "\n", "Icon=" + str(svg).replace("\\", "\\\\") + "\n", 1)

entry = launcher(name + ".desktop")
back = launcher(name + ".Linked.desktop")
share = Path("data/matty-plasma-share.desktop").read_text(encoding="utf-8")
if prefix != Path("/usr"):
    executable = str(prefix / "bin/matty-plasma").replace("%", "%%")
    for special in ('\\', '"', '$', '`'):
        executable = executable.replace(special, '\\' + special)
    executable = executable.replace('\\', '\\\\')
    entry = entry.replace("Exec=matty-plasma", f'Exec="{executable}"')
    back = back.replace("Exec=matty-plasma", f'Exec="{executable}"')
    share = share.replace("Exec=matty-plasma", f'Exec="{executable}"')
for destination, text, mode in ((target, entry, 0o644), (linked, back, 0o644), (service, share, 0o644 if prefix == Path("/usr") else 0o755)):
    with tempfile.NamedTemporaryFile("w", dir=Path(destination).parent, delete=False, encoding="utf-8") as file:
        file.write(text)
        os.fchmod(file.fileno(), mode)
    os.replace(file.name, destination)
PY
install -Dm644 "data/$app.metainfo.xml" "$dest/share/metainfo/$app.metainfo.xml"
install -Dm644 data/matty-plasma.notifyrc "$dest/share/knotifications6/matty-plasma.notifyrc"
if [ "$prefix" != /usr ]; then
    install -Dm644 LICENSE "$dest/share/licenses/matty-plasma/LICENSE"
fi
if [ "$prefix" != /usr ] && [ -z "${DESTDIR:-}" ]; then
    touch "$dest/share/icons/hicolor"
    if command -v kbuildsycoca6 >/dev/null && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
        kbuildsycoca6 --noincremental >/dev/null 2>&1 || echo "Refresh the KDE application cache after login." >&2
    fi
    update-desktop-database "$dest/share/applications" 2>/dev/null || true
fi
printf 'Installed %s/bin/matty-plasma\n' "$dest"
