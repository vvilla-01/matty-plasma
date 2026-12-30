# Matty verification

Open **Settings → Verification** or **Matty Plugin → Access → Verification**. On desktop, scroll to the bottom of Settings. On Bigscreen, choose Verification, press Right and use OK to check again. Back returns to the previous control.

| Indicator | What a verified result means |
| --- | --- |
| Matty Plasma | The installed app files, launcher and helpers match the manifest signed by both pinned Matty keys. |
| Matty Plugin | Both signatures on the manifest presented by this server pass. Its product, kind and version match the plugin announcement. A client cannot inspect which code the server is running. |
| Server session | The plugin reports a pass for this Mattermost session. A development exception gets its own label. |

The file check works offline, including inside a Qubes TemplateVM. Demo mode never contacts a server. An unsigned build has no release triplet. A missing signature in a triplet, an altered file or a mismatched release cannot earn a verified badge. Verification runs in the background. Server results stay in memory on the account that requested them.

## Enforcement

Plasma uses the plugin's `Matty/<version>` client identifier with an explicit Linux and KDE Plasma platform. A minimum version applies even with the app check off. In **Report only**, the plugin can report an unverified session and still grant access. In **Required**, the session needs a current `app.state = verified` response from the plugin. A refusal clears protected plugin data, pending updates and active plugin playback or voice. Ordinary Mattermost chat remains available. A failed plugin signature is an integrity warning, independent of the administrator's access policy.

### Proving this computer to a server

Matty Plugin 4.9 can accept computers. An administrator turns this on under **System Console → Plugins → Matty → App check** and chooses between approved computers and any signed release. Older plugins only accept an Android hardware attestation, so a server that requires the check stays closed to Plasma there.

When `/access` reports `app.desktop` and there is no current verdict for this version, Matty does the following without a prompt.

1. It checks its own installed files against both release signatures. An unsigned or changed copy stops here and sends nothing.
2. It opens this computer's P-256 key for that server and account in the desktop wallet, or makes one on first use. With **Remember sessions** off, the key lasts until you sign out.
3. It requests a single-use challenge, signs the server origin, your user ID, the challenge and the manifest digest, and sends the proof.
4. It reads `/access` again. Only the server's answer opens anything.

If the server accepts approved computers only, **Settings → Verification** shows this computer's fingerprint. Give it to an administrator, then choose **Prove this computer again**. The fingerprint is worked out on your computer. The sentence after **The server says** comes from the server. Signing out keeps the key, so an approval survives. Deleting the wallet entry makes this a new computer that needs approval again.

### The achievement for the official app

Matty Plugin 4.14 gives whoever opens a signed release of Matty Plasma an achievement, for the proof above. It counts for that also from a computer the administrator has not approved. A server that accepts no computer gets no such proof, so there `/access` reports `app.earn` while this account does not have the achievement. Matty then sends one proof for that alone, with a key made for it and thrown away, and not the one in the wallet. The server checks it and keeps only that this account has the achievement. Matty says nothing of this attempt, and its answer changes nothing under **Settings → Verification**. An unsigned or changed copy sends nothing here either. Where the server refuses every computer, nobody can earn it and it is hidden.

### What it proves

