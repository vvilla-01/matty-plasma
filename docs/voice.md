# Voice

## Join from the plugin panel

Choosing a sidebar room opens the Voice tab and focuses its join button. Saving a server never starts a call.

| Configuration for the current Mattermost site | What the panel does |
|---|---|
| Mumble address saved | Opens the built-in Mumble client, even when WebRTC is off |
| Address saved and **Use bridge** chosen | Uses the plugin bridge until you choose **Use direct**, leave this account or change the address |
| No address saved | Offers the bridge when WebRTC is allowed, otherwise offers Mumble settings |
| Direct connection fails | Shows the error. No automatic fallback or microphone activation |
| Connected to another Mumble endpoint | Asks you to leave that call before joining from this panel |

The panel follows the plugin's channel list, account restrictions and `voice.talk` permission. A server may publish a roster and disable joining. The plugin does not give the app its private Mumble credentials. Save a reachable host for the same Mumble service in the server editor or **Mumble → Save address**. Clear the host and pin to remove this default.

The first direct login uses your Mattermost username with an empty password. Matty asks for a separate Mumble username and password if the name is rejected, already in use or protected. No Mattermost session token, Mattermost password or plugin token is sent to Mumble. A password-protected call keeps its separate Mumble password in memory to reauthenticate during a network interruption. Leaving or ending the call clears it. It is never stored in preferences, templates, history or the wallet.

A server login can briefly place you in its starting channel before the move. Matty blocks playback and capture until the selected channel is confirmed. It checks the ID, name and visible parent, even for root channel zero or duplicate names. A mismatched room, rejected initial move or missing confirmation ends that attempt. Moves use the existing connection and stop microphone capture.

## Standalone Mumble

Select **Mumble** in the sidebar. This embedded client uses Qt Network, Qt Multimedia and libopus. It requires no separate Mumble application, plugin bridge or WebRTC port. A Mattermost session makes the sidebar available. Joining Mumble is a separate action. The app does not extract the plugin's private Mumble endpoint, reuse its password or send your Mattermost token to Mumble.

Enter a hostname or `host:port`, your Mumble username and, when needed, your Mumble password. The default port is 64738. For a server with a self-signed certificate, obtain its SHA-256 leaf certificate fingerprint from the administrator over a trusted channel. An entered pin is checked even when system trust succeeds. The client refuses a changed pin. **Remember address and fingerprint** persists only those public fields for this Mattermost server. You can prepare them in the template editor.

**Join muted** connects to the server's initial room. Use the channel tree to move. The roster follows joins, leaves, speech and mute changes. **Unmute** captures the default microphone until you mute, deafen, move, lose the call or leave. The optional **Push to talk** checkbox switches back to mute and opens the microphone while F8 is held with Matty active. Releasing F8 or leaving the window stops that capture. Other Mumble users see push-to-talk participants as available to speak between key presses. The top strip keeps controls available while you chat. Switching servers retains the original connection and microphone state. Use the server name to return to the call. Leave the current call before joining another direct or bridge call.

**Output** selects a device for incoming direct Mumble speech and call sounds. It follows the system default until you choose another output. Choosing a different connected device keeps the decoder, microphone state and connection. Leaving clears the choice. The plugin bridge also offers **Output** when the local PipeWire-Pulse service and Qt expose matching devices. On TV, use Up and Down to highlight a device, then OK to switch. **System default** resumes following Plasma. A call on a different server keeps its choice.

Matty listens for device and jack changes while audio is active. It checks the current default against the local sink list, matches stable IDs before display names and rechecks after a burst of changes. This handles Qt still reporting an old default. The bridge sends the selected local sink name to its worker and reapplies it on reconnect. These controls do not change the system default or the microphone input. If Matty cannot query a local Pulse socket, direct voice uses Qt and the bridge follows the audio service.

## Soundboard

On a server with a soundboard in its Matty Plugin, **Soundboard** appears in the panel's **Voice** tab and in the call bar once you are in a voice channel there and your stream account is linked. It also appears if you joined Mumble with another program. The plugin plays the sound into your channel, so everybody there hears it, and you hear it through the call. The line on top says why a sound can't be played now, such as a wait after the last one. Sounds are added in Matty on Android or in the web panel.

On the desktop, a sound can have a keyboard shortcut. Choose the keyboard icon on the sound, or right-click it and choose **Set shortcut…**. Plasma then asks for the keys. The shortcut works in every program, also in a full-screen game. It plays only while you are in voice on that server and Matty is running. When you leave voice, the keys do what they did before. With shortcuts on several servers, Plasma keeps the keys of all of them for Matty while you are in voice on any. **Change shortcut…** and **All shortcuts…** open Matty's page in System Settings, and **Remove shortcut** forgets one. Shortcuts belong to your account on that server, and stay when Matty restarts. After a restart they work once that server was open. They need Plasma's desktop portal, which the package installs, and Matty has to be started from Plasma's application menu or at login. A Matty that was started in a terminal, by sharing a file or by your browser at the end of a sign-in says so.

