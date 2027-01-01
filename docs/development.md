# Developing Matty Plasma

This is an independent desktop project. No remote is required to build it. Android, plugin and desktop can be kept in separate sibling checkouts.

## Fedora 45 environment

Use the distribution's Qt bindings so Kirigami, KDE controls and Plasma Bigscreen use matching Qt libraries.

```sh
sudo dnf install python3-pyside6 python3-gobject python3-cryptography python3-protobuf \
  qt6-qtdeclarative qt6-qtsvg qt6-qtimageformats qt6-qtwebsockets qt6-qtmultimedia qt6-qtwebengine \
  kf6-kirigami kf6-syntax-highlighting kf6-qqc2-desktop-style kf6-knotifications breeze-icon-theme \
  libsecret libseccomp xdg-dbus-proxy openssl opus python3-onnxruntime python3-numpy /usr/bin/ffmpeg /usr/bin/ffprobe gstreamer1-plugins-base gstreamer1-plugins-good \
  gstreamer1-plugins-bad-free gstreamer1-plugins-bad-free-libs libnice-gstreamer1
./matty-plasma --demo
```

Two more packages are optional. `openh264` from Fedora’s Cisco repository encodes H.264 without a graphics card. It replaces `noopenh264`, a stand-in that FFmpeg lists as an encoder although it always fails. `kf6-kimageformats` writes AVIF for the server’s test.

Plasma Bigscreen provides the optional `org.kde.bigscreen` components. Install `plasma-bigscreen` for the TV shell. The desktop uses the OS icon theme and Qt controls. The Fedora Bigscreen startup script sets `PLASMA_PLATFORM=mediacenter`, `PLASMA_DEFAULT_SHELL=org.kde.plasma.bigscreen` and `QT_FILE_SELECTORS=mediacenter`. Auto mode checks those and the desktop session names. An explicit layout wins. Merely installing Bigscreen does not activate TV mode. Codec availability varies by installation. GStreamer needs a suitable video decoder for the live source. Qt Multimedia handles chat video and clips.

For the user-local install on the development machine, the launcher also looks under `~/.local/share/matty-plasma/runtime` for private Fedora dependencies. They were extracted from signature-checked Fedora RPMs. They are outside the source archive and only used for the development tree and per-user launcher. The system RPM uses normal distro dependencies. Do not mix independent pip builds of Qt with the system's KDE libraries.

## Plasma launcher and taskbar

The launcher ID, Qt desktop file, X11 class, application name and named theme icon use `ceo.villa.MattyPlasma`. The app requests the named icon with the bundled SVG as fallback. The installer writes an absolute SVG path for the main launcher icon so Plasma’s application list and search work even after a cached lookup failure. Both installation paths include hicolor SVG and PNG assets. If the launcher artwork changes, regenerate the PNG files with `python3 tools/export_icons.py`. A user-local install refreshes the Plasma service cache when available. Run `kiconfinder6 ceo.villa.MattyPlasma` to check icon discovery.

## Code map

