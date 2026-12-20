#!/bin/bash
# Install a trusted local Matty build in a Fedora targeted-policy desktop session.
set -euo pipefail
export PATH=/usr/bin:/usr/sbin
if ((EUID == 0)) || [[ $(getenforce) != Enforcing || $(id -Z) != *:unconfined_r:unconfined_t:* ]]; then
    echo "Run in an ordinary Fedora desktop account with enforcing targeted policy." >&2
    exit 1
fi
if grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status; then
    echo "This process cannot use sudo. Run this installer from a normal terminal." >&2
    exit 1
fi
root=$(cd "$(dirname "$0")/.." && pwd)
if (($# == 0)); then
    set -- "$root/../matty-plasma-0.10.0-1.fc45.noarch.rpm" "$root/../matty-plasma-selinux-0.10.0-1.fc45.noarch.rpm"
fi
if (($# != 2)); then
    echo "Usage: $0 [APP.rpm POLICY.rpm]" >&2
    exit 2
fi
app=$(realpath -e "$1")
policy=$(realpath -e "$2")
[[ $(rpm -qp --qf '%{NAME}' "$app") == matty-plasma ]]
[[ $(rpm -qp --qf '%{NAME}' "$policy") == matty-plasma-selinux ]]
[[ $(rpm -qp --qf '%{EVR}' "$app") == "$(rpm -qp --qf '%{EVR}' "$policy")" ]]
sudo /usr/bin/dnf install "$app" "$policy"
# Each user migrates their own three directories. Do not follow links or
# recurse into the home directory with elevated privileges.
for tree in "${XDG_CONFIG_HOME:-$HOME/.config}/matty-plasma" \
            "${XDG_CACHE_HOME:-$HOME/.cache}/matty-plasma" \
            "${XDG_CACHE_HOME:-$HOME/.cache}/ceo.villa.MattyPlasma"; do
    if [[ -d "$tree" && ! -L "$tree" ]]; then restorecon -R -x "$tree"; fi
done
/usr/bin/python3 -IB /usr/share/matty-plasma/tools/check_selinux.py --system
# Update a legacy Matty launcher only when it matches the previously shipped
# file byte for byte. Never overwrite an edited launcher or a symlink.
local_bin="$HOME/.local/bin/matty-plasma"
if [[ -f "$local_bin" && ! -L "$local_bin" ]]; then
    if [[ $(sha256sum < "$local_bin" | cut -d' ' -f1) == 64577a170578fec99ba9640f7422233968b5accc6f3d510f8394a6ed9a8f1701 ]]; then
        install -m755 "$root/matty-plasma" "$local_bin"
        restorecon "$local_bin"
    elif ! cmp -s "$root/matty-plasma" "$local_bin"; then
        echo "Custom launcher left in place. Start /usr/bin/matty-plasma for confinement." >&2
    fi
fi
platform=offscreen
if [[ -n ${WAYLAND_DISPLAY:-} ]]; then platform=wayland
elif [[ -n ${DISPLAY:-} ]]; then platform=xcb
fi
status=0
started=$(date +%s)
QT_QPA_PLATFORM=$platform /usr/bin/matty-plasma --self-test-selinux || status=$?
sleep 1
sudo /usr/bin/python3 -IB /usr/share/matty-plasma/tools/audit_matty.py --since "$started" || status=$?
exit "$status"
