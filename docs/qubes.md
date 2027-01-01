# Qubes OS

For automatic RPM upgrades after release, see [Signed updates for Fedora 45](updates.md). Install the repository configuration, verified key and both packages in the template. The app qube needs no installer, privileged updater or GitHub token. The development packages still use local installation.


Qubes templates share the root filesystem with their app qubes. A template's home directory is a poor location for application defaults because the app qube uses its own home. Install the application and public configuration in the template. Keep accounts, secrets and personal preferences in each app qube. See [Qubes templates](https://doc.qubes-os.org/en/latest/user/templates/templates.html).

## Prepare the template offline

1. Install the application and its matching policy package in the Fedora 45 TemplateVM through your normal local RPM workflow. See [SELinux confinement](selinux.md) for the two packages. On an enforcing template, verify both the template and the app qube separately. Dependency installation may need the Qubes update proxy or a prepared package repository. Matty itself does not need a connection for configuration. A per-user installation in the template will not propagate to the app qubes.
2. Run `matty-plasma --template` as an ordinary user. This mode skips personal preferences, sign-in, wallet access and the demo. It blocks Mattermost and voice connections. You can import the [example](../data/defaults.example.json), add or edit servers, check **Use direct Mumble for plugin voice channels**, enter a reachable host and optional certificate fingerprint, and set a default with the star. Use Settings for layout, appearance and privacy.
3. Save each edited server. Click **Export** and choose `defaults.json`. Changes in the template editor stay in memory until export. Only public settings go in this file. Keep passwords, tokens, private keys, invite URLs and personal information out of names, hostnames and site paths.
4. In the template, validate the exported file, then install it on the shared root filesystem. Run the following in the export directory.

```sh
matty-plasma --validate-config defaults.json
sudo install -D -m 0644 defaults.json /etc/xdg/matty-plasma/defaults.json
```

5. Shut down the template, restart the affected app qubes and refresh their application menu if necessary. Launch Matty in the intended networked app qube. Authenticate there. No template changes are needed for a new personal session.

## Choose where items open

Use the paired RPMs. In **Settings → Privacy and Qubes OS**, enable **Open links and attachments in other qubes**. It starts enabled on Qubes. Edit the destinations in an app qube or use the offline template editor. Matty does not enumerate qubes, start any for setup or request administrative access.

| Setting | Items | Initial destination |
|---|---|---|
| Web links | External HTTP and HTTPS links, including links to documents on the web | Default disposable for the source qube |
| Media | Spotify and Twitch links, supported image, video and audio attachments | Same as Web links |
| YouTube | YouTube pages, video and short links | Same as Media |
| Documents | Uploaded PDFs, text, spreadsheets, presentations, word processing files and EPUB books | Default disposable for the source qube |

**Disposable from a template** starts a fresh disposable. Enter just the template name. **Existing qube** requests a specific qube by name. That qube may retain files and browsing history. The name is case sensitive. **Default disposable** uses the source qube’s configured default. An inherited destination follows its parent when you change it. On Bigscreen select a row and press **OK**. Press **OK** again on the type, choose one with **Up/Down** and **OK**, enter a name when prompted and select **Save**. **Back** cancels.