- `timeline.py` supplies decorated posts to the Qt view. Check date separators across page boundaries and ensure arrivals leave the selected post in place while reading. Compare frame intervals under the same Qt backend and window size.
- `reactions.py` fills six quick reaction slots. Test missing and renamed custom emoji, account switches during selection and a template export with no local account pins.
- `PluginPlayer.qml` keeps a neutral focus target on the video. Test Back during load and while playing, then replay from the card. `tools/check_continuity.py` also covers switching servers, the trim offset, replay at the end and release of the original media buffer.
- `audience.py` makes the counts, the order and the words of who is watching a stream from the plugin's `watchers`, `others` and `viewers`, with the same counts as Android's `StreamFacts.kt`. `Watchers.qml` is the button with the faces and `WatcherList.qml` the list behind it, both for a remote. Every answer of the server makes the cards of `PluginPanel.qml` anew, so the focus is put back inside them, and a callback must not belong to a card. `tests/test_audience.py` goes through all of it by remote while people come and go.
- `WheelScroll.qml` scrolls every list and page of the desktop layout. Put `WheelScroll { view: list }` inside each new `ListView`, `GridView` or `Flickable`, or `WheelScroll { area: page }` inside a `ScrollView` with an explicit `contentHeight`. `tests/test_scrolling.py` fails if one is missing. Qt's Wayland plugin gives a plain wheel click a `pixelDelta` of 15 and no phase, which the offscreen platform and XCB do not, so test wheels with such events or in a real Wayland session. A layer above the dialogs must not be enabled while it lets input through, because Qt then gives the wheel to nobody.
- Colors of the desktop come from Kirigami's sets in `Main.qml`: `ui.bg` is View, `ui.panel` is Window and `ui.head` is Header. Never derive one of them from another, because each scheme has its own steps. Kirigami reads no colors for a hidden item, so the three helpers there are visible and draw nothing. `scheme.py` lends the colors of Light, Dim and OLED to KDE's controls and title bar as a color scheme file, and takes them back for System. It also takes them back for a moment after a change in System Settings, because only then does the palette have the accent of the desktop.
- `HeadStrip.qml` is the top of a column on the desktop, `ui.headHeight` high with one line at its lower edge. Give one to every new column and to the separators between columns, so that the line has no steps. `matty/toolbar.py` asks Qt for the height of a toolbar such as Dolphin's, so what stands in the strip has to fit one line and buttons of 34 pixels. `ui.edge` is the color of a line between two columns and `ui.headEdge` of the one below the strip, mixed as KDE's widgets do it. `ui.line` is for everything inside a column.
- `CompletionList.qml` is the list above the chat bar on the desktop. It never has the focus: the chat bar passes the keys on (`steer` in `Chat.qml`). `client.matches` finds the rows and marks the one that Enter takes. `ui.stripe` is the ground of every other row, KDE's alternate background of a view.
- Icons on the desktop are KDE's. `ui.barIcon` is the size of one that stands alone in a bar, as `ActionIcon.qml` has it, and `ui.smallIcon` of one beside words. Kirigami paints any other size in the next smaller one of KDE's. `SystemIcon.qml` takes the kind of an icon that is drawn in one ink, because the colored kind becomes a blot in one ink. `MediaGlyph.qml` uses it in a window and draws its own icons on Bigscreen. `SheetCross.qml` closes a dialog that has nothing to save. A `MultiEffect` with a mask needs `maskThresholdMin: .5` and `maskSpreadAtMin: 1`, or its edge gets steps. `tests/test_desktop_look.py` checks all of this.
- `ChatTurn.qml` scrolls the next chat in on the desktop. `TimelineModel` keeps the rows of the chat that closes until the window has a picture of them. The software backend cannot take one, so look at the motion with OpenGL.

