# Signed updates for Fedora 45

Matty Plasma has no DNF repository or OpenPGP package key yet. The app files in a [release](https://github.com/vvilla-01/matty-plasma/releases) are [signed with the Matty release keys](verification.md), but the RPMs around them are not. To update, download the new pair and install it over the old one. Use [the local installation procedure](selinux.md) until a release maintainer announces both a repository and its independently verifiable key fingerprint. DNF handles updates outside the desktop client.

## Set up a Fedora template once

Use a dedicated Fedora 45 template for software from a third party. Run these steps in the template. Keep its networking setting at None. DNF uses the Qubes updates proxy automatically. The three bootstrap downloads below explicitly use the same proxy at `127.0.0.1:8082`. See [Qubes software installation and UpdatesProxy](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-install-software.html#updates-proxy).

Get the HTTPS directory URL and the full primary OpenPGP fingerprint from the release maintainer. Confirm the fingerprint through an independent trusted channel. A key, fingerprint and download link taken together from a single website cannot establish trust. The RPM key is trusted system-wide in this template. The repository's package filter limits what DNF selects from this source, but the packages can run installation scripts as root.

Use Bash with `curl`, `gpg` and `gpgv` available. Set `BASE` to the announced HTTPS directory including its final slash. Set `FPR` to the confirmed fingerprint in uppercase hexadecimal without spaces. Stop if the certificate or repository checks fail.

```bash
(
set -euo pipefail
: "${BASE:?Set the release URL}" "${FPR:?Set the independently verified fingerprint}"
[[ $BASE == https://*/ && $FPR =~ ^[0-9A-F]{40}([0-9A-F]{24})?$ ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
export GNUPGHOME="$tmp"
key=RPM-GPG-KEY-matty-plasma
for file in "$key" matty-plasma.repo matty-plasma.repo.asc; do
    curl -q --proxy http://127.0.0.1:8082 --noproxy '' --proto '=https' \
        --fail --silent --show-error --output "$file" "$BASE$file"
done
actual=$(gpg --no-options --batch --with-colons --show-keys "$key" |
    awk -F: '$1=="pub" {if ($2 ~ /^[red]$/) exit 1; primary=1}
             $1=="fpr" && primary {print $10; primary=0}')
[[ $actual == "$FPR" ]] || { echo "Unexpected release key" >&2; exit 1; }
gpg --no-options --batch --dearmor --output release.gpg "$key"
signer=$(gpgv --keyring "$tmp/release.gpg" --status-fd 1 matty-plasma.repo.asc matty-plasma.repo |
    awk '$2=="VALIDSIG" {print $NF}')
[[ $signer == "$FPR" ]] || { echo "Unexpected signer" >&2; exit 1; }
grep -Fx "baseurl=$BASE" matty-plasma.repo
sudo install -D -m 0644 "$key" "/etc/pki/rpm-gpg/$key"
sudo install -D -m 0644 matty-plasma.repo /etc/yum.repos.d/matty-plasma.repo
sudo rpmkeys --import "/etc/pki/rpm-gpg/$key"
sudo dnf5 --refresh --repo=matty-plasma makecache
sudo dnf5 install matty-plasma matty-plasma-selinux
)
```

Check the full fingerprint again at the DNF prompt. Accept only the verified key. DNF keeps a separate keyring for each repository's metadata, so a second import after `rpmkeys` is expected. If a cache reset causes another prompt, repeat the fingerprint check. Leave `pkg_gpgcheck=1` and `repo_gpgcheck=1` enabled. The installed configuration reads its key from the local file and accepts only `matty-plasma` and `matty-plasma-selinux`. See the [DNF5 configuration reference](https://dnf5.readthedocs.io/en/latest/dnf5.conf.5.html#repo-gpgcheck).

Shut down the template, then restart its running app qubes. Launch Matty and sign in inside the intended app qube. See [Qubes defaults and isolation](qubes.md) and [SELinux verification](selinux.md).

## Future updates

In **Qubes Tools → Qubes Update**, select the template and apply available updates. A template with no online child qubes may need a manual check. Save your work, shut down the updated template and restart its running app qubes if the updater has not already done so. Use the Qubes updater for upgrades. The DNF commands above are for first installation. See [the Qubes update guide](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-update.html).

If an update fails, check the template's updates proxy, the release URL, key validity and package versions. Stop on any unexpected key change or signature error. Confirm a replacement fingerprint independently before replacing a key. On an ordinary Fedora 45 desktop, omit the proxy options from the bootstrap downloads and use the normal Fedora updater.

## Stage a release

Use a trusted Fedora 45 signing environment with `rpm-sign`, `createrepo_c`, `gnupg2` and `gnupg2-verify`. Build and review the [matching RPM pair](development.md#build-the-local-rpm). Use a dedicated release certificate with a protected signing key. Keep secret material outside the checkout and publication directory. Set `GNUPGHOME` if using a separate signing keyring. Set `BASE` and `FPR` as above. From the source tree, with the two unsigned RPMs in the parent directory, run the following for release 0.37.0-1.

```bash
python3 -IB tools/build_rpm_repo.py --base-url "$BASE" --fingerprint "$FPR" \
    --output ../repo-0.37.0-1 \
    ../matty-plasma-0.37.0-1.fc45.noarch.rpm \
    ../matty-plasma-selinux-0.37.0-1.fc45.noarch.rpm
```

The builder requires a new output directory under an existing trusted parent. It checks the RPM headers, versions and digests, signs copies, verifies both against the exported certificate in a temporary RPM database, then generates and signs the metadata and the repository configuration. The result includes a public key, `matty-plasma.repo` and its detached signature, two signed RPMs, and `repodata/` with `repomd.xml.asc`. No upload takes place.

When public distribution is ready and authorized, serve only the staged contents at the exact HTTPS base. Keep signing keys and unsigned builds out of it. Verify that HTTPS serves the files unchanged and test the install and upgrade in a disposable template before announcing the channel. Distribute the primary fingerprint independently. For subsequent releases increase the RPM version or release, keep the same URL and key, and publish the complete new set together.