This proves less than Android does. The manifest and its signatures are in every copy of a release, so they show which release a computer has and not what it runs. The approved key tells one computer from another. In the RPM the key stays in the wallet helper, which signs only this proof. Other programs with access to your unlocked wallet can still read it. See the [plugin's app check](https://github.com/vvilla-01/matty-plugin/blob/main/contract/README.md#the-app-check).

The code is in [attest.py](../matty/attest.py), the proof steps of [plugin.py](../matty/plugin.py), the shared [policy](../matty/policy.py) and the [verification report](../matty/verification.py).

## Release signing handoff

The existing Matty RSA-4096 and ML-DSA-87 public certificates are in [matty/pins](../matty/pins). [release.py](../matty/release.py) checks their DER SHA-256 fingerprints before invoking OpenSSL. Review those pins independently with the signer. Keep private keys in the existing signing environment. Only public signature files return to the RPM builder.

### 1. Prepare the final payload

Use a clean checkout and a Fedora 45 builder with OpenSSL 3.5 or later, `rpm2cpio` and `cpio`. Follow [Build the local RPM](development.md#build-the-local-rpm) for dependencies and the pinned model archive. Set the intended version and RPM release **before** creating the source archive. Run the following in one Bash session from the checkout root. The example uses the standard local RPM output directory.

```bash
set -euo pipefail
./tools/archive.sh
sources=$(realpath ..)
version=$(rpmspec -q --srpm --qf '%{VERSION}' matty-plasma.spec)
name="matty-plasma-$version"
out="$(rpm --eval '%{_rpmdir}')/noarch"
rpmfile="$out/$name-$(rpmspec -q --srpm --qf '%{RELEASE}' matty-plasma.spec).noarch.rpm"
rpmbuild -bb --define "_sourcedir $sources" matty-plasma.spec
first=$(mktemp -d)
rpm2cpio "$rpmfile" | (cd "$first" && cpio -id --quiet --no-absolute-filenames)
python3 -IB tools/plasma_manifest.py generate "$first" > "$sources/$name.manifest.txt"
```

The canonical ASCII manifest starts with `matty-release-manifest 1`, product `ceo.villa.matty`, kind `plasma`, the exact application version, platform `linux-noarch` and file count. Each remaining line is lowercase SHA-256, decimal byte length and path relative to the filesystem root, separated by single spaces. Paths sort bytewise. Every line ends with LF, including the last.

Coverage includes every regular file in `/usr/share/matty-plasma` except the reserved `release/` directory, `/usr/bin/matty-plasma`, and the SSO, decoder, encoder, live stream, voice, files, sound, wallet, bus, Qubes and VacuumTube helpers in `/usr/libexec`. The app reconstructs the file list from disk, rejecting links and unexpected files. RPM metadata, desktop integration, speech model, SELinux package and system libraries fall outside this check. A self-check can detect drift but cannot establish trust in a replaced verifier.

### 2. Sign the identical manifest bytes twice

On the computer that holds the Matty release keys, run `build/sign-plasma.sh <key folder> matty-plasma-<version>.manifest.txt` from Matty Plugin 4.9 or later. Only the manifest goes there and only the two signature files come back. Sign the exact bytes from step 1 with no newline conversion or extra wrapping. Place these three files in the RPM source directory beside the source archive.

| File for 0.44.0 | Contents |
| --- | --- |
| `matty-plasma-0.44.0.manifest.txt` | Unchanged manifest |
| `matty-plasma-0.44.0.manifest.rsa.sig` | 512 raw bytes, RSA-4096 PSS with SHA-512, MGF1 SHA-512 and 64-byte salt |
| `matty-plasma-0.44.0.manifest.mldsa87.sig` | 4,627 raw bytes, pure ML-DSA-87 with empty context |

Use raw binary signatures. Base64 is only used for the plugin's HTTP release response. The two algorithms match the [plugin release verifier](https://github.com/vvilla-01/matty-plugin/blob/ff118eddd08b92ed3af8d2b3f0a17d75e0286957/server/release/release.go). See [OpenSSL pkeyutl](https://docs.openssl.org/3.5/man1/openssl-pkeyutl/) for the verifier interface.

### 3. Rebuild and verify the actual package

Use the same source archive, configuration and model. Keep the unsigned first pass private. This second build replaces the first RPM in the output directory.

```bash
rpmbuild -bb --define "_sourcedir $sources" --define 'matty_signed 1' matty-plasma.spec
final=$(mktemp -d)
rpm2cpio "$rpmfile" | (cd "$final" && cpio -id --quiet --no-absolute-filenames)
python3 -IB tools/plasma_manifest.py verify "$final"
```

Signed mode requires all three files. Both the install and check phases verify the staged payload. The last command independently checks the packaged bytes with the verifier from the reviewed checkout. A failure stops the release. The default development build omits the triplet.

Sign the two RPMs and repository metadata separately for [DNF and Qubes Updater](updates.md). After installation run `/usr/bin/matty-plasma --self-test-selinux` in an enforcing desktop session, check the audit log and confirm the app badge in Settings.
