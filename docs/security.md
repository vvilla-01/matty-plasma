# Matty Plasma security checks

## Before installing

Prefer the [signed repository](updates.md) once a release exists. Development RPMs are unsigned. Use a trusted build directory with a known source and keep it under your control through installation. Run `bash tools/install_confined.sh --check-only` for the default local pair. This needs no privileges. The installer checks the package names, source build, versions, timestamps and header and payload digests. It checks matching entries in the adjacent `SHA256SUMS` when present. Supplying two paths explicitly selects a custom local build and skips that manifest check. A checksum stored next to a package cannot establish who built it.

Use the [confined RPM launcher](selinux.md) on Fedora. A source checkout or user install runs with your login privileges. Never run Matty as root. Keep Fedora, Qt WebEngine, codecs and kernel security updates current.

## What to trust

* Only add trusted Mattermost, Mumble and media services. Use HTTPS. Plain HTTP is reserved for explicit local development servers. Matty checks the saved account identity and stops accepting callbacks for retired sessions. Tokens stay in the desktop wallet when you enable remembered sessions. A compromised server or unlocked user session can still expose data.
* Keep settings, local history and pending posts private. Use a separate Linux account or app qube for a separate trust boundary. Multiple connections in one Matty process share the desktop, wallet and clipboard. Exported Qubes defaults contain no credentials but may identify servers. Review them before sharing.
* Clipboard and Share files require a review step. Use regular files under your own home directory. Matty checks file identity during attachment reads. Disabling external GIFs cancels pending requests and discards remote animation handles. Requests already sent cannot be recalled.
* The RPM opens GitLab sign-in in a separate ephemeral browser. It blocks local file access, file pickers, downloads, popups and certificate exceptions. Authentication requiring a client certificate chooser or inherited proxy variables may need another sign-in method.
* Names, titles and messages come from other people. Matty shows names as plain text and cleans message formatting. The interface has no network access of its own beyond this computer, so markup that slips through cannot contact an outside address. Pictures are still decoded inside the main process. Codec updates and SELinux confinement matter for that reason.
* Signing out keeps the key that proves this computer to a server, so an administrator's approval survives. Delete the Matty entries from the desktop wallet to remove it.
* A session bus can expose call state to other local apps. Direct lock-screen commands require the same user and a recognized Plasma greeter or media relay. Matty uses the bus-provided [connection credentials](https://dbus.freedesktop.org/doc/dbus-specification.html#bus-messages-get-connection-credentials) and the Linux process executable. The two presses must come from the same connection and action. This check cannot prove who physically used the remote or invoked a KDE shortcut. Leave locked unmute off on shared systems. If process identification fails, use the app after unlocking.
* WebRTC uses UDP, or TCP for voice on servers that offer it, and can reveal network information. Matty filters unsuitable media candidates but permits private addresses for self-hosted services. Keep WebRTC off for untrusted servers. Direct Mumble uses its own TLS connection. Deny microphone access at the qube boundary when unnecessary.
* The main application and packaged browser helper request [Linux core dump protection](https://man7.org/linux/man-pages/man2/PR_SET_DUMPABLE.2const.html). Logs and old crash reports may still contain private information. Review diagnostic material before sharing it.

## Release checks

Run the [development tests](development.md), the RPM and [SELinux checks](selinux.md), and check Fedora [security advisories](https://dnf5.readthedocs.io/en/latest/commands/advisory.8.html). Review the security lint results and scan the working tree and all Git history locally with redaction enabled. The Web Push test deliberately includes the published [RFC 8291 section 5](https://www.rfc-editor.org/rfc/rfc8291#section-5) example. Check any other findings independently.

Exercise the RPM pair under enforcing SELinux with synthetic accounts, local services and test audio. Check Desktop and Bigscreen navigation, voice and playback across account switches, lock and unlock, headphone loss, push removal, sign-in isolation and offline template export. Check the audit interval for denials and lost audit events. Require a real Qubes template and app qube, a physical remote and audio hardware before claiming hardware or Qubes coverage. Preserve confinement when diagnosing failures.
