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

**Output** selects a device for incoming direct Mumble speech and call sounds. It follows the system default until you choose another output. The app preserves the decoder, microphone state and connection when changing outputs. Disconnecting the selected device sends voice to the current system default, which may be speakers. Leaving clears the choice. The plugin bridge uses its own audio route.

If an established connection drops, **Cancel reconnect** in the Mumble dialog or **Leave** in the call strip stops the retries. Matty waits 1, 2, 5 and 10 seconds between attempts. A stable connection of at least 30 seconds resets the limit. Each attempt rechecks the owner, original TLS endpoint, fingerprint and selected room. An interrupted channel move targets the requested room. Microphone and push-to-talk turn off immediately and stay off after the connection returns. Deafen and output choices are preserved. A first join failure, removal, invalid credentials, certificate problem, revoked access, mismatched room or owner sign-out ends the attempt. Saving a configuration or opening the app never starts voice.

This is a small Mumble 1.4-compatible client. It tunnels Opus frames in the TLS connection over TCP. It uses no separate UDP connection. TCP packet loss can increase voice latency. It supports username/password, server certificate pins, 48 kHz mono capture and up to 16 simultaneous remote speakers. It has no client-certificate identity management, native UDP transport, ACL editor, whisper targets or direct-mode echo canceller. Use headphones. Servers requiring a registered client certificate will refuse this mode.

A local end-to-end check is available with `python3 tools/check_mumble.py /path/to/mumble-server`. It runs a disposable localhost Murmur server with an ephemeral certificate and test clients. It uses a simulated plugin roster with WebRTC disabled. The test checks a bad certificate pin, a password retry, a direct panel join into a non-root room, initial mute, 100 synthetic Opus frames across four workspace switches on the same connection, decode, a dropped socket and muted reconnect on the originating account, moving to root, deafen and room revocation. It also joins the starting room directly and checks mute on the second client. [Murmur 1.4.287](https://github.com/mumble-voip/mumble/blob/v1.4.287/src/murmur/Messages.cpp#L355-L389) omits channel zero from the initial profile. Matty recognizes that default only for a named self record in the initial roster. A later partial update cannot confirm that move. The test does not open a hardware microphone. The [Mumble protocol definitions](https://github.com/mumble-voip/mumble/blob/v1.4.287/src/Mumble.proto) and generated Python definitions are distributed with their [BSD license](../matty/Mumble-LICENSE).

## Optional Matty Plugin bridge

With WebRTC enabled, open **Voice** in the Matty panel. If the panel shows a direct host, choose **Use bridge** first. Then select **Join muted**. The first connection replaces any active Matty voice session for this account, including one on Android. Switch the mic on with **Unmute**. **Deafen** turns off both directions. Moving channels and reconnecting both return the microphone to mute. The call stays active when you switch back to chat. **Leave** stops the local audio process immediately and asks the plugin to close its Mumble session.

Use Plasma’s Audio Volume controls to choose audio devices. The app uses the PulseAudio interface provided by Fedora’s PipeWire setup. The plugin and the Mumble server must both permit speaking. When the server mutes or suppresses you, the local capture source stops. If the server delays lifting your mute for two seconds, you can retry.

### Access and network

- Matty Plugin 4.3 or later needs Mumble and talking from Matty enabled. A viewer with linked or guest viewing access can join if the server advertises `voice.talk` as `on`. The client displays the server’s reason when available. Hardware attestation rules can restrict access.
- The authenticated HTTPS session exchanges the offer and answer. Only the media process receives the SDP answer. The media process gets no Mattermost session token. Its WebRTC transport uses IPv4 UDP to the addresses in the answer and advertises local IPv4 ICE candidates to the server. It uses no external STUN or TURN service and disables UPnP. A browser proxy cannot carry this UDP traffic.
- Qubes installations start with WebRTC disabled by default. Keep it off in offline, proxy-only or IP-sensitive environments. If you enable it in an AppVM, ensure its network policy permits the plugin’s UDP endpoint. Receiving audio and granting microphone access are separate decisions. Joining muted never opens the capture device.
- Voice uses Opus, four receive slots, an RFC 6464 audio-level extension and a single ordered data channel named `voice`. The app requests noise suppression, gain control and echo cancellation through GStreamer’s WebRTC DSP. It displays the plugin’s speaking events and honors server-side mute state.
- The client retries a lost call up to four times with the microphone off. A kick, ban, session expiry, or replacement from another device ends the call. If a disconnect prevents the server from receiving a leave request, the plugin normally releases its held session within 45 seconds.

### Dependencies and checks

Use Fedora packages `python3-gobject`, `gstreamer1-plugins-base`, `gstreamer1-plugins-good`, `gstreamer1-plugins-bad-free`, `gstreamer1-plugins-bad-free-libs`, `libnice-gstreamer1`, `opus` and a PulseAudio-compatible audio server. Keep `matty/voice_peer.py` alongside `matty/voice.py`.

The unit tests in `tests/test_voice.py` use the plugin’s revision 4 fixtures. An optional developer check runs the client against the plugin’s Go offer validator and Pion settings on loopback. Run `python3 tools/check_voice.py /path/to/matty-plugin` with that checkout’s Go toolchain available. Go can fetch the pinned module dependencies when they are missing. Audio is synthetic and the test never opens a microphone or speaker. It checks the incoming state message, outgoing speech levels and mute, and the return mix.

This check does not exercise a live Mattermost login, Mumble permissions, routing through a Qubes firewall, microphone hardware or acoustic echo cancellation. Check those with a second participant before relying on voice.

The four UI sounds come from Matty’s `app/src/main/res/raw/voice*.wav`. The fixtures come from Matty Plugin’s `contract/fixtures`. Both repositories use the Unlicense.
