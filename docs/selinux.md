# Matty confinement on Fedora 45

Use **both RPMs** with Fedora's enforcing targeted policy and a normal desktop login in `unconfined_t`. Start `/usr/bin/matty-plasma` directly or use the installed Plasma launcher. The kernel transitions into `matty_plasma_t`. With SELinux enabled, both packaged launchers stop if global enforcement is off or the expected domain is missing. The linked policy check also rejects permissive or unconfined Matty domains. With SELinux disabled the app can run without this protection.

The [XDG autostart](https://specifications.freedesktop.org/autostart/0.5/) entry uses the same launcher. Matty stores consent in its own settings and needs no write access to session startup files. The launcher clears plugin path overrides and debug capture variables such as `SSLKEYLOGFILE`. The client and browser use narrower user lookup permissions to avoid granting access to the login user's kernel key contents. The client and the separate browser can traverse cgroup directories during KDE and Qt WebEngine startup. Fedora hostname resolution checks the IPv6 setting, so both domains can read files labeled `sysctl_net_t`. The policy checker rejects writes to those settings and file reads or directory listing under `cgroup_t`.

Matty opens and saves your files through a [helper](#your-files) that shows the desktop's file dialog. The application itself has access to its own settings and cache, and to nothing else in your home directory.

## Install or migrate

Quit Matty, including the tray. Check where the packages came from before installation. From the matching source tree, with the two RPMs in its parent directory, run the following in a normal desktop terminal.

```sh
./tools/install_confined.sh
```

The installer uses sudo for DNF and the audit query. It checks files as the desktop user, restores the labels on that user's Matty data, updates an exact match for the stock 0.3.1 launcher and exercises the installed app. A customized launcher remains untouched. A previous process must exit before the new policy can apply to a new launch. A failed verification does not roll back an installation.

For a manual installation or a second desktop user, run these steps as appropriate. The first command is needed once per system, from the package directory.

```sh
sudo dnf install ./matty-plasma-0.45.0-1.fc45.noarch.rpm ./matty-plasma-selinux-0.45.0-1.fc45.noarch.rpm
for path in ~/.config/matty-plasma ~/.cache/matty-plasma ~/.cache/ceo.villa.MattyPlasma; do
    if [ -d "$path" ] && [ ! -L "$path" ]; then restorecon -R -x "$path"; fi
done
/usr/bin/python3 -IB /usr/share/matty-plasma/tools/check_selinux.py --system
/usr/bin/matty-plasma --self-test-selinux
```

A user-local desktop entry or binary can shadow the system entry. Check `command -v matty-plasma` and the Exec lines under `~/.local/share/applications/ceo.villa.MattyPlasma.desktop`. The 0.4.0 user-local launcher delegates to the installed system launcher. Running the checkout, a private Python copy or `python3 -m matty` directly does not exercise this transition.

On Qubes, install both packages in the template. Use the template's normal package source or offline media with dependencies. Use `/usr/bin/matty-plasma --template` for public defaults. Run the user checks in each app qube after restarting it. The qubes have separate writable homes, networking, device access and audit logs. See [Qubes setup](qubes.md). A disabled policy, an alternative policy type, a different login domain, or custom XDG roots require separate review. The module targets Fedora's stock XDG layout. Keep the system's security settings intact.

## What the policy permits

The KDE Sonnet Hunspell plugin [enumerates Flatpak locale runtimes](https://github.com/KDE/sonnet/blob/master/src/plugins/hunspell/hunspellclient.cpp). On a system with KDE Flatpaks this caused a directory read denial for `org.kde.Platform.Locale` of type `var_lib_t`. Version 0.22 disables automatic Sonnet checks on Matty's multiline editors. T9 remains available. No permission to list `var_lib_t` was added.

The optional media handoff uses the existing short-lived VacuumTube session D-Bus service. The user session starts a root-owned Python script as the logged-in user outside Matty's domain. It checks sender UID and, with SELinux enabled, the sender's `matty_plasma_bus_t` label, which only Matty's own bus filter carries. The service only checks for four fixed apps or opens validated media in them. It passes a canonical YouTube URL to `rocks.shy.VacuumTube`, `org.opentubex.OpenTubeX` or `io.freetubeapp.FreeTube`, and a validated Spotify resource type and ID to `com.spotify.Client`. OpenTubeX also gets rebuilt HTTPS addresses on a fixed list of video and music sites, and of PeerTube videos on any server whose name has a dot in it. That name can also belong to your own network. Matty asks before it opens one, unless you turned that question off. Without the Flatpaks of OpenTubeX and FreeTube, the service starts `/usr/bin/opentubex` or `/usr/bin/freetube` if the program behind it belongs to root and nobody else can write to it. The address is the only argument. Matty credentials, pasted markup and tracking parameters are excluded. The selected resource is shared with the chosen app and provider. Cross-qube links bypass all of these integrations. Template editing never probes or launches a player.

The RPM also provides `ceo.villa.MattyPlasma.Qubes` on the session bus. The service runs as the desktop user outside the client domain. It checks sender UID and the domain of Matty's bus filter on SELinux systems, verifies the source qube type locally, and accepts only web URLs or sealed file descriptors with a permitted extension. It stages a private file under the user runtime directory while the Qubes helper runs, then removes it. Qubes policy controls the actual destination. Matty gains no shell or direct qrexec socket permissions. See [cross-qube routing](qubes.md#choose-where-items-open).

| Object | Purpose |
|---|---|
| `matty_plasma_exec_t` | Root-owned application entry point. System Python keeps its normal label. Isolated Python ignores user import paths. |
| `matty_plasma_ro_t` | Packaged code, QML, icons, helper tools and other assets under `/usr/share/matty-plasma`. Read-only to the client and browser. |
| `matty_plasma_data_t` | Personal settings, last session marker, encrypted history, scratch files and runtime caches. The files helper creates the application's directories under the standard config and cache roots. |
| `matty_plasma_export_t` | Files that versions before 0.41.0 saved in ordinary home directories. New ones get the usual label of their folder. |
| `matty_plasma_shm_t` | Memory-backed Qt buffers. Qt probes a JIT mapping even in interpreter mode. Only this type gets executable mapping and modification permissions, and the same one of the files helper. Neither can serve as a program entry point. |
| `matty_plasma_media_t` | `/usr/libexec/matty-plasma-media` decodes pictures, videos and Mumble voices, and runs FFmpeg on files you attach. It has no network, opens no home file and reaches no session service. |
| `matty_plasma_encode_t` | `/usr/libexec/matty-plasma-encode` runs FFmpeg with a graphics device to compress a recording. It is otherwise the same. |
| `matty_plasma_voice_t` | `/usr/libexec/matty-plasma-voice` carries one voice call: microphone, codec and connection. It has a network and the sound filter, and neither your login nor your files. |
| `matty_plasma_live_t` | `/usr/libexec/matty-plasma-live` receives and decodes one live stream. It has UDP and no TCP. Sound leaves it as plain samples, so it has no connection to the sound server or the microphone. |
| `matty_plasma_pixels_t` | Anonymous memory in which the decoders return plain pixels. |
| `matty_plasma_files_t` | `/usr/libexec/matty-plasma-files` shows the file dialog, opens what you pick and saves where you said. It has no network. |
| `matty_plasma_sound_t` and `matty_plasma_sound_tmp_t` | `/usr/libexec/matty-plasma-sound` passes on Matty's own playback and microphone recording. The second type covers its sockets. |
| `matty_plasma_wallet_t` | `/usr/libexec/matty-plasma-wallet` reads, saves and deletes Matty's own entries in the desktop wallet, and signs with the key that proves this computer. It has no network and opens no file in your home directory. |
| `matty_plasma_bus_t` and `matty_plasma_bus_tmp_t` | `/usr/libexec/matty-plasma-bus` runs `xdg-dbus-proxy` with fixed rules for the session bus and the system bus. The second type covers its sockets under the user runtime directory. |
| `matty_plasma_sso_exec_t` and `matty_plasma_sso_t` | The GitLab or Twitch browser starts from `/usr/libexec/matty-plasma-sso` in a separate domain. Its temporary profile uses `matty_plasma_sso_tmp_t`. GitLab can return a session credential over a private pipe. The Twitch helper receives the short-lived player address, a layout selection, on the desktop a name that lets it place its window above Matty's, and fixed one-letter commands to mute, unmute or show the player through the existing pipe. It can only return three fixed letters, for being put away, muted or unmuted. |

The root-owned launcher enters the browser domain, then replaces itself with the packaged browser worker in the same domain and process. Both check the SELinux context and input and output pipes. The worker starts with a fixed interpreter, a fixed script and an allowlist of display and locale variables. This lets libraries read its private driver settings without granting `noatsecure` on the domain transition. Its diagnostics stay on private stderr. It uses software decoding and a private, absent smart-card socket path. Opening the embedded Twitch player needs no access to the journal socket, PC/SC, the DMA heap or another domain’s System V semaphore. On quit, Matty closes the browser input pipe and waits for it to exit before releasing the UI.

## Your files

The application cannot list your home directory, open a file there or create one. A compromised Matty process could otherwise have read your documents, or left a file such as `~/.xprofile` that runs at your next login. Before it starts, the launcher starts a [helper](../matty/files_worker.py) in a domain of its own. The helper shows the dialog of the desktop portal and opens exactly what you pick there. The application receives those files already open and for reading only. It learns their names and folders, for the review before you send them.

To save a file, the application suggests a name and writes into a pipe. The helper collects the bytes in a hidden temporary file next to the place you chose, and moves it there when all of it has arrived. It refuses hidden files and folders. On a TV the save action for clips takes a fresh name in Downloads instead, and never replaces a file. The helper learns whether this is a TV once, when Matty starts, so a compromised application cannot claim it later. The picker for a remote control is a window of the helper, not of the application. It draws its previews from the picture decoder.

The helper also opens the files named on the command line, such as from **Share** in Dolphin, and the files that another program offers by drag and drop or paste. For the last two the program has to offer them through the [file transfer portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.FileTransfer.html), as KDE's and most others do. If it only names a file, Matty opens the dialog in that folder and you confirm the choice.

Colors, fonts and icons come through the same helper, as a copy of a few groups of KDE's settings files. It leaves out everything else in them, such as recent folders.

## Separate decoders

Pictures, videos, voices and live streams come from other people, and codecs are complicated. The process that holds the login never runs an image, video or sound codec on them. It sends the bytes in sealed anonymous memory and takes back plain pixels, after checking their size and seals. A crash or a timeout costs one picture, and the next one starts a fresh helper. Signing out or switching servers also replaces it.

On top of SELinux, each helper drops privileges by itself with a system call filter, [Landlock](https://docs.kernel.org/userspace-api/landlock.html) and limits on memory and time. This also applies in a source checkout and with SELinux disabled. The live helper loads a fixed list of GStreamer plugins, without the plugin scanner or its cache, and decodes in software.

Videos and clips that you play get a media helper each. It receives the complete file as sealed memory and decodes it in software. Pictures and sound return as plain pixels and samples. The main process shows and plays them. Files you attach are cleaned and compressed by FFmpeg in helpers of the same kind, which receive the open file. A call through the plugin runs in the voice helper from the microphone to the network. The application takes one connection offer from each voice helper, checks it, and reads its other messages up to a fixed length and number per second. Anything beyond that ends the call. A direct Mumble call sends each packet to the picture decoder's domain and gets samples back. It waits for them for a twentieth of a second at most. A decoder that misses ten packets in a row is replaced.

## Sound

A sound server does more than play sound. It records what any other program plays, lists the programs and their windows, and loads modules. The application and the voice helper therefore reach only a [filter](../matty/sound_filter.py), which speaks the PulseAudio protocol to both sides. It passes the streams that Matty opens itself, and the names of the speakers and microphones for the pickers. It refuses other programs' streams, the list of programs, recording from a speaker, and changes to devices. PipeWire's own socket is out of reach.

## Session bus and session sockets

A login session's D-Bus can start programs outside every sandbox. Up to 0.37.0 a compromised Matty process could have used `org.freedesktop.Flatpak` for this, although systemd itself refused it. The application no longer connects to the bus. Before anything else loads, the launcher starts a filter in its own domain, and the policy denies `matty_plasma_t` the real socket. The [rules](../selinux/bus.py) are part of the root-owned helper. Matty cannot change them.

The filter passes Matty's own names, notifications, the tray, UnifiedPush distributors, the two Matty bridge services, the lock state, input methods and a few portal calls: opening a web link, reading appearance settings, the power profile, and shortcuts for sounds. Plasma asks you for the keys of a new shortcut and tells Matty only when one of its own is pressed. The portal takes Matty's name from the systemd unit it runs in, which Matty cannot change. The filter refuses the call with which a program states its own name, because Matty could then state another one. A second set of rules covers the system bus. There Matty reads whether NetworkManager has a connection, and cannot change one. The filter refuses everything else, including systemd, Flatpak, KWin, KRunner, the shortcuts of other programs, screen casting and changes to the environment of new programs. One program often answers to several names and offers much more behind them. Plasma's own shell shows the notifications, for example, and also runs scripts. For notifications, the tray and UnifiedPush the filter therefore passes one object each, and nothing else of the program behind it. Web links open through the desktop portal, so the browser starts in its own domain.

A desktop wallet does not separate applications. Any program that reaches it can read every entry while it is open. The application therefore cannot reach the wallet, nor open the file in which KWallet keeps it. For the same reason it cannot attach files from `~/.local/share`. Copy them to another folder first. Old KDE 4 wallets under `~/.kde` are not covered. Delete them if you no longer need them. This depends on the SELinux label that Fedora gives `~/.local/share`. After restoring or copying a home directory, run `restorecon -RF ~/.local` to set it again. Before the filter starts, the launcher starts a [helper](../matty/wallet_worker.py) in a domain of its own. The helper takes a few requests over a private socket: whether the wallet answers, and reading, saving or deleting one entry by its name. It adds Matty's own schema to every request, so it finds nothing that another program saved. Entries keep the format and place they had in earlier releases. The key that [proves this computer](verification.md#proving-this-computer-to-a-server) stays in the helper, which gives out its public half and signs that one kind of proof. A compromised Matty process can still read Matty's own sessions and use them, because it needs them for every request to your server. If you suspect that, sign out of the session under **Profile → Security → View and log out of active sessions** in Mattermost.

The launcher also uses Landlock to limit which sockets with a path the application can connect to: the display, its own filters, and system services for names, users and logging. This covers sockets such as a terminal multiplexer, the systemd user manager or the accessibility bus, which SELinux labels like the display socket. It needs Linux 7.1 or later. It also refuses abstract sockets and signals to other programs. Under Wayland that leaves no way to the X server, which would show the windows of X11 programs. Landlock also hides other programs from Matty, so a small process started before the limit tells the call controls which program sent a media key. It answers nothing else. If a screen reader or another accessibility tool is active when Matty starts, a second filter with [Flatpak's rules](https://docs.flatpak.org/en/latest/sandbox-permissions.html) covers the accessibility bus. Start Matty again after turning on a screen reader.

Before that limit, the launcher gives up new privileges for good. This holds on every kernel, also on one older than Linux 7.1. From then on the application cannot start the helpers for the bus, the wallet, files and sound in their own domains. If one of them stops, start Matty again.

If a filter cannot start, Matty prints a message and continues without it. Notifications and the tray, or sound, are then missing. Without the wallet helper, saved logins are missing, and without the files helper you cannot attach or save files. Matty never goes around any of them.

The browser keeps Chromium's sandbox. Only the browser domain gets the user namespace setup permissions it needs, including capabilities scoped to a noninitial user namespace. Neither domain receives host administrative or tracing capabilities. The browser has no rule to open the main client's saved settings and history. It uses a separate temporary home and no desktop session bus. X11 itself has weaker client isolation than Wayland.

On app qubes and systems using software rendering, the launcher selects Qt's raster scene graph and Mesa softpipe. Qt can use an offscreen graphics context for video even when the window uses the raster renderer. The installed self-test converts a synthetic YUV frame to catch failures in this path. The policy grants no process `execmem` permission.

The Fedora launcher selects software video codecs in Qt Multimedia and blocks automatic VA driver discovery. Intel iHD can otherwise try to synchronize with System V memory owned by the desktop session. Both GStreamer's optional udmabuf allocator and Mesa's software Vulkan driver can probe `/dev/udmabuf` during a media scan. The launcher skips both for Matty only. Qt Quick still uses the GPU on supported hardware. Software decoding can increase CPU use at high resolutions.

The policy permits mapping the user font cache, without writing to it, and reading udev device records. It uses Fedora's desktop logging. Live streams disable TCP ICE before collecting candidates, and so do voice calls on servers that do not offer it. The linked policy test rejects permission to accept or listen for TCP connections, access unconfined System V shared memory or semaphores, write udev runtime files, or open the DMA device.

Each signed-in server has a separate live socket within the same application domain. The RPM launcher sets the client's XDG data home to its private cache subtree so KDE notification setup can probe a writable location under Matty's own label. Existing user settings and wallet entries retain their locations.

The upload encoder can opt into a single DRM render node, which is the only device its domain may use. It checks the device number, vendor and installed driver. In the confined domain it allows only Intel i965 or AMD radeonsi in the system driver directory. It never enables Intel iHD there. The FFmpeg child gets an explicit driver and no display, session bus or user plugin paths. Qubes and forced software sessions skip probing. If the driver fails, Matty discards the output and retries in software. Software H.264 and VP9 both run in `matty_plasma_media_t`, which gets no device. There Matty first encodes two empty frames to see whether an installed H.264 library really works.

Run `/usr/bin/matty-plasma --check-encoding FILE` in a normal desktop terminal to verify upload compression in the installed domain. It checks enforcing mode and the application domain before reading a recording and again after encoding. It checks file identity, requires a validated VA-API result, omits the filename from its report and discards the encoded bytes. Exit status 0 confirms hardware compression, 2 means software or no conversion, and 1 indicates a failed check. The installer also accepts `--check-encoding FILE` to run this test as the desktop user before reviewing the audit log.

The Bigscreen media browser scans local Pictures and Videos when the user opens it. It keeps previews in memory, skips links and hidden paths, and rechecks file identity and conversation before attaching. Its single-frame video previews use software decoding.

The upload worker runs Fedora's FFmpeg and ffprobe binaries in the decoder domains. Each process receives the selected input descriptor, an anonymous in-memory output and a minimal environment. Recording inputs use an explicit demuxer and the FFmpeg `fd` protocol alone. The installed self-test encodes synthetic silence without accessing recording devices or a server.

The client uses the filtered bus for the tray and notifications, its helpers for the wallet, files and sound, inherited buffers for KWin, and the system TLS trust store. The policy restricts Matty. It cannot isolate data from other unconfined processes of the user, and a compromised Matty process keeps what it needs to work: your chats, your session on the server, the microphone and what you type into its window.

Server addresses and ports are user-configurable. The client can initiate outbound TCP, use DNS and bind unprivileged UDP ports for media. Apply server allowlists and network isolation through the firewall or qube policy. Offline template mode blocks application transport in code. The policy does not create a network namespace for the template editor.

The desktop client and the D-Bus activated push receiver enter the same application domain through the RPM launcher. Only the bus filter may acquire names, for Dolphin sharing and the end of a sign-in in your browser, the UnifiedPush connector, the tray and the call controls. The SELinux permission covers the session bus as a class, and the filter's rules name the services. The policy checker rejects a direct session-bus connection from the application, and name ownership on the system bus or by any other Matty domain.

## Verify the installed process and audit events

The smoke test requires an ordinary user, global enforcement and the expected process domain. It defaults to offscreen rendering. Use one of the following inside the matching graphical session to test real window and keyboard handling.

```sh
QT_QPA_PLATFORM=wayland /usr/bin/matty-plasma --self-test-selinux
QT_QPA_PLATFORM=xcb /usr/bin/matty-plasma --self-test-selinux
```

It creates and removes a private profile, renders the template, desktop and TV windows, exercises D-pad, OK and Back, exports synthetic settings and checks encrypted history. It skips real login and microphone capture. It also decodes a picture and prepares a live stream and a voice call in the separate helpers, and checks that the sockets of the session bus, the system bus, the sound server and the wallet are out of reach. The files, sound and wallet helpers must answer. This shows no dialog, opens no personal file, records nothing and reads no wallet entry. To confirm a normal login session, keep Matty open and run the following.

```sh
getenforce
ps -e -o label,pid,comm | grep matty_plasma_
sudo semodule -lfull | grep matty_plasma
sudo /usr/bin/python3 -IB /usr/share/matty-plasma/tools/audit_matty.py
```

The audit tool checks the D-Bus broker journal in addition to the audit log. The broker may report name acquisition denials only to the journal. The audit tool searches recent AVC and USER_AVC events, including the browser domain, by source or target type, trusted launcher path or a supplied PID. Use `--since UNIX_SECONDS` to review only operations from a recorded start time. The installer uses this to exclude older runs. It groups companion records and prints permissions, types and classes without paths or arguments. Use `--start boot` for a longer window or `--input FILE` for an exported audit log. A journal fallback always reports partial coverage.

| Exit | Result |
|---|---|
| 0 | No attributable denials in the checked records |
| 1 | Attributable denials |
| 2 | Partial or unavailable data |
| 3 | Attributable denials with partial coverage |

An empty result covers the selected time and available records only. Review the audit daemon's loss counter with `sudo auditctl -s`. For a failing operation, reproduce it, check labels and examine the matching interval privately using [Red Hat's SELinux troubleshooting instructions](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/troubleshooting-problems-related-to-selinux). Avoid sharing raw audit records or applying generated allow rules blindly.

## Build and regression checks

The [RPM build](development.md#build-the-local-rpm) compiles [the policy](../selinux/matty_plasma.te) and [file contexts](../selinux/matty_plasma.fc). The policy subpackage installs the module at priority 200 using Fedora's scriptlets. The package does not switch enforcement modes or set policy booleans. On removal, let DNF remove the application and policy together. Relabel the same three personal directories after removal if reverting to a development installation.

With `python3-setools` installed, check the linked policy including inherited permissions. Provide the actual binary policy version on that system.

```sh
sudo /usr/bin/python3 -IB /usr/share/matty-plasma/tools/check_matty_policy.py /sys/fs/selinux/policy
```

For offline work, pass a linked policy file to `tools/check_matty_policy.py`. The checker evaluates the binary's Boolean values and tests both transitions, type attributes, network and state access, and forbidden permissions. File checks use `python3-libselinux`. The default `tools/check_selinux.py` checks the per-user files only. Its `--system` mode also requires dedicated installed labels. To inspect an uninstalled application package, pipe its manifest into the checker.

```sh
rpm -qp --queryformat '[%{FILEMODES}\\t%{FILENAMES}\\n]' ./matty-plasma-0.45.0-1.fc45.noarch.rpm |
  /usr/bin/python3 -IB tools/check_selinux.py --rpm-manifest
```

Manifest mode checks the paths and modes against the currently installed mapping. It cannot prove the RPM's installed labels or a live transition.

## Lock screen and output monitoring

The MPRIS call row passes through the session bus filter. It accepts no commands to open a URL, launch an app or change the system volume. The desktop client reads local PipeWire-Pulse sink and port data using the packaged `/usr/bin/pactl` in the same application domain. This adds no SELinux rules or access to input devices. The session lock, Media Controller shortcuts and audio routing remain under Plasma’s control.

Direct commands require a session-bus sender with the current UID and an executable link resolving to `/usr/libexec/kscreenlocker_greet` or `/usr/bin/kded6`. The app ignores calls it cannot identify. See the [security guide](security.md) for the limits of these checks. The linked policy checker also checks host capabilities, raw and packet sockets, BPF and performance event access. These checks add no permissions.
