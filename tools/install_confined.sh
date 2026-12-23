#!/bin/bash
# Install a trusted local Matty build in a Fedora targeted-policy desktop session.
set -euo pipefail
export PATH=/usr/bin:/usr/sbin
default_build=0.40.0-1.fc45

installer_error() {
    echo "$1" >&2
    exit 1
}

check_manifest_entry() {
    local file=$1 manifest=$2 name=${1##*/} entry digest
    # Never ask sha256sum to open other paths from a supplied manifest.
    entry=$(awk -v name="$name" '$2 == name || $2 == "*" name {print}' "$manifest")
    digest=$(sha256sum < "$file" | cut -d' ' -f1)
    [[ $entry == "$digest  $name" ]] || installer_error "Expected one matching SHA256SUMS entry for $name."
}

check_local_rpm() {
    local file=$1 package=$2 report part header evr timestamp signature
    local -x LC_ALL=C
    # Local development builds may be unsigned. Require verified strong
    # digests for both sections, and check any signature against the RPM keyring.
    report=$(rpmkeys --nosignature -Kv "$file") || installer_error "Invalid RPM for $package."
    for part in Header Payload; do
        grep -Eq "^ +$part SHA(256|384|512) digest: OK$" <<< "$report" ||
            installer_error "Missing valid $part digest for $package."
    done
    header=$(rpm -qp --qf '%{EVR} %{BUILDTIME} %|OPENPGP?{signed}:{unsigned}| %{NAME} %{ARCH} %{SOURCERPM} %{EPOCHNUM}' "$file") ||
        installer_error "Cannot read the RPM header for $package."
    read -r evr timestamp signature _ <<< "$header"
    [[ $evr =~ ^[0-9][A-Za-z0-9.~^+_]*-[0-9][A-Za-z0-9.~^+_]*$ && $timestamp =~ ^[0-9]+$ &&
       $header == "$evr $timestamp $signature $package noarch matty-plasma-$evr.src.rpm 0" ]] ||
        installer_error "Unexpected RPM name, architecture or source for $package."
    if [[ $signature == signed ]]; then
        rpmkeys -K "$file" >/dev/null || installer_error "Unverified signature for $package."
    elif [[ $signature != unsigned ]]; then
        installer_error "Unexpected signature metadata for $package."
    fi
    [[ -z $expected || $evr == "$expected" ]] || installer_error "Expected $package build $expected."
    printf '%s %s\n' "$evr" "$timestamp"
}

check_only=0
recording=
if [[ ${1:-} == --check-encoding ]]; then
    [[ -n ${2:-} ]] || installer_error "Specify a local recording after --check-encoding."
    recording=$2
    shift 2
fi
if [[ ${1:-} == --check-only ]]; then
    check_only=1
    shift
fi
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
expected=
if (($# == 0)); then
    expected=$default_build
    set -- "$root/../matty-plasma-$expected.noarch.rpm" "$root/../matty-plasma-selinux-$expected.noarch.rpm"
fi
if (($# != 2)); then
    echo "Usage: $0 [--check-encoding FILE] [--check-only] [APP.rpm POLICY.rpm]" >&2
    exit 2
fi
for file in "$@"; do
    [[ -f $file && ! -L $file ]] || installer_error "Supply two regular Matty RPM files without links."
done
app=$(realpath -e -- "$1")
policy=$(realpath -e -- "$2")
manifest="$root/../SHA256SUMS"
if [[ -n $expected && ( -e $manifest || -L $manifest ) ]]; then
    [[ -f $manifest && ! -L $manifest ]] || installer_error "SHA256SUMS must be a regular file."
    check_manifest_entry "$app" "$manifest"
    check_manifest_entry "$policy" "$manifest"
    echo "Both RPMs match SHA256SUMS."
fi
app_build=$(check_local_rpm "$app" matty-plasma)
policy_build=$(check_local_rpm "$policy" matty-plasma-selinux)
[[ $app_build == "$policy_build" ]] || installer_error "The RPMs must be from the same Matty build."
echo "Matty ${app_build%% *} RPM metadata and digests verified. Confirm the origin of unsigned builds separately."
if ((check_only)); then exit 0; fi
if ((EUID == 0)) || [[ $(getenforce) != Enforcing || $(id -Z) != *:unconfined_r:unconfined_t:* ]]; then
    installer_error "Run in an ordinary Fedora desktop account with enforcing targeted policy."
fi
if grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status; then
    installer_error "This process cannot use sudo. Run this installer from a normal terminal."
fi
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
if [[ -n $recording && $status == 0 ]]; then
    /usr/bin/matty-plasma --check-encoding "$recording" || status=$?
fi
sleep 1
sudo /usr/bin/python3 -IB /usr/share/matty-plasma/tools/audit_matty.py --since "$started" || status=$?
exit "$status"
