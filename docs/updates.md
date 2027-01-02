# Signed updates for Fedora 45

- **Address**: `https://vvilla-01.github.io/matty-plasma/fedora/45/`
- **Package key fingerprint**: `7F96 C49C 626B 6FCC 1234 F701 B655 C338 EB18 A410`
- The same public key is in the source tree as [signing/RPM-GPG-KEY-matty-plasma](../signing/RPM-GPG-KEY-matty-plasma).

Signed packages start with release 0.38.0.

Matty Plasma updates through DNF, like the rest of Fedora. Discover, `dnf upgrade` and Qubes Update all pick up new releases from the same repository. The app itself never downloads or installs anything.

Three signatures are involved. DNF checks the first two on every update.

| Signed | Key | Checked by |
| --- | --- | --- |
| Repository metadata, which lists each package with its SHA-256 | Package key | DNF, Discover, Qubes Update |
| Each RPM | Package key | DNF and RPM |
| The list of app files inside the RPM | [Both Matty release keys](verification.md) | Matty and the plugin |

The package key is an OpenPGP key used only for this. It is not one of the two Matty release keys. Someone who took over the website or the release downloads could not make DNF accept a package without it.

## Set up a Fedora desktop once

Compare the fingerprint that `gpg` prints with the one above before you continue. Compare it with a second source as well if you can, because a key and a fingerprint from one website only prove that they belong together.

```sh
BASE=https://vvilla-01.github.io/matty-plasma/fedora/45/
key=RPM-GPG-KEY-matty-plasma
sudo curl --proto '=https' --fail --silent --show-error --output "/etc/pki/rpm-gpg/$key" "$BASE$key"
gpg --show-keys --with-fingerprint "/etc/pki/rpm-gpg/$key"
sudo dnf config-manager addrepo --from-repofile="${BASE}matty-plasma.repo"
sudo dnf install matty-plasma matty-plasma-selinux
```

DNF shows the fingerprint again and asks before it trusts the key, once for the metadata and once for the packages. If the fingerprint is wrong, answer no and delete both files. After that, updates arrive with the ordinary Fedora ones. If you installed Matty by hand before, the same commands move you to the repository. Quit Matty, including the tray, after an update and start it again.

The key is read from `/etc/pki/rpm-gpg` on your computer and never from the website. If the website ever offers another key, updates from it are refused, including in Discover and with `dnf -y`. If the website cannot be reached, DNF prints a warning and your other updates continue.

## Set up a Qubes template once

