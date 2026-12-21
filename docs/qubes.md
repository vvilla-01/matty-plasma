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

## Configuration and isolation

The login option belongs to each app qube. After signing in, use **Settings → Sessions and storage → Start minimized and reconnect at desktop login**. It needs a saved session, a working wallet and a session that runs XDG autostart. It does not start a qube. The option stays out of the template editor and public exports. The packaged login entry exits before starting Qt or reading the wallet unless this user has opted in and has a session to resume.

- Settings load in order from built-in defaults, `/etc/xdg/matty-plasma/defaults.json`, an optional `--defaults PATH` file and then `$XDG_CONFIG_HOME/matty-plasma/settings.json` (normally under `~/.config`). Each later file supplies the complete server list and overrides individual settings. Personal changes save a full snapshot. Existing personal settings can therefore retain earlier defaults. Import a new public file to replace that snapshot. These are defaults, not a mandatory security policy.
- Unknown fields, duplicate server addresses, malformed pins and embedded URL credentials are rejected. The editor exports neither session tokens nor Mumble passwords. A template administrator can validate a file without a GUI. Public configuration is readable by other users of that template.
- On detecting Qubes, built-in defaults hide notification previews, turn off WebRTC, remote GIFs, wallet storage and automatic sign-in and route web links to `/usr/bin/qvm-open-in-dvm`. If that program is unavailable the link stays closed. Confirm links before opening. [Qubes disposable documentation](https://doc.qubes-os.org/en/latest/user/how-to-guides/how-to-use-disposables.html) describes disposable qubes and their setup. The helper is for external links. GitLab authentication uses a temporary browser in the current qube. Giphy is off by default.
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
- [Embedded Twitch](twitch.md) starts off. Disposable links override `embedTwitch`. Leave disposable links on for external browsing in a separate qube.
- Sharing works within a qube. Review files after transferring them to the destination qube through the usual Qubes flow. No cross-qube clipboard or filesystem access is added.
- Mumble reconnects only after an established call drops. It does not start from a saved address alone and it keeps the microphone muted after reconnecting.

## Voice privacy and the lock screen

The template setting `lockControls` defaults to false in Qubes. Enabling it in an app qube works only with a compatible locker and media service on that qube’s own session bus. Matty has no connection to the dom0 lock screen. Permission to unmute while locked cannot be saved in the template. The template editor starts neither the call service nor an audio monitor.

A virtual audio device can hide physical headphone changes from the app qube. If the qube sees the headset or active port disappear, the normal [output protection](voice.md#when-headphones-disconnect) applies. For sensitive calls use Deafen before unplugging and detach the microphone when it is unnecessary.