For example, choose a browser disposable template under **Web links**, leave **Media** on **Same as Web links**, and choose a separate media template under **YouTube**. Choose a document template under **Documents** and set its network provider to **None** in Qubes. Check the actual destination in the Qubes prompt. Matty cannot configure or verify networking in another qube. See [Qubes disposable customization](https://doc.qubes-os.org/en/latest/user/advanced-topics/disposable-customization.html).

### Set up FreeTube in the destination

Qubes [opens web URLs using the destination’s handler](https://github.com/QubesOS/qubes-core-agent-linux/blob/main/qubes-rpc/qubes.OpenURL). Installing FreeTube alone may leave a browser selected. In a dedicated media disposable template, choose FreeTube as the HTTP and HTTPS handler. Check the desktop ID locally. This example applies only when its launcher accepts URLs and the ID is `freetube.desktop`. This changes **all** web links in that template and its children. Shut down the template before testing a fresh disposable.

```sh
xdg-mime query default x-scheme-handler/https
xdg-mime default freetube.desktop x-scheme-handler/https x-scheme-handler/http
xdg-mime query default x-scheme-handler/https
```

[FreeTube reads a URL from its launch arguments](https://github.com/FreeTubeApp/FreeTube/blob/development/src/main/index.js). Check with a public video in the media qube before sending private links. Matty passes the full web URL to Qubes, including any query string. It never runs a remote command to start a specific application. Same-server chat navigation remains internal. External links bypass the local VacuumTube, OpenTubeX, FreeTube, Spotify and Twitch players while routing is enabled.

### Open a document offline

Choose the open icon on an attachment or press **OK** on its post with the remote. For multiple attachments, pick one. Review the destination, file name and type, then select **Open copy**. Canceling leaves the file unsent. The save icon still downloads a local copy. A URL ending in `.pdf` remains a web link. An offline reader needs the actual uploaded file. Matty never fetches a third-party document URL in the chat qube.

The chat qube retrieves the selected attachment from its Mattermost server. The broker supplies a view-only copy to [Qubes’ native opener](https://github.com/QubesOS/qubes-core-agent-linux/blob/main/qubes-rpc/qvm-open-in-vm), with a generated name such as `attachment.pdf`. The app ignores edits in the viewer. Contents may include private metadata. The recipient can retain a copy. Supported attachments are limited to 128 MiB each. Matty skips inline attachment galleries, their background preview downloads and inline GIF playback in this mode. Avatar and emoji display, Matty Plugin playback and voice stay in the app qube.

### Policy and offline defaults

Check existing policy in dom0 first. A custom destination may need a matching rule. The following **example only** uses a source qube named `chat` and three invented template names. Replace them with your own names and request only the combinations you use. For a named app qube use its bare name in the destination column. A rule applies to the whole source qube. Matty does not edit dom0. Consult the [Qubes guide to non-default disposables](https://doc.qubes-os.org/en/latest/user/advanced-topics/disposable-customization.html#open-a-link-in-a-disposable-based-on-a-non-default-disposable-template-via-command-line-from-app-qube) and [policy argument format](https://github.com/QubesOS/qubes-core-qrexec/blob/main/qrexec/policy/parser.py#L103-L121).

```text
qubes.OpenURL   +  chat  @dispvm:web-dvm     ask
qubes.OpenURL   +  chat  @dispvm:video-dvm   ask
qubes.OpenInVM  +  chat  @dispvm:viewer-dvm  ask
qubes.OpenInVM  +  chat  @dispvm:web-dvm     ask
```

If **Media** points to a different template, adjust both the URL and file policy for that destination. A denial, missing helper or unrecognized file type leaves the item closed. No fallback opens it locally. Try a public URL and a harmless PDF, check the disposable’s name and network provider in Qubes Manager, then test denying a request. Matty reports immediate failures. After 15 seconds the transfer may still be waiting for Qubes or for the viewer to close.

In the exported `settings` object, `disposableLinks` is the master switch. The keys `qubesWeb`, `qubesMedia`, `qubesYouTube` and `qubesDocuments` accept `@dispvm`, `@dispvm:template-name` or a bare name. An empty string uses the initial destination in the table. These names are visible in public exports. `showThreadReplies` controls the main chat layout and defaults to true.

## Configuration and isolation

The login option belongs to each app qube. After signing in, use **Settings → Sessions and storage → Start minimized and reconnect at desktop login**. It needs a saved session, a working wallet and a session that runs XDG autostart. It does not start a qube. The option stays out of the template editor and public exports. The packaged login entry exits before starting Qt or reading the wallet unless this user has opted in and has a session to resume.

- Settings load in order from built-in defaults, `/etc/xdg/matty-plasma/defaults.json`, an optional `--defaults PATH` file and then `$XDG_CONFIG_HOME/matty-plasma/settings.json` (normally under `~/.config`). Each later file supplies the complete server list and overrides individual settings. Personal changes save a full snapshot. Existing personal settings can therefore retain earlier defaults. Import a new public file to replace that snapshot. These are defaults, not a mandatory security policy.
- Duplicate server addresses, malformed pins and embedded URL credentials are rejected. So are unknown fields in a defaults file. In personal settings they stay as they are. The editor exports neither session tokens nor Mumble passwords. A template administrator can validate a file without a GUI. Public configuration is readable by other users of that template.
- On detecting Qubes, built-in defaults hide notification previews, turn off WebRTC, remote GIFs, wallet storage and automatic sign-in and enable cross-qube routing. Confirm links before opening. [Qubes disposable documentation](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-use-disposables.html) describes disposable qubes and their setup. GitLab authentication uses a temporary browser in the current qube. Giphy is off by default.
- All network actions still depend on the app qube's routing and firewall. Direct Mumble uses a separate outbound TLS connection to the configured endpoint on TCP 64738 by default. It requires a deliberate join and works independently of the WebRTC setting. The optional plugin bridge and live video require WebRTC and direct media connectivity. Disable those on networks that must avoid peer connections. A proxy or VPN on another machine does not automatically cover an app qube.
- Microphone access must be available to the app qube for speech. Leave it detached for listen-only use. Mute is the initial state for both voice paths. Switching servers or closing to the tray keeps calls and playback running. An open microphone continues to send to the original server. Use **Leave** or quit before switching security contexts. For isolation between servers, use separate app qubes.
- A saved Mumble address makes the built-in client the default for eligible panel joins in that app qube. The app never tries the WebRTC bridge after a failed direct join. Allow the chosen Mumble endpoint separately. Keep the microphone detached when only listening.
- Ctrl+V inside the composer reads the app qube’s local clipboard on demand. Check the target channel and file names or image preview before choosing Upload. The normal Qubes transfer step between qubes stays under your control.
- For multiple servers, sign in from **Servers → Add or manage servers** in the app qube. Each signed-in origin needs its own permitted Mattermost HTTPS and WebSocket path. If your accounts must be isolated from one another, use separate app qubes. All connections inside one Matty process share the same qube routing, clipboard and trust boundary.
- With saved sessions and automatic sign-in enabled, Matty restores the signed-in servers using the Secret Service wallet in the app qube. The private last-session marker lists successfully saved origins, with the last foreground server first. It is never included in template exports. The previous single-site marker still works. A template address alone never authorizes a connection. There is no plaintext token fallback. Optional recent history uses AES-GCM with a random key in the wallet. It stores a maximum of 400 recent posts from each of up to 200 conversations per account in `$XDG_CACHE_HOME/matty-plasma`. Attachments saved explicitly to disk are ordinary local files. Avoid enabling saved sessions and caching in disposable workflows.

Tested on Fedora 45 with isolated settings, blocked app transport, a loopback server and a separate enforcing guest with no network adapter. The guest used an X11 display, a simulated Qubes marker and a file under `/etc/xdg`. Where SELinux is disabled by the qube configuration, Matty can run but has no SELinux confinement. Do not change global enforcement to run Matty. A real Qubes TemplateVM/AppVM pair, qrexec policy, disposable launches and microphone attachment still need a Qubes-host test.

## Offline chat preferences

The template editor can set `sendTyping`, `showTyping`, `compactMessages`, `enterToSend`, `linkPreviews` and `sendGifsImmediately` as booleans. Use a built-in emoji name such as `heart` for `doubleTapReaction`. The example disables sending typing events and preview cards. Pending posts, recent emoji, and the voice output selection are excluded from template exports.

Use **Settings → Chat → Quick reactions** to pin up to six built-in emoji offline. In a defaults file, set `settings.quickReactions` to an array of distinct emoji names. For example, `["rocket", "", "+1"]` pins the first and third positions. Empty strings and omitted positions leave room for the double-click reaction and recent emoji. An empty array restores all automatic positions.

In the app qube, **This account** can override individual positions with built-in or custom server emoji. **Unpin** restores the shared choice or automatic suggestion. The app saves these account preferences in the local settings file even when session storage is disabled. It associates them with a particular server and user, using the emoji ID for custom choices. Removing the server clears those pins. Only **All servers** choices are included in exported defaults.

The double-click or double-OK shortcut also accepts a server emoji in the app qube. This choice is stored by account and emoji ID in the personal settings file. Removing the server clears it. Template exports retain only the built-in `doubleTapReaction` default. Choosing a built-in emoji updates this default and clears the active account’s server emoji choice.

## Optional integrations in an app qube

- [Encrypted outbox](cache.md#offline-outbox) needs both the wallet and encrypted history. The public preference `keepOutbox` defaults to false. Posts waiting for the first connection can be sent when it returns. Recovered posts always need review.
- [UnifiedPush](push.md) is set up after sign-in in the app qube, never in a TemplateVM. The distributor uses the same session bus. No extra qrexec policies or inter-qube listeners are installed.
- [Connected accounts](guide.md#connect-twitch-steam-and-hytale) cannot be connected from Matty while links open in another qube, because a sign-in cannot come back from there. Matty shows them and leads to the server's website instead.
- [Embedded Twitch](twitch.md) starts off. Disposable links override `embedTwitch`. Leave disposable links on for external browsing in a separate qube.
- Sharing works within a qube. Review files after transferring them to the destination qube through the usual Qubes flow. No cross-qube clipboard or filesystem access is added.
- Mumble reconnects only after an established call drops. It does not start from a saved address alone and it keeps the microphone muted after reconnecting.

## Voice privacy and the lock screen

The template setting `lockControls` defaults to false in Qubes. Enabling it in an app qube works only with a compatible locker and media service on that qube’s own session bus. Matty has no connection to the dom0 lock screen. Permission to unmute while locked cannot be saved in the template. The template editor starts neither the call service nor an audio monitor.

A virtual audio device can hide physical headphone changes from the app qube. If the qube sees the headset or active port disappear, the normal [output protection](voice.md#when-headphones-disconnect) applies. For sensitive calls use Deafen before unplugging and detach the microphone when it is unnecessary.