## Moving between networks

Matty listens to [Qt’s local network information](https://doc.qt.io/qt-6/qnetworkinformation.html) in a regular session. It coalesces short bursts of events. On a reported disconnection an established call releases capture, clears speaking indicators and waits for a new route. A return or a known transport change such as Wi-Fi to Ethernet can trigger a muted rejoin immediately. If no return notification arrives, the existing retry mechanism takes over after a minute. A server-imposed wait still applies. Leave cancels a pending rejoin.

The original account and room are checked again. A switch between two Wi-Fi networks may look unchanged to Qt. A qube may see only its virtual adapter. Matty retains its ordinary socket timeout and retry behavior where network information is unavailable. The offline template editor and demo skip this monitor.

## Lock screen call controls

In **Settings → Voice and video** choose **Control calls from the Plasma lock screen**. Fedora enables it by default. Qubes starts with it off. This setting applies to both voice paths, including a call on another server.

On Plasma Desktop, allow media controls in KDE’s screen locking settings. The stock lock screen shows Matty through its [MPRIS media controls](https://specifications.freedesktop.org/mpris/latest/Player_Interface.html). Plasma Bigscreen 6.8.4 has no media row on the password screen. Use the remote’s media keys when they are mapped to Plasma’s media shortcuts. The D-pad and OK still belong to the password dialog. Other media players can take priority.

| Control | Effect on Matty while locked |
|---|---|
| Pause or the center button when the mic is on | Immediately mute the microphone, including a pending bridge unmute. Listening continues. |
| Next twice or Stop twice | Leave the call or cancel a reconnect. Press twice within four seconds, at least 350 ms apart. |
| Play twice when muted | Unmute only with permission for this call and lock. The same confirmation interval applies. |

To allow unmuting, join a call, then choose **Allow Play twice to unmute on next lock** under **Voice and video**. Anyone with access to the remote, lock screen or session bus could then unmute the mic while locked. You can revoke this permission before locking. It expires on unlock, leaving, loss of call connection, deafen, push to talk or a server mute. The choice stays in memory and is excluded from all defaults. Unlocking leaves an already open mic on. Locking by itself does not change hands-free microphone state.

Matty publishes only generic call status and hints while the session reports a lock and the call is active. The server, channel, usernames and chat content stay out of the media row. Unlocking removes the row. No session bus or locker means no lock-screen actions. Matty never requests a lock or unlock or changes KDE’s configuration.

## When headphones disconnect

When Matty detects loss of the call's headphones, it stops microphone capture, turns off incoming voice and cancels call sounds. Direct Mumble also disarms push to talk. The call stays connected and shows **Deafened**. Check the output device before choosing **Enable audio**. That restores listening only. Choose **Unmute** or re-enable push to talk separately when ready to speak. On Bigscreen use the directional buttons and OK in the voice panel.

Both direct Mumble and the plugin bridge keep audio off through a reconnect. Plugging headphones back in does not resume a silenced call. If you have explicitly selected a device in either call mode, changing a different system output leaves the call alone. When the selected device disappears, the output picker returns to **System default**.

A lost default headset also mutes active clips, WHEP, chat videos and the embedded Twitch player. A pending Twitch launch is canceled. Use the player’s **Unmute** action, or the one in its bar, when ready. Matty watches Qt audio devices and, where available, local PipeWire-Pulse events through `pactl` from `pulseaudio-utils`. It checks the active analog jack as well as device names and form factors. A change from a private route to speakers triggers protection even if you changed the system default manually. Bluetooth audio is treated conservatively as private. The app leaves the system volume and device selection untouched.

Protection depends on the audio system reporting the change and identifying the device or port. A generic audio adapter or a virtual output inside a qube may hide a physical unplug. Undetected changes can route speech to speakers, and audio already buffered may play before the event arrives. For a sensitive conversation, use **Deafen** before changing cables or devices.

If an established connection drops, **Cancel reconnect** in the Mumble dialog or **Leave** in the call strip stops the retries. Matty waits 1, 2, 5 and 10 seconds between attempts. A stable connection of at least 30 seconds resets the limit. Each attempt rechecks the owner, original TLS endpoint, fingerprint and selected room. An interrupted channel move targets the requested room. Microphone and push-to-talk turn off immediately and stay off after the connection returns. Deafen and output choices are preserved. A first join failure, removal, invalid credentials, certificate problem, revoked access, mismatched room or owner sign-out ends the attempt. Saving a configuration or opening the app never starts voice.

This is a small Mumble 1.4-compatible client. It tunnels Opus frames in the TLS connection over TCP. It uses no separate UDP connection. TCP packet loss can increase voice latency. It supports username/password, server certificate pins, 48 kHz mono capture and up to 16 simultaneous remote speakers. The names of rooms and people can have 512 characters. A server that sends a longer one ends the call. It has no client-certificate identity management, native UDP transport, ACL editor, whisper targets or direct-mode echo canceller. Use headphones. Servers requiring a registered client certificate will refuse this mode.

A local end-to-end check is available with `python3 tools/check_mumble.py /path/to/mumble-server`. It runs a disposable localhost Murmur server with an ephemeral certificate and test clients. It uses a simulated plugin roster with WebRTC disabled. The test checks a bad certificate pin, a password retry, a direct panel join into a non-root room, initial mute, 100 synthetic Opus frames across four workspace switches on the same connection, decode, a dropped socket and muted reconnect on the originating account, moving to root, deafen and room revocation. It also joins the starting room directly and checks mute on the second client. [Murmur 1.4.287](https://github.com/mumble-voip/mumble/blob/v1.4.287/src/murmur/Messages.cpp#L355-L389) omits channel zero from the initial profile. Matty recognizes that default only for a named self record in the initial roster. A later partial update cannot confirm that move. The test does not open a hardware microphone. The [Mumble protocol definitions](https://github.com/mumble-voip/mumble/blob/v1.5.939/src/Mumble.proto) and generated Python definitions are distributed with their [BSD license](../matty/Mumble-LICENSE).

## Optional Matty Plugin bridge

With WebRTC enabled, open **Voice** in the Matty panel. If the panel shows a direct host, choose **Use bridge** first. Then select **Join muted**. The first connection replaces any active Matty voice session for this account, including one on Android. Switch the mic on with **Unmute**. **Deafen** turns off both directions. Moving channels and reconnecting both return the microphone to mute. The call stays active when you switch back to chat. **Leave** stops the local audio process immediately and asks the plugin to close its Mumble session.

Use Plasma’s Audio Volume controls to change the system default or the microphone. The app uses the PulseAudio interface provided by Fedora’s PipeWire setup. The plugin and the Mumble server must both permit speaking. When the server mutes or suppresses you, the local capture source stops. If the server delays lifting your mute for two seconds, you can retry. These calls need a sound server on this computer, so an address of another one in `PULSE_SERVER` ends them with a message.

### Access and network

- Matty Plugin 4.3 or later needs Mumble and talking from Matty enabled. A viewer with linked or guest viewing access can join if the server advertises `voice.talk` as `on`. The client displays the server’s reason when available. Hardware attestation rules can restrict access.
- The authenticated HTTPS session exchanges the offer and answer. Only the media process receives the SDP answer. The media process gets no Mattermost session token. Its WebRTC transport uses IPv4 to the addresses in the answer, over UDP or, where the server offers it from Matty Plugin 4.8, an outgoing TCP connection, and advertises local IPv4 ICE candidates to the server. It uses no external STUN or TURN service and disables UPnP. A browser proxy cannot carry this traffic.
- Qubes installations start with WebRTC disabled by default. Keep it off in offline, proxy-only or IP-sensitive environments. If you enable it in an AppVM, ensure its network policy permits the plugin’s voice port. Receiving audio and granting microphone access are separate decisions. Joining muted never opens the capture device.
- Voice uses Opus, four receive slots, an RFC 6464 audio-level extension and a single ordered data channel named `voice`. The app requests noise suppression, gain control and echo cancellation through GStreamer’s WebRTC DSP. It displays the plugin’s speaking events and honors server-side mute state.
- The client retries a lost call up to four times with the microphone off. A kick, ban, session expiry, or replacement from another device ends the call. If a disconnect prevents the server from receiving a leave request, the plugin normally releases its held session within 45 seconds.

### Dependencies and checks

Use Fedora packages `python3-gobject`, `gstreamer1-plugins-base`, `gstreamer1-plugins-good`, `gstreamer1-plugins-bad-free`, `gstreamer1-plugins-bad-free-libs`, `libnice-gstreamer1`, `opus` and a PulseAudio-compatible audio server. Keep `matty/voice_peer.py` alongside `matty/voice.py`.

The unit tests in `tests/test_voice.py` use the plugin’s revision 4 fixtures. An optional developer check runs the client against the plugin’s Go offer validator and Pion settings on loopback. Run `python3 tools/check_voice.py /path/to/matty-plugin` with that checkout’s Go toolchain available. Go can fetch the pinned module dependencies when they are missing. Audio is synthetic and the test never opens a microphone or speaker. It checks the incoming state message, outgoing speech levels and mute, and the return mix.

This check does not exercise a live Mattermost login, Mumble permissions, routing through a Qubes firewall, microphone hardware or acoustic echo cancellation. Check those with a second participant before relying on voice.

The four call sounds come from Matty’s `app/src/main/res/raw/voice*.wav`. The fixtures come from Matty Plugin’s `contract/fixtures`. Both repositories use the Unlicense. The six separate Bigscreen navigation sounds are original PCM cues generated with `tools/generate_ui_sounds.py`. They follow the default audio output and stay quiet while a call is deafened.