Use a dedicated Fedora 45 template for software from a third party. Run these steps in the template. Keep its networking setting at None. DNF uses the Qubes updates proxy automatically. The three bootstrap downloads below explicitly use the same proxy at `127.0.0.1:8082`. See [Qubes software installation and UpdatesProxy](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-install-software.html#updates-proxy).

The address and the full fingerprint are at the top of this page. Confirm the fingerprint through an independent trusted channel. A key, fingerprint and download link taken together from a single website cannot establish trust. The RPM key is trusted system-wide in this template. The repository's package filter limits what DNF selects from this source, but the packages can run installation scripts as root.

Use Bash with `curl`, `gpg` and `gpgv` available. Set `BASE` to the address, including its final slash. Set `FPR` to the confirmed fingerprint in uppercase hexadecimal without spaces. Stop if the certificate or repository checks fail.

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

Check the full fingerprint again at the DNF prompt. Accept only the verified key. DNF keeps a separate keyring for each repository's metadata, so a second import after `rpmkeys` is expected. If a cache reset causes another prompt, repeat the fingerprint check. Leave `gpgcheck=1` and `repo_gpgcheck=1` enabled. The installed configuration reads its key from the local file and accepts only `matty-plasma` and `matty-plasma-selinux`. See the [DNF5 configuration reference](https://dnf5.readthedocs.io/en/latest/dnf5.conf.5.html#repo-gpgcheck).

Shut down the template, then restart its running app qubes. Launch Matty and sign in inside the intended app qube. See [Qubes defaults and isolation](qubes.md) and [SELinux verification](selinux.md).

## Future updates

In **Qubes Tools → Qubes Update**, select the template and apply available updates. A template with no online child qubes may need a manual check. Save your work, shut down the updated template and restart its running app qubes if the updater has not already done so. Use the Qubes updater for upgrades. The DNF commands above are for first installation. See [the Qubes update guide](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-update.html).

If an update fails, check the template's updates proxy, the release URL, key validity and package versions. Stop on any unexpected key change or signature error. Confirm a replacement fingerprint independently before replacing a key.

## Go back to an older version

Matty leaves settings that an older version does not know out of its settings file for as long as they have their first value. Two choices of 0.45.0 can't be left out: **Open YouTube in** when it names an app, and **Open other video links directly in OpenTubeX** when it is off. 0.44.0 then can't read the file, starts without your servers, and replaces the file at the next change.

Before you install 0.44.0, open **Settings → Voice and video**, set the first to **Automatic** or **Browser** and turn the second on. Then quit Matty, including the tray. If you are there already, quit Matty before you change anything, remove the entries `youTubeApp` and `useOpenTubeX` from `~/.config/matty-plasma/settings.json` and start it again.

After 0.45.0 the same goes for **Also notify for every message in unmuted channels** under **Settings → Notifications**. Turn it off before you go back to 0.45.0 or older. Its entry is `notifyAll`.

After 0.46.0 it also goes for the [chat of a stream](guide.md#chat-with-a-stream), if you hid it with its ×. 0.46.0 itself reads the file as it is, and nothing has to be changed before you go back to it. Only quit Matty first, including the tray, or the newer one keeps running. Before you go back to 0.45.0 or older, make the window at least 1080 pixels wide, play a live stream that has a chat and press the chat button below the picture. Or quit Matty, including the tray, keep a copy of `~/.config/matty-plasma/settings.json`, and remove the entry `streamChat` from it together with the comma at the end of the line before, if the entry is the last one.

Versions after 0.45.0 use the rest of the file when a newer version has added something to it, and leave the addition in the file. When they do not accept the value of a setting they know, its default applies and Matty says which one it is. **Reconnect to signed-in servers on startup** is then off as well, until you turn it on again under **Settings → Sessions and storage**. Before they write over a file with such a value, or over one they cannot read at all, they keep it beside the new one as `settings.json.bad`.

## Make the package key

This was done on 2026-12-22 and is only repeated to replace a lost or exposed key. It runs on the computer that signs releases. `tools/package_signing.sh` needs only Podman there. It runs Fedora's RPM tools in a container that has no network while it holds the key.

```bash
tools/package_signing.sh image
tools/package_signing.sh create-key ~/.local/share/matty-package-signing
```

The new directory holds `secret.asc`, `revocation.asc` and the public `RPM-GPG-KEY-matty-plasma`. The key is RSA 4096, does not expire and has no passphrase, so only the directory permissions and any disk encryption protect it. Keep an offline backup. Without the key, every user has to repeat the setup with a new one. Never copy the directory into a checkout, a chat or a build machine.

## Sign and publish a release

Build and review the [matching RPM pair](development.md#build-the-local-rpm) with the [release signatures inside](verification.md#release-signing-handoff). Copy both RPMs to the signing computer and compare their SHA-256 with the reviewed build. The package signature only changes the RPM header, so the signed app files stay the same. For release 0.47.0 run the following from the source tree.

```bash
base=https://vvilla-01.github.io/matty-plasma/fedora/45/
tools/package_signing.sh sign ~/.local/share/matty-package-signing "$base" \
    https://github.com/vvilla-01/matty-plasma/releases/download/v0.47.0/ ../signed-0.47.0 \
    ../matty-plasma-0.47.0-1.fc45.noarch.rpm \
    ../matty-plasma-selinux-0.47.0-1.fc45.noarch.rpm
```

It checks the RPM headers, versions and digests, signs copies, verifies them against the exported key in a temporary RPM database, then writes and signs the metadata. The result has two parts and nothing is uploaded.

1. `release/` holds the signed RPMs and `SHA256SUMS`. Attach all three to the GitHub release `v0.47.0` and publish it **first**.
2. `repo/` holds the metadata, the public key and `matty-plasma.repo`. It replaces `fedora/45/` on the `gh-pages` branch. It points at the release from step 1, so the branch never carries the RPMs.

Upload the files unchanged. Afterwards check the new release from a disposable Fedora 45 system, both as an update and as a first installation. Never replace the RPMs of a published release, because the metadata carries their checksums. Raise the version or the RPM release instead, and keep the same address and key.

`python3 -m unittest tests.test_rpm_repo` builds a small repository with a throwaway key. It needs `rpm-build`, `rpm-sign`, `createrepo_c`, `gnupg2`, `gnupg2-verify` and `zstd`, and skips the signing tests without them.