- `matty/__main__.py` initializes Qt, QML, tray integration and remote navigation. `matty/qml` contains the workspace, TV controls, dialogs and views.
- [Qt 6.12.1](https://github.com/qt/qtbase/blob/v6.12.1/src/gui/platform/unix/qdesktopunixservices.cpp#L394-L480) can send two [desktop portal registrations](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.host.portal.Registry.html) if the service appears while its first request is pending. Ask the session bus to [start the portal](https://doc.qt.io/qt-6/qdbusconnectioninterface.html#startService) before creating `QApplication`. Leave registration to Qt. Activation and waiting for Qt's direct startup watchers share one 500 ms deadline. Keep dump protection in the `finally` block before loading keys.
- When testing a cold portal on X11 and Wayland, expect one `Registry.Register` per Matty connection even with a delayed reply. Also test a missing service and a stalled reply. Set `QT_MESSAGE_PATTERN='%{pid} %{appname} %{category}: %{message}'` before starting an isolated D-Bus session to distinguish Matty warnings from those emitted by KDE services. This holds for a run from source. The installed package refuses `Registry.Register` to the whole application, so Qt logs one refusal there. The portal knows the package by its systemd unit, `app-ceo.villa.MattyPlasma@….service`, from the menu and from autostart alike.
- [English prediction](prediction.md) uses packaged read-only word and context indexes. Regeneration is a developer step. No training data files or additional services are required at runtime.
- `TvHome.qml` has depth. The menu stays still, and the picture behind it leans away from the focus. The distance is in proportion to how far the focus is from **Open conversation**, where the picture is at home. Give a new part of the menu a `Pane`, which adds the frosted glass and the shadow. The glass shows one blurred copy of the picture, a quarter as wide and high and drawn only while something moves. The software backend, which the tests use, has no glass and no shadows, so look at those with OpenGL.
- `matty/keypad.py` normalizes native XKB codes and reads the [packaged English index](../matty/keypad-NOTICE.md) lazily. `TvKeypad.qml` handles pending input within the current editor. Check both stock RC-6 codes and a receiver mapped to ordinary digits, Enter, Escape and Backspace. Test a masked editor, moving the cursor and switching workspaces. The keypad needs no device permissions.
- Disable automatic input methods only for remote chat entry. Check that the input method flag returns when the number pad is off and survives read-only transitions during sends. At 960×540 the D-pad keyboard and suggestions must leave room for the draft.
- `normalization.py` sets the playback gain. Videos and live streams both measure decoded sound with [GStreamer level messages](https://gstreamer.freedesktop.org/documentation/level/index.html) upstream of the volume element, and target about −18 dBFS RMS, with fast attenuation, slow recovery and no amplification above unity. Hold the existing gain during silence. Exercise enabled, disabled and enabled again during muted, docked playback in `tools/check_continuity.py`.
- `reading.py` tracks visible replies independently of remote read receipts. Test deletes, updates, delayed delivery and history loads while partway up a thread. For the gallery, test media-key seeking, photo indicators, overlay visibility, touch paging and restoring focus.
- `client.py` manages application and conversation state. `network.py` scopes authentication to a selected server and invalidates outstanding callbacks when switching. `config.py` and `storage.py` keep public config and encrypted snapshots. `wallet.py` holds the entries in the desktop wallet. In the RPM it asks `wallet_worker.py`, which runs in its own domain, and a source checkout uses libsecret directly. `tests/test_wallet.py` uses a real Secret Service if `gnome-keyring` is installed. Never add a wallet name to the bus filter. `computer_key.py` holds the key that proves this computer. In the RPM only the wallet helper has it.
- `files.py` asks `files_worker.py` for every personal file, also in a source checkout. Never open, list or save a path from the application, because the RPM has no permission to. Take an `Opened` from `local_files.py`, which has a name and a descriptor for reading. Save through `desktop_files.save()`. `files_picker.py` and `TvPicker.qml` are the picker for a remote control, in a process of its own. `appearance.py` puts the desktop's colors and fonts where KDE's libraries look. `tests/test_files.py` uses a made-up portal, and `tests/chosen.py` stands in for the person in other tests.
- `sound_filter.py` stands between Matty and the sound server and knows each request of the PulseAudio protocol that Matty needs. A new kind of request must be added there. `tests/test_sound_filter.py` has a made-up server. Also try a change with PipeWire.
- `decoder.py` hands pictures and thumbnails to `decode_worker.py`, and `live.py` runs one `live_worker.py` per stream. `film.py` plays a whole video or clip through `play_worker.py`, which runs Qt's media player in the helper and sends pictures and samples when they are due. Test it with an event loop, because `QTest.qWait` keeps Python's lock and stops the thread that reads the helper. All workers call `confine.py` before touching foreign bytes, while they still have a single thread. `pictures.py` gives the finished pixels to QML. `emblem.py` asks for the picture of the TV home, once for each answer about access and after a failed connection, only while a page shows it. It is the one place where a server's SVG is drawn, by the helper. That has no fonts, so live text in a drawing ends it, and it starts again for the next picture. Never pass bytes from a server to `QImageReader`, `QImage.fromData` `QMediaPlayer`, or an `AnimatedImage` or `MediaPlayer` in the application, which `tests/test_decoder.py` checks. `session_access.py` and `selinux/bus.py` set up the filtered session bus. Add a call there before using a new D-Bus service, limited to one interface and object. A `talk` rule passes everything that the program behind the name offers, so keep it for Matty's own services and names meant for sandboxed programs.
- `extras.py` and `extra_admin.py` handle interactive integrations, profiles and admin workflows. On a television `ExtraAdmin.qml` shows somebody's account in `TvAccount.qml` and asks before a change in both layouts. `plugin_settings.py` edits the plugin's own settings from the description the plugin sends, so a new setting there needs no change here. `plugin.py`, `release.py` and `whep.py` implement the Matty Plugin panel and player.
- `composer.py` preserves emoji shortcodes in Qt text documents. `formatting.py` renders message parts, code and link cards. `paste.py`, `media.py` and `banner.py` handle clipboard review, the attachment gallery and profile banners.
- `audio_routes.py` reconciles Qt audio outputs with the local Pulse default and active ports. Test a rapid A/B/A switch with an explicit third output, a stale Qt default and a same-sink jack change. Check the actual receiving sink and microphone state as well as the picker label.
- `connectivity.py` coalesces Qt network changes and checks existing WebSockets. Exercise a handoff with the call owner in a different workspace, both sockets open, a playing clip and an outstanding retry. Verify that sign-out or a new identity cancels recovery.
- `upload_previews.py` queues one preparation at a time. `upload_preparation.py` checks the selected file identity before and after the read. `recording_compression.py` probes and transcodes supported recordings through seekable file descriptors. It tries H.264 on the GPU, H.264 in software and then VP9, each described by one `Attempt`. `image_compression.py` takes only sanitized images. `picture_encoding.py` holds the WebP and AVIF qualities. A completed preparation belongs to the original draft and account. `media_privacy.py` removes tags from existing encoded media and uses the same 16 random bytes per filename as Android’s `MediaNames.kt`. Run the recording, upload and privacy tests with FFmpeg and ffprobe present. Check both the upload and avatar multipart bodies. The chat upload budget comes from the current account’s `MaxFileSize` (bytes). The smaller byte budgets for clipboard images and video previews stay independent. Check that removing an item aborts its pending request and that a video frame arriving after navigation can only affect the original attachment. `profile_awards.py` maps server records to [packaged artwork](../matty/awards/README.md).
- `background.py` follows the active call and player across account changes, and the chat video, which belongs to the window. Test hiding, minimizing, locking, restoring and unmuting during the live timer. Clip downloads belong to the originating plugin object and must survive an account switch but end on logout.
- `routing.py` binds plugin channel IDs to the current account and its saved voice endpoint. `mumble.py` implements direct voice. `opus.py` decodes its voices in the helper for pictures. `voice.py` and `voice_peer.py` implement the separate optional plugin bridge, the latter in a helper of its own. `sdp.py` checks connection descriptions before GStreamer sees them.
- `soundboard.py` follows the plugin's soundboard and plays its sounds. `shortcuts.py` holds the keys for them through the [GlobalShortcuts portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.GlobalShortcuts.html), on a connection of its own that is open only while the reader is in voice. Plasma's list of keys is the only one, so Matty saves none. `my_stream.py` reads and saves the title, what is on and the clip switches of the reader's own stream. It asks for `/me` only with `key=no`, and only from plugin 4.11 on, because older ones would answer with the stream key. `stream_chat.py` keeps the chat of the stream that plays, for `StreamChat.qml`. The chat has no channel that the reader is a member of, so everything goes through the plugin's `/stream-chat` routes, and the lists of channels, the cache and the notifications never hear of it. Keep it that way: nothing of it may be written to disk, because the server deletes it with the stream. `Post.qml`, `Reactions.qml` and `ExpressionPicker.qml` serve both chats and ask their `room`, which is the client or the chat of the stream.
- `own_token.py` holds the bearer token that the server made for the reader, and `OwnToken.qml` shows it on the account page of `PluginPanel.qml`. It is a password: ask for it only after a press, keep it nowhere else, and never let it into a log, a notice, an error or the name of a test. The answer to `POST /me/publish-key` has the stream key in it, which is left unread. `streaming_blocks.py` and `StreamingBlocks.qml` are the administrators' list of whom they unlinked, and `stream_people.py` and `StreamPeople.qml` the page with everybody's stream, from the same answer. No token is in it. "Setting up streaming" in the plugin's `contract/README.md` has the fields, routes and refusals. The sentences are those of its web panel, most of them in `webapp/src/ownTokenLogic.ts`, those about unlinking in `webapp/src/memberLogic.ts` and those about everybody's streams in `webapp/src/streamsLogic.ts`, so change them there first. Qt's Wayland does not say that a window was minimized, only that it is no longer drawn, so `own_token.py` looks for that while the token is shown. `tests/test_own_token_page.py` goes through the page by remote, keyboard and mouse, with `tests/on_screen.py` to find what is on it.
- `linked_accounts.py` connects the reader's Twitch, Steam and Hytale accounts through their own browser, and `ConnectedAccounts.qml` is its page. The server makes the address and hands the answer back through `ceo.villa.mattyplasma:`, which `data/ceo.villa.MattyPlasma.Linked.desktop` gives to `matty-plasma --linked`. `share.py` passes it to the Matty that runs. Keep the two checks. An address is opened only if it is the service's own and ends at the server that was asked, and an answer goes only to the account whose sign-in has the same state and whose own server's page gave it back (`from`). Without the second, a hostile server could collect an answer that is good at another one. Never put an answer, a code or a state into a log, a notice or an error. "Connecting Twitch" in the plugin's `contract/README.md` has the routes.
- `planning.py` also says what a plan that was posted in a chat looks like: `posted()` takes the post's id and start, and the plugin's last answer. The server posts nothing else, so that nothing of a plan that was changed stays behind in a message. Its words and rules are those of Android's `PlanLogic.kt`. `SharedPostState.qml` has them for a post, with what the reader may do, and serves the card (`PlanCard.qml`), the message menu and the television's page (`TvPlan.qml`). `tests/test_plan_posts.py` goes through the card and the page.
- `free_times.py` reads when everybody is free, `work_hours.py` holds the form for when the reader is free themselves and `planning.py` the one for a plan. The first half of each is plain functions without Qt's objects, which take the time zone and the answer of the server. The server keeps when somebody is not free, as `shifts`, and Matty asks only when they are. `free_week.py` has the rules between the two, for the week to press and for exact times. `tests/test_free_week.py` goes through every case of the contract's `free-weeks.json` with them. The sentences and rules are those of "Work hours and free times" in the plugin's `contract/README.md`, the same in every client, so change them there first. Never write "work hours" or "busy" where somebody reads or hears it. `FreeTimesCard.qml` stands in the header of the list in `PluginPanel.qml`, on a television under the plans, with only its question above them while the reader is not counted. `HoursEditor.qml` and `PlanEditor.qml` are the sheets, `FreeWeek.qml` is the week in the first, and `ChoiceFace.qml` the face of whatever is chosen by pressing it. The week is one stop for **Tab**. `FormKeys.qml` moves a remote and the arrow keys through a sheet by where its controls are, also from one column to the other and to the buttons below. A sheet that opens again has already given the focus back to what had it last, with a reason of its own. `forceActiveFocus()` then changes nothing, so set `focusReason` for the ring and call `reveal()` for the scrolling, as `HoursEditor.qml` and `ExtraSheet.qml` do. `DayPicker.qml`, `TimePicker.qml` and `ZonePicker.qml` can serve other forms. In the demo, `SampleHours` in `sample.py` answers for the server and counts the reader by the week they saved. `tests/test_plan_sheets.py` goes through all of it by remote, keyboard and mouse.
- `message_sound.py` plays the sound of a new message, and asks Plasma about Do Not Disturb first.
- `system_wide.py` reads the server's system-wide notification from Mattermost's client settings, orders answers that overtake each other, keeps what somebody dismissed and picks readable colors. `SystemWideBar.qml` draws it above everything else in the window, and `SystemWideText.qml` shows the whole text. Settings without these keys say nothing, so they must neither hide the bar nor forget a dismissal. Only Mattermost Enterprise Edition has the feature, and its free Entry edition is enough to try it. `tests/test_system_wide.py` uses a loopback server.
- `matty/Mumble_pb2.py` was generated with Fedora's protoc 33.5 from the accompanying Mumble 1.5.939 definitions. Regenerate with `protoc -I matty --python_out=matty matty/Mumble.proto`. Keep the BSD license. Emoji provenance is in `matty/emoji-NOTICE.txt`. The app icon, voice sounds, local contract fixtures and public signing certificates are from the two Unlicense Matty repositories. Their public keys verify the server plugin manifest, and do not sign this client.

- `outbox.py` tracks pending text and file IDs per account and conversation. Only confirmed server posts reach history. `outgoing.py` prepares sanitized media before attachment and avatar uploads. `clip_cards.py` manages scoped lookups for shared clips.

- `attest.py` answers the plugin's app check for computers. `looks.py` validates levels, looks and the WHIP address before QML sees them.

- `push.py`, `push_bus.py` and `webpush.py` implement the optional Linux connector. The RPM supplies its activation service. `share.py` receives local files and text for review, using a [KDE service menu](https://develop.kde.org/docs/apps/dolphin/service-menus/) for files. This descriptor uses KDE's Service type. Run the freedesktop validator on the application launcher.
- `twitch.py` verifies plugin tickets. `twitch_view.py` runs in the isolated browser helper, in a window that `TwitchPlayer.qml` leads back to. On Wayland only a newly shown window comes to the front, so returning to the player hides and shows it. Test that in a real KWin session, because the offscreen platform has one window order for everything. `window_tie.py` keeps the desktop player above Matty through xdg-foreign, on Qt's own Wayland connection. A wrong request there ends the whole connection and with it the app, so it only names windows that are on screen, and any doubt leaves the windows independent. `preload.py` schedules foreground reads. See [storage and outbox](cache.md).

## Companion check and tests

`matty/burn_in.py` times the OLED protection and `BurnInGuard.qml` draws it. The offset is a transform on the page and on the popup overlay together, so nothing is laid out again and menus stay beside their buttons. Its window filter runs ahead of the remote's, because a key that only wakes the rest screen must not reach a control. Test a held key, a first click and touch, F8 during a hold-to-talk call, pointer jitter and an on-screen keyboard with `tests/test_burn_in.py`.

The TV-only window filter in `matty/tv_pointer.py` clears Qt Quick hover on remote input, idle and mode changes. It never warps the pointer. Test the first pointer entry, movement, stationary events, delayed tooltips, real clicks and desktop mode with `tests/test_tv_pointer.py`. The Activity tests use temporary settings, simulated posts and a loopback server. They cover keyboard and mouse navigation and late responses after the account changes.

The compatibility baselines are Android commit `b4200de48f2cdb9f48d6ca6fd40bc0a2c2b4da79` and plugin commit `ff118eddd08b92ed3af8d2b3f0a17d75e0286957`, plus the `app-attest-desktop-*` and `access-app-desktop` fixtures of Matty Plugin 4.9. The fixtures in `tests/fixtures/plugin` are those of plugin commit `fdea50971da673c59b19235024dcaac5c550cc70`. After changes in either repository, compare the pinned files before deciding what to adopt. Review contract changes and signing certificate changes independently. The check is read-only.

```sh
python3 tools/check_companions.py ../matty ../matty-plugin
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
python3 tools/smoke.py
python3 tools/smoke.py --template
python3 tools/smoke.py --demo
python3 tools/smoke.py --demo --bigscreen
python3 tools/smoke.py --panel
python3 tools/smoke.py --panel --bigscreen
python3 tools/smoke.py --restore
python3 tools/check_shared_posts.py
python3 tools/check_shared_posts.py --bigscreen
python3 tools/check_launcher.py
python3 tools/check_delete.py
python3 tools/check_delete.py --desktop
python3 tools/check_gifs.py
python3 tools/check_gifs.py --bigscreen
python3 tools/check_timeline.py
python3 tools/check_timeline.py --bigscreen
python3 tools/check_profile.py
python3 tools/check_profile.py --bigscreen
python3 tools/check_tv.py
python3 tools/check_tv.py --desktop
python3 tools/check_tv_setup.py
python3 tools/check_tv_pictures.py
python3 tools/check_remote.py
python3 tools/check_people.py
python3 tools/check_servers.py --desktop
python3 tools/check_servers.py --bigscreen
python3 tools/check_continuity.py --desktop
python3 tools/check_continuity.py --bigscreen
python3 tools/check_panel_keys.py
python3 tools/check_mumble.py /usr/bin/mumble-server
python3 tools/check_voice.py ../matty-plugin
python3 tools/test-whep.py
```

The media picker tests use temporary XDG directories, generated stills and video, and synthetic remote input. Run `test_media_picker` and `test_upload_acceleration` with `test_recording_compression` and `test_upload_previews`. The accelerator tests simulate render nodes, failure, cancellation, timeout, malformed output and fallback. Two recording tests need a software H.264 encoder that works and are skipped without one. For physical hardware checks, use a generated 1080p clip with audio and source tags. Verify output duration, stream count and removal of private tags, then repeat with `LIBGL_ALWAYS_SOFTWARE=1`. Measure encoding time separately from the transfer.

The Python checks need the runtime dependencies on their module path. The continuity checks generate a VP9 fixture with ffmpeg and run the Qt player against two loopback origins. The optional Murmur check needs `mumble-server` and OpenSSL. It starts its own server on loopback with an isolated database and never modifies a running server. The plugin voice check uses the companion checkout, Go and the plugin's pinned modules. See [voice testing](voice.md). The WHEP test uses an in-process GStreamer sender with VP8 test video and silent audio.

Fedora 45 checks include unit and loopback tests and QML smoke scenarios. Additional offscreen TV checks exercised automatic selection, the desktop override, remote typing and password masking, settings, teams, search, the plugin and voice rooms. The local Wayland run emitted the named icon and app ID, and an X11 check verified both WM_CLASS fields. The mock Mattermost service checked password/MFA and token flows, WebSocket events and reconnects, uploads and message actions. The comparison matched 32 shared files. The QML tests used simulated panel calls to check voice selection, password prompts and remote keys. A separate real loopback Murmur test joined the selected channel with WebRTC disabled, decoded synthetic speech on another client and checked the move to root, deafen and leave. The plugin bridge exchanged Opus in both directions using four returning tracks. The WHEP check decodes 20 synthetic frames through one negotiation across server switches. These tests do not establish end-to-end operation with production servers, real microphones, a physical TV remote, Qubes or every authentication provider.

The profile test switches account details, GIF banners, board rankings and window sizes. It fails on repeated Qt layout updates or binding errors. Additional checks on Fedora 45 used a separate KWin Wayland session for profiles and a temporary Secret Service wallet on an isolated D-Bus session to test login, restart and logout with a loopback server. See [SELinux verification](selinux.md) for domain, policy, file and audit checks.

The category and channel administration tests use sample workspaces and loopback HTTP fixtures. The workspace tests cover XF86OK, returning from Messages and Settings, popup stacking, personal autostart preferences and incremental post rendering. Run them under the default Qt style and the installed Plasma style. For an installed login check, use a disposable session and test account. Launch `/usr/bin/matty-plasma --autostart` before and after opting in. Verify the first launch exits without connecting, the second restores the session minimized, and launching Matty normally raises the same window. Test both layouts and check the audit log.

## Offline dictation

The RPM supplies [Parakeet TDT-CTC 110M](https://huggingface.co/nvidia/parakeet-tdt_ctc-110m), an English model by NVIDIA and Suno.ai with punctuation and capitals, under `/usr/share/matty-plasma-speech/`. It is the 8-bit ONNX export of the [sherpa-onnx project](https://github.com/k2-fsa/sherpa-onnx). Fedora's `python3-onnxruntime` runs it. Matty needs nothing else of sherpa-onnx. The attribution is in [data/speech-model-NOTICE.md](../data/speech-model-NOTICE.md), which is also an RPM license file.

`matty/dictation.py` owns the microphone and one session, with a recognizer process for each press. The standalone `matty/dictation_worker.py` process owns recognition, without a network connection. It reads one line of JSON with names to expect from standard input, then 16 kHz mono signed 16-bit little-endian PCM until the end. It emits one JSON object per line with a `partial` draft or the `final` transcript. A source checkout or per-user install uses the same system library and model paths. Install the system RPM to provide both before testing dictation from the checkout.

- The model hears whole sentences. The worker therefore repeats the part since the last longer pause for each draft and once more after the release. Drafts take at most half of its time, so a slow computer shows fewer of them and still gets the same final text.
- `Speller` turns the model's letters into words. It prefers words of `keypad-en.txt` and the names of members and channels when the sound allows several readings. Everyday words in a channel name, such as "the", get no preference.
- Qt keeps only 250 ms of microphone sound by default. It drops the rest without an error whenever the interface is busy for longer. `microphone()` asks for four seconds.
- Capture goes on for 350 ms after the release, because people let go during the last word. A press within that time continues the same recording. A later press starts the next one at once, and the texts arrive in the order in which they were spoken.
- `Hush` silences Matty's own video, live stream and Twitch sound while the microphone is open. It leaves the mute buttons, other programs and calls alone.

To compare models, use recordings with transcripts and add an echo and a second voice before counting wrong words. On 120 read sentences from [FLEURS](https://huggingface.co/datasets/google/fleurs) the word error rate was as follows on 28 December 2026. The room is a simulated echo of 0.45 seconds.

| Model | Clear | Room and TV 12 dB below the voice | Room, 1.4 times as fast |
| --- | --- | --- | --- |
| Vosk small US English 0.15, up to 0.41.0 | 21.8% | 48.0% | 42.4% |
| Parakeet TDT-CTC 110M with `Speller` | 6.6% | 16.9% | 13.1% |

These numbers come from recordings, not from a television, its microphone or a remote.

## Build the local RPM

Use a Fedora build environment with `rpm-build`, `desktop-file-utils`, `appstream`, `python3`, `coreutils`, `bzip2`, `make`, `systemd-devel` and `selinux-policy-devel`. Start in the extracted source tree with the project archive in its parent directory. For a new archive, run `tools/archive.sh` from a clean checkout. It writes the archive there and excludes developer caches, local dependencies and repository metadata.

The build takes the project archive as `Source0` and the unmodified model archive as `Source1`. Fetch the model once on a connected machine and check its SHA-256 digest.

```sh
name=sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8.tar.bz2
curl --fail --location --proto '=https' --output "../$name" \
  "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name"
echo "17f945007b52ccd8b7200ffc7c5652e9e8e961dfdf479cefcabd06cf5703630b  ../$name" | sha256sum --check -
```

For an offline builder, copy both archives into the parent directory before continuing. The spec repeats the checksum verification during `%prep` and extracts the verified model during `%install`. No download takes place during the build or on first launch.

```sh
desktop-file-validate data/ceo.villa.MattyPlasma.desktop data/ceo.villa.MattyPlasma.Linked.desktop
python3 tools/check_share.py --desktop
python3 tools/check_share.py --bigscreen
appstreamcli validate --no-net data/*.xml
rpmbuild -bb --define "_sourcedir $(realpath ..)" matty-plasma.spec
```

The build produces matching `matty-plasma` and `matty-plasma-selinux` RPMs. The default build creates unsigned packages. For the two-pass release build, use the [Plasma signing handoff](verification.md#release-signing-handoff).

For the package key, the update repository and Qubes template setup, see [signed updates](updates.md). Keep all signing material outside the checkout.


## Concurrent sessions

The workspace cancels outstanding chat requests on a switch. Each signed-in server owns an independent authenticated WebSocket, HTTP transport and retry state. Its panel, call and player use that same account transport. While parked, an active panel keeps checking permissions and room membership. The application releases idle background panels. Attachment downloads for active videos use the originating session, channel and post to handle revocation. The live connection stays open while a server is in the background. Every notification carries a fresh, opaque sign-in identifier. Logging out invalidates the identifier even when the same user immediately signs in again.

The multi-server tests use two loopback origins with different tokens but identical user, team, channel and post identifiers. The UI tests use an unavailable D-Bus address, temporary configuration and synthetic keys. Test actual notification delivery and actions in a disposable graphical session with an isolated notifications service. A restricted process with no-new-privileges can trigger an SELinux denial if it tries to start a new D-Bus session. Use a normal graphical login in the test guest and leave enforcement enabled.
