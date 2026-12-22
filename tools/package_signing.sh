#!/bin/bash
# Make the OpenPGP package key, or sign a release and its DNF metadata with it.
# Runs on any Linux computer with Podman. Fedora's own RPM tools do the work in a
# container with no network, so the key cannot leave through it.
#
# This key is separate from Matty's two release keys. Never point KEYDIR at those.
set -euo pipefail
image=${MATTY_SIGNING_IMAGE:-localhost/matty-package-signing:45}
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
name="Matty Plasma packages"

die() { echo "$*" >&2; exit 1; }
usage() {
    cat >&2 <<EOF
Usage: $0 image
       $0 create-key KEYDIR
       $0 fingerprint KEYDIR
       $0 sign KEYDIR BASE_URL PACKAGES_URL OUTPUT APP.rpm POLICY.rpm

image        Build the container image. The only step that uses the network.
create-key   Make a new RSA 4096 signing key in KEYDIR, which must not exist.
fingerprint  Print the full fingerprint of the key in KEYDIR.
sign         Write the signed RPMs to OUTPUT/release and the metadata to OUTPUT/repo.
EOF
    exit 2
}

contained() {
    podman run --rm --network=none --security-opt label=disable --cap-drop=all \
        --read-only --tmpfs /tmp:mode=1777 --env GNUPGHOME=/tmp/gnupg "$@"
}

# The key folder is mounted read-only and used from a copy in memory.
load='install -d -m700 /tmp/gnupg; gpg --batch --quiet --import /key/secret.asc;'
print='gpg --batch --with-colons --list-secret-keys | awk -F: "\$1 == \"fpr\" {print \$10; exit}"'

[[ $# -ge 1 ]] || usage
command -v podman >/dev/null || die "Podman is required."
action=$1
shift
case $action in
image)
    [[ $# -eq 0 ]] || usage
    podman build --pull --tag "$image" - < "$root/tools/package_signing.Containerfile"
    ;;
create-key)
    [[ $# -eq 1 ]] || usage
    [[ ! -e $1 && ! -L $1 ]] || die "Refusing to touch $1, which already exists."
    umask 077
    mkdir -- "$1"
    keydir=$(realpath -e -- "$1")
    contained --volume "$keydir:/key" "$image" bash -euo pipefail -c '
        umask 077
        install -d -m700 /tmp/gnupg
        gpg --batch --quiet --passphrase "" --quick-generate-key "$1" rsa4096 sign never
        gpg --batch --armor --export-secret-keys > /key/secret.asc
        gpg --batch --armor --export > /key/RPM-GPG-KEY-matty-plasma
        cp /tmp/gnupg/openpgp-revocs.d/*.rev /key/revocation.asc
        '"$print" bash "$name"
    ;;
fingerprint)
    [[ $# -eq 1 && -f $1/secret.asc ]] || usage
    contained --volume "$(realpath -e -- "$1"):/key:ro" "$image" bash -euo pipefail -c "$load $print"
    ;;
sign)
    [[ $# -eq 6 && -f $1/secret.asc ]] || usage
    keydir=$(realpath -e -- "$1") base=$2 packages=$3 output=$4
    [[ ! -e $output && ! -L $output ]] || die "Choose a new output directory."
    for file in "$5" "$6"; do
        [[ -f $file && ! -L $file ]] || die "Supply two regular Matty RPM files without links."
    done
    app=$(realpath -e -- "$5") policy=$(realpath -e -- "$6")
    parent=$(realpath -e -- "$(dirname -- "$output")")
    contained --volume "$keydir:/key:ro" --volume "$root/tools:/tools:ro" --volume "$parent:/out" \
        --volume "$app:/in/app.rpm:ro" --volume "$policy:/in/policy.rpm:ro" \
        "$image" bash -euo pipefail -c "$load"'
        fingerprint=$('"$print"')
        python3 -IB /tools/build_rpm_repo.py --base-url "$1" --packages-url "$2" \
            --fingerprint "$fingerprint" --output "/out/$3" /in/app.rpm /in/policy.rpm
        ' bash "$base" "$packages" "$(basename -- "$output")"
    ;;
*) usage ;;
esac
