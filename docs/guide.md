# Matty Plasma user guide

[Install on Fedora 45](#install-on-fedora-45) · [Sign in](#start) · [Bigscreen](#desktop-and-living-room) · [Voice](#joining-voice-channels) · [Chat and media](#chat-and-media) · [Controls](#controls)

Matty Plasma is a preview for Fedora 45. It uses Qt Quick and Kirigami to connect directly to Mattermost. For installation in a TemplateVM, follow the [Qubes OS guide](qubes.md).

## Start

Open **Matty** from the application launcher. **Explore demo** uses sample data in memory and needs no account. Right-click the launcher for Bigscreen, the template editor or the demo. From a terminal, use any of these commands.

```sh
matty-plasma
matty-plasma --demo
matty-plasma --bigscreen
matty-plasma --template
```

Enter your Mattermost site URL, including any deployment subpath. **Save server** works offline. A star marks the default. Choose a server to sign in with a password and optional second factor, a personal access token, GitLab, or a session saved in your desktop wallet. HTTPS is required except for local development on loopback.

Matty runs one window per user profile. Opening it again, including with **Desktop** or **Bigscreen**, raises the current window and keeps its layout, calls and drafts. Quit first to switch launch modes or open the offline template editor. A repeated login launch leaves your window where it is.

**Ctrl+Q** or **Quit Matty** ends calls, playback and server connections while preserving saved sign-ins. Closing Matty from Bigscreen **Tasks** also quits. Use **Home** or minimize to keep listening. On desktop, closing the window quits too. Turn on **Keep running in the system tray when closed** to hide it instead. Matty's tray icon shows only while that setting is on. If you enabled UnifiedPush, an incoming notification can still start a short-lived receiver while the window is closed.

When Matty starts, its logo turns while it restores your session and chooses the first conversation. Press **Back** to see the connection controls sooner. The logo follows KDE’s animation setting. Plasma Bigscreen can show its own launcher indicator before the Matty window appears.

## Use several servers at once

1. Sign in to the first server. Click the name at the top left, or press **Ctrl+Shift+S**. On Bigscreen, open **Servers** at the top of the team rail.
2. Choose **Add or manage servers**, then add a server or select an existing address and sign in. The first server stays connected. Repeat for more servers.
3. Switch chats in the same list. Each entry shows its connection state and pending alerts. A number beside the name at the top left counts what waits on your other servers. On Bigscreen, press Left twice from the messages, move up to the Matty icon and press OK. Use Up, Down, OK and Back to switch. Back from the server list returns to your previous workspace.
4. Sign out from a server's row to stop its connection. All other signed-in servers keep running. Quitting Matty closes all connections.

Matty keeps one live connection per signed-in server address, including any deployment subpath. Drafts, uploads, channel selection and threads stay with the account during this run. Ordinary posts finish on the original connection after switching. Wait for in-progress uploads, edits and commands before switching. To change user on the same server, sign out there first.

**Voice and playback stay on the server where you started them.** Switching chats, opening a notification or adding another server keeps a Mumble call, a bridge call, a live stream, a clip or an attachment video running. Your microphone stays in its current state. The controls show the source server. To join a different call, leave the current one first. Starting a new Matty clip or stream replaces the previous one. Signing out of the source server ends its activity.

On Bigscreen, press Menu from expanded playback to switch servers. Press Up from **Servers** or from the top row of a conversation to reach the call and playback controls, then use Left, Right and OK. On desktop use Ctrl+Shift+S to switch and Ctrl+J for player controls.

After a reported network loss or a switch between Ethernet and Wi-Fi, Matty checks the existing server connections and retries dropped ones. An established voice call that needs to rejoin comes back muted on the original account. Switching workspaces alone keeps the existing call.

### Find unread chats

Press **Ctrl+U**, or open **Activity** in the sidebar and choose **Unread**. On Bigscreen, choose **Home → Activity → Unread**. Activity opens directly on Unread when messages are waiting. On an HP MCE remote, press **Guide** for channels and **Guide** again for Unread. Press **Down** to browse the list and **OK** to open a conversation on its original server.

The list puts mentions first, then direct and group messages, then other unread channels. The red **@** badge counts mentions. A blue dot marks other unread activity. The number on the Unread tab counts conversations across connected servers. Live replies appear with their channel unless you use grouped threads. Opening the list leaves the messages unread. Return to the latest messages in a chat to mark it read.

If you're in Settings or another part of Matty, an in-app banner shows a mention for eight seconds. Other messages get a shorter banner. Turn off **Settings → Notifications → Show new message banners inside Matty** to keep just the badges and KDE alerts. Turning off previews hides conversation and server names in the banner and the Home activity summary. The Unread list still identifies the destinations when you open it. Muted channels only appear for mentions.

To see every new message, turn on **Settings → Notifications → Also notify for every message in unmuted channels**. It is off at first. The banner then comes for each of them, also while you read another chat, write or watch a full-window video. One for a mention or direct message only makes way for another of those, so what arrives in other chats meanwhile is only in Unread. While another app is in front, the desktop gets the notification. There each mention and direct message has its own, and other messages share one for each channel, with the newest message. In a busy channel it changes at most once a second.

Behind the clock of **OLED burn-in protection** a banner waits until you are back or the dark break is over.

Plasma Bigscreen does not show notifications by itself yet ([KDE bug 522754](https://bugs.kde.org/show_bug.cgi?id=522754)). Over other apps, those from Matty need [Plasma Bigscreen Notifications](https://github.com/vvilla-01/plasma-bigscreen-notifications) or another program that shows them. Matty's own banner needs nothing.

KDE notifications cover mentions and, by default, unmuted direct and group messages. **Open** switches to the original server and conversation. **Reply** and **Mark as read** act there without changing workspaces. The title begins with the name of the server. Turn previews off to hide the server, sender and message. To keep receiving alerts after closing the window, enable **Keep running in the system tray when closed** in a session with a tray. Desktop notification services vary in which actions they support.

A soft sound tells of each new message. **Settings → Notifications → Sound for** limits it to mentions and direct messages, or turns it off. Muted conversations and the one you are reading stay silent. So does Matty while you are deafened or dictating, and while Plasma's **Do Not Disturb** is on. Plasma turns that on by itself while a full-screen program such as a game is in front, unless you change it in System Settings. When Matty itself is full screen, as on a TV, the sound still plays. Over a video there, only mentions and direct messages are heard.

For alerts after quitting, configure [UnifiedPush](push.md) per server under **Settings → Notifications**. This option needs a compatible distributor and saved session. A small D-Bus receiver starts on delivery and exits when idle.

On Fedora, the desktop wallet saves session tokens after successful sign-in. **Settings → Sessions and storage → Reconnect to signed-in servers on startup** restores these connections and selects the last workspace. Temporary failures retry independently. Saving a server address alone never starts a login. Passwords and two-factor codes are never replayed. The built-in Qubes defaults leave wallet storage, automatic sign-in and notification previews off.

### System-wide notifications

The administrator of a Mattermost server can put a notification above every page, for example before maintenance. Mattermost calls this **System-wide Notifications**. Matty shows it as a bar at the top of the window in the administrator's colors, on the TV home too. With several servers, you see the one of the server on screen. A new or changed text appears at once.

The bar has room for one line. Click it or press **OK** on it to read the whole text. **Links** lists the addresses in it, and Matty asks before it opens a website, as in a message.

If the administrator allows it, **×** on the bar or **Dismiss** below the text puts the notification away on this computer. It comes back when the text changes, or when you sign out and in. It also comes back after the administrator switches it off and on again, if Matty was running then. Only a changed text reaches everybody again. Without saved sessions it also comes back after Matty restarts.

On Bigscreen, move to **Servers** on the TV home or at the top of the team rail, or to the top row of the Matty panel, and press **Up**. In a conversation, press **DVD Menu** for its top row and then **Up**. The bar is above the controls of a call or a player, so press **Up** again if there are any. **Left** and **Right** move between the text and **×**. **Down** or **Back** leaves the bar. Without a call or a player, the server list has a **System-wide notification** button that opens the text. On a keyboard use **Ctrl+J**, and then **Up** if a call or a player comes first.

### Start minimized at login

In the Fedora RPM, open **Settings → Sessions and storage**. Enable **Save sessions in the desktop wallet**, **Reconnect to signed-in servers on startup** and **Start minimized and reconnect at desktop login**. Sign in once on each server you want to restore. At your next graphical login, Matty starts minimized and reconnects those sessions. The wallet may ask you to unlock it. Choose Matty in the launcher to bring it back.

This option is off by default and requires a saved session. Disabling wallet storage or reconnect also turns it off. It stays local to the user and is excluded from template exports. In Qubes, configure it separately in the networked app qube.

## Verification

Open **Settings → Verification** or choose **Verification** under **Matty Plugin → Access**. The card shows the installed app, the plugin release and your server session separately. Select **Check again** to refresh the results. The app can check its own files offline.

An unsigned development build can use a server in report mode. Servers requiring Android hardware attestation keep plugin features locked. See [verification and signing](verification.md) for what each badge means.

## Desktop and living room

**Settings → Layout → Auto** is the default. Start Matty normally in either session. Plasma Desktop opens a window. Plasma Bigscreen opens a full-screen TV home with a conversation shortcut, channel guide, messages, live video, clips and voice. The streaming tiles appear when the Matty Plugin is available. The TV home uses a dark palette by default and respects an explicit light, dim or OLED theme. Behind it is the emblem that a system admin chose for the Matty Plugin, the one that the web panel shows in its corner. A server without one gets Matty's own landscape. So does one whose emblem would not be visible, such as a black drawing on a dark theme, or cannot be drawn, such as an SVG with live text instead of outlines. An SVG that is cropped with a clipping path shows uncropped, so upload that as a PNG or WebP. The Members button opens the people list. The login session determines Auto mode, so plugging a television into a desktop session leaves the desktop layout active. Use `--bigscreen` or `--desktop` to choose a layout for one launch.

The menu of the TV home floats in front of that picture. Its tiles are slightly see-through, like frosted glass, and cast a soft shadow. As you move, the picture leans a little the other way. It stays still if animations are turned off in Plasma's System Settings.

When the TV home first opens, **Open conversation** has focus. Press **OK** to resume the current channel. **More conversations** prioritizes mentions and unread channels. The TV home leaves messages unread while you browse. During a call or playback, move up from **Servers** to reach the activity controls. The microphone stays with the original call. Notifications open their destination directly.

**Messages** opens the direct and group inbox with focus on a conversation, or on **New message** if the list is empty. Browse with Up and Down and press **OK** to open a chat. Choose **Search** when you want to type. **Back** from search or recipient selection returns to the inbox.

**Back** from Settings restores focus to the previous screen. The **Quick reactions** editor opens above Settings. Session recovery, voice sign-in and the prompts for external links, signing out and removing a server use TV controls.

In TV Settings, **Up** and **Down** move through enabled settings across category boundaries. **Left** returns to the category list. **OK** switches a toggle. For a setting with several choices, press **OK** to edit, use **Left** and **Right** to preview values, then **OK** to save. **Back** cancels the edit. Moving away also discards a pending choice.

**Settings → Voice and video → Bigscreen navigation sounds** controls the soft cues for moving, opening, going back, switching a toggle on or off, and saving a choice. They start enabled on Bigscreen. Holding a direction limits the rate of sounds. These cues stay off in desktop mode, in the offline template editor and during a deafened call.

Open **Settings → Controller**. On TV, press OK before browsing controller layouts, then OK to apply one. **Auto** uses HP MCE on Bigscreen and Keyboard on desktop. Choosing the **TV remote** or **Keyboard** profile suspends the MCE number pad without changing your saved T9 mode. In the **Keyboard** profile, enable **Vim shortcuts** for a second set of controls.

- **Keyboard** uses F6 for channel tools, Ctrl+U for unread chats, Ctrl+K for channels and Ctrl+F for search. The regular keyboard shortcuts remain available with Vim shortcuts enabled.
- **Vim shortcuts** work while reading messages. Press **j** or **k** to move down or up, **h** for channels, **i** or **l** to write, **/** to search, **gg** for the first loaded message and **Shift+G** for the latest. Press **Esc** in the composer to return to the messages. Text fields keep normal typing.
- **TV remote** needs only directions, OK and Back. From the message list, tap **Right** to write or hold **Right** for half a second to reach the channel tools.
- **HP MCE 438584-001** uses the [438584-001 button layout](https://www.keystoneenterprises.com/hp-remote-control-all-in-one-tv-remote-for-windows-media-center-438584-001.html) and [Linux RC6 MCE bindings](https://github.com/torvalds/linux/blob/master/drivers/media/rc/keymaps/rc-rc6-mce.c). Plasma can reserve the ⓘ and Start buttons. Matty listens for keys in its focused window and never changes the system keymap. Menu and Info still work where [Bigscreen](https://plasma-bigscreen.org/docs/inputs/) passes them through.

| Remote | What it does |
|---|---|
| Arrow keys on TV home | Move between the top controls, current conversation, shortcuts and other channels |
| Up and Down | Browse messages, rooms, menus and settings |
| DVD Menu | Focus channel tools in chat, organize a conversation in the guide, or show and hide gallery controls |
| Left from messages | Focus channels. Press Left again for Search, Threads, Saved and Mumble, then Left for teams and settings. Right retraces these columns |
| Right from messages | Focus the composer |
| OK or Select | Open the focused item. In the composer, accept a pending word and keep the draft visible |
| DVD Menu or hold Right on a post | Focus **Jump to recent** or the new-message count when present. Otherwise start at **Pins**. Move Right to **Search**, **Members** or **Channel info**. Press OK to open or Back to return |
| OK on a post | View a picture or play an uploaded video full screen without controls. On a shared plan, open its details. Otherwise open a single link, choose between multiple links or show message actions |
| Hold OK on a post | Show the message actions, including on media, plan and link posts |
| Double-press OK on a post | Toggle the reaction chosen under **Settings → Chat → Double OK reaction** |
| Back | Close the keyboard, menu or view. In the composer, return to messages. In chat, return to TV home. On Home or Welcome, offer to quit |
| Play, Pause, Stop | Control an active clip or live player when the remote sends media keys |
| Recorded TV and Live TV | Search messages or jump to the newest post respectively |
| Hold ● Record or F9 | Dictate a draft in chat. Release to finish |
| Guide and CH +/− | Guide opens channels, then Unread. CH +/− moves between visible text conversations |
| Red, Green, Yellow, Blue | Home, Write, Emoji and Search. Write and Emoji work in a chat |
| DVD Menu in the gallery | Hide or show controls. CH +/− changes attachments. Fast Forward and Rewind seek ten seconds |

### Colors on the desktop

With the theme **System**, Matty takes its colors from Plasma's color scheme: the one for lists and text behind the messages, the one for windows behind the sidebar and members, and the one for toolbars across the top. The accent is the one from System Settings. Beside Dolphin or another KDE application they are the same, and they follow at once when you change the scheme. **Light**, **Dim** and **OLED** are Matty's own, and buttons, fields, menus and the title bar go with them. With the accent **System** they too take a new accent from System Settings at once.

### Settings and dialogs

**Settings** lists its pages on the left. In a small window only their icons show. A change applies at once. Close Settings with **×**, with **Esc** or with a click beside it. The same goes for the other dialogs that have nothing to save.

### Activity and TV navigation

Press **Down** from **Earlier messages** to resume reading the oldest loaded post. In **Settings → Appearance**, press **OK** on Theme and move through the choices to preview them. **OK** saves the preview. **Back** restores your previous theme.

Open **Home → Messages** for direct and group messages. The channel list omits the automatic Direct Messages dropdown. Favorites and conversations you place in a custom category stay there.

On desktop, the **Direct messages** button at the top left shows all direct and group messages in place of the channels. The latest come first, below your favorites. Rows show who is around, what they are doing and what is unread. Type in **Find a conversation** to narrow the list. The open conversation stays until you choose another. Choose a team's icon to return to its channels.

On Bigscreen Home, move Up from the current conversation and then Right three times to **Activity**. On desktop choose **Activity** in the sidebar. It opens on what is new, and its number counts what waits for you. The tabs group unread chats across servers, personal mentions in this team, followed threads and saved posts. Unread updates automatically. Open a result to read it in context.

Remote keys clear mouse hover immediately on Bigscreen. A moving mouse or a click brings pointer interaction back. Matty clears idle hover after 2.5 seconds, so a hidden pointer cannot keep a second tile or a clip tooltip lit. On Home or Welcome, **Back** opens the TV quit prompt with **Cancel** focused. Press **Right** and **OK** to quit.

### OLED burn-in protection

Choose **OLED** under **Settings → Appearance → Theme**. **OLED burn-in protection** appears below it and starts on. Turn it off if your screen already does this itself. Other themes hide the setting and leave the picture alone.

- Text is slightly less bright, and the server's emblem or the landscape on the TV home is darker.
- A server's [system-wide notification](#system-wide-notifications) is dark, with its color in the icon and a thin line.
- Every minute the picture moves by about one pixel, never more than four from its usual place. On a TV the distance grows with the size of the layout.
- After five minutes without input Matty dims to half brightness. Messages stay readable, and the next key works as usual.
- On Bigscreen, a small clock on a black screen follows five minutes later and moves every 20 seconds. It shows whether your microphone is on during a call and how many chats are unread, without any names. The first key, click or touch only brings Matty back. Media keys and push to talk work right away. Messages that arrive behind the clock stay unread.
- On Bigscreen, the screen also takes a dark break of one minute about once an hour, with the same small clock. It waits until nobody has touched the remote for a minute. It never comes while a video or stream plays, also a small one at the bottom, or while another window is in use. Any button ends it at once, and the next one is due an hour later. Time behind the clock counts as a break too, so the next one is due an hour after you are back.

A clip or video that plays keeps its brightness, and so does a live stream in full screen. A live stream beside the chat stays bright while the page around it dims. Dimming starts to count again when it ends or when you or the streamer pause it. Protection covers Matty's own window, so also let Plasma turn the screen off when idle, and leave your TV's or monitor's own panel care on.

### Voice to text

Open a channel, message or thread. Hold **● Record** on the HP MCE or TV remote in Bigscreen, or **F9** on a keyboard in either layout. Use the small recording button beside DVD Menu on the HP MCE. **Recorded TV** still opens search and the red color key still goes Home.

Under **Settings → Voice and video → Microphone**, leave **System default** selected to follow KDE, or choose a specific input for Matty. On TV press **OK**, browse with **Left** and **Right**, then press **OK** to save. **Back** cancels. The choice applies to dictation, direct Mumble and bridge calls. Changing it stops capture and mutes your call. If the selected device is unavailable, reconnect it or pick another. Matty keeps the choice on this device and omits it from exported settings and Qubes templates.

Speak at your normal pace once the dot in the listening bar turns red. The bar shows provisional words. Release to add the final text at the cursor, with punctuation. Review it before sending. Names of members and channels help Matty to spell them. Its own videos and streams stay silent while you hold the key. Turn down other programs, or the TV drowns your voice. A hold ends automatically after two minutes. Leaving the conversation, changing the draft or switching away cancels unfinished speech. Mute an active Mumble call first.

The Fedora RPM includes an [English speech model by NVIDIA and Suno.ai](https://huggingface.co/nvidia/parakeet-tdt_ctc-110m). Matty processes microphone audio in memory on this device. It does not save or upload the audio. The resulting text follows the same draft and typing indicator settings as typed text. In Qubes, attach a microphone to the AppVM only when you want to dictate. Template setup needs no microphone or model download.

### HP Media Center number pad

**Testing** is **8 3 7 8 4 6 4**. Matty suggests “testing” first. Press **\*** once for “vesting” and **Left** to step back. You can also type **8 3 7 8 4** and press **\*** to complete “testing” early. In chat, try **5 6** then **\*** after “I don’t ” to complete “know”. The predictor recognizes casual spellings such as “dont” without editing them.

In chat, **OK** or **Right** accepts the selected T9 word and adds a space at the end of the draft. Use **1** to replace the automatic space with punctuation. **0** still works and won’t double the automatic space. Press **\*** to try the first next word, press again to cycle or use **Clear** to undo it. Try **7 3 3 → OK → \* → OK → \*** for “see you later”. After choosing an alternative or next word with **\*** you can also start the next word with a digit. To ignore the strip, just keep typing.

In chat up to three words of the draft help rank matches. “Where are you” suggests “now” and “how are you” suggests “doing”. After “are you still ”, try “there”, “playing” or “online”. After “call Taylor ”, press **5 2** then **\*** for “later”. For example, **4663** usually means “good” but follows “going” with “home”. Matty remembers a different spelling you explicitly choose and accept while editing this field. Changing chat, focus or server clears those choices. See [how prediction works and what we measured](prediction.md).

On Bigscreen, start typing from the timeline or focus the message box. Press **4 3 5 5 6** for “hello”, **0** for a space and **9 6 7 5 3** for “world”. One press represents each letter. The highlighted guess is already in your draft. Press **\*** to cycle through alternatives. For example, **4 6 6 3** offers “good” and then “home”. **Clear** removes a digit. **OK** or **Right** accepts the word without sending. **1** cycles punctuation. To send, select the Send button or use Enter when enabled.

Press **#** to switch between predictive English, **abc**, **ABC** and **123** for the current field. In multi-tap mode press **2** once for A, twice for B or three times for C. Pause for a little over a second or press Right between letters on the same button. Use multi-tap for names and words outside the [local vocabulary](../matty/keypad-NOTICE.md). Use **Settings → Controller → MCE number pad** to set the default. Choose **Keyboard** for literal digits. In TV mode an ordinary number row and a remote mapped to those keys behave alike.

After “talk to you ”, press **\*** for “later”. If a suggestion is missing, type two digits to narrow the list. After “good luck ”, try **8 6 → \*** for “tomorrow” or **8 6 → \* → \*** for “today”.

T9 spelling is available for chat, thread replies, category names, message and member searches, and emoji search. Next-word suggestions appear in chat. Other text fields start in multi-tap or digits. The title of a stream and a few other lines of ordinary words have T9 too. Sensitive fields, two-factor codes and certificate fingerprints use literal digits. Matty listens only in its TV window. It does not remap system keys or open input devices.

No keyboard covers the screen while the number pad is on, neither the one of Plasma nor the one of Matty, whichever field you select. In chat, pressing OK in an empty message stays in the editor. In the fields of a form **OK** goes on to what stands below it, and in a search it looks for what you wrote. In a password, a code, a certificate, the name of a qube and the lines of Matty Plugin's settings the number keys write digits only, and **OK** opens the D-pad keyboard there. **Down** goes on. To open the D-pad keyboard, finish the current word, press **Right** at the end of the text to highlight the keyboard icon, then press **OK**. **Menu** also opens it if Plasma passes that key to the app. The keyboard and suggestions leave the message visible. Turn the number pad **Off** to restore normal input method behavior, and **OK** in a field then opens the D-pad keyboard.

In a thread, the new reply count falls as you read. Edits, deletions and system messages do not add to the count. In the attachment gallery, use Left and Right on photos, DVD Menu to switch to an unobstructed view, and OK on a photo indicator to jump directly to it. Video controls hide during playback.

The on-screen keyboard has Latin letters, digits and symbols. **é** shows the accented letters, and there **¡¿** shows the other characters of extended ASCII, so every password that Matty generates can be typed with the remote. Use **Done** to return to the field, then navigate to the action to send a message or sign in. Back keeps the text already entered. A physical keyboard still works. Some remotes report OK only as a regular Enter key. These use normal Enter actions, including sending a chat message. Use **Quit Matty** in the workspace menu to exit a TV session.

## Joining voice channels

1. Edit the Mattermost server and check **Use direct Mumble for plugin voice channels**. Enter the Mumble hostname and optional port, then save. You can do this offline. While signed in, **Mumble → Save address** does the same thing. Use a verified certificate fingerprint for a self-signed server.
2. Open the panel named by your administrator, usually **Matty**. Unlock it with your bearer token if required, or have the server [set up streaming](#set-up-streaming) for you. Choose **Voice**, or select a room in the sidebar. Select **Join muted** to connect to that room using the built-in Mumble client. The first attempt uses your Mattermost username. A separate dialog asks for Mumble credentials if needed.
3. Choose **Unmute**, or enable **Push to talk** and hold **F8** while Matty is active. The call stays available as you chat. Select **Move** to change rooms or **Leave** to disconnect.

With **Voice** highlighted, press **Down** to focus the first available **Join muted** or **Move** button. Browse rooms with **Up** and **Down**, then press **OK** to join. In the two-column TV layout, **Left** goes to Mumble settings or call controls and **Right** returns to the same room.

Direct Mumble works with WebRTC disabled. Without a saved address the panel uses the plugin bridge when available. Choose **Use bridge** explicitly to override a saved address for the session. A failed direct call never triggers a bridge call. The plugin decides which rooms and join buttons are available. The standalone **Mumble** window also lets you connect independently with your own credentials and browse the Mumble server's channel tree. See [Voice](voice.md) for network and identity details.

Choose **Output** during a direct Mumble or plugin bridge call to switch between the system default, a headset and HDMI without leaving voice. The selection stays with the call when you switch servers. The bridge picker needs a local PipeWire-Pulse connection. After a temporary connection loss, Matty tries to rejoin the selected room up to four times with the microphone muted. If Matty detects that the call has lost its headset, it silences voice and closes the microphone. Losing the system’s default headset mutes media. Restore listening and speaking separately.

**Lock screen controls** use Plasma’s media row or remote media keys. Pause mutes your microphone. Press Next twice to leave. Unmuting while locked requires permission on the current call under **Settings → Voice and video**. See [lock screen controls and headphones](voice.md#lock-screen-call-controls).

## Chat and media

**Qubes OS.** Open **Settings → Privacy and Qubes OS → Open links and attachments in other qubes** to choose destinations for web links, media, YouTube and documents. Select a default disposable, a disposable based on a template you name or an existing qube. [Qubes setup](qubes.md#choose-where-items-open) covers FreeTube, offline PDF viewing and qrexec policy.

**YouTube.** Press **OK** on a YouTube post or click its preview to send a supported video, playlist or channel directly to [VacuumTube](https://flathub.org/apps/rocks.shy.VacuumTube), [OpenTubeX](https://opentubex.org) or [FreeTube](https://freetubeapp.io). Matty takes the first of them that is installed. Choose another one, or the browser, in **Settings → Voice and video → Open YouTube in**. VacuumTube suits a TV. It comes as a Flatpak. OpenTubeX and FreeTube work as a Flatpak and as an RPM. When none is installed, that section recommends VacuumTube. Reopen Settings to check again. In Qubes, **Open links and attachments in other qubes** takes priority. Browser and cross-qube links still follow the confirmation preference in **Privacy and Qubes OS**.

**Twitch, Rumble and other sites.** With OpenTubeX installed, videos and music from Twitch, Rumble, Kick, Odysee, Dailymotion, SoundCloud, Bandcamp, Bilibili, niconico, Vimeo, media.ccc.de, TikTok, Instagram, Facebook and VK open there too, and channels on the first six and on Bilibili. So do videos on PeerTube servers, after a question, because Matty does not know those servers. **Settings → Voice and video → Open other video links directly in OpenTubeX** turns this off. Matty passes on the address without tracking parameters. A Twitch live opens in OpenTubeX as well, unless it plays [inside Matty](twitch.md).

**Another app for one link.** Right-click a link and choose **Open in FreeTube**, **Open in the browser** or another app that is installed and can open it. On Bigscreen, hold **OK** on the message. It works for a message with one such link. Some links open in the browser and only offer OpenTubeX in that menu: posts on X, Reddit, Bluesky and Instagram, because many have no video, albums on Bandcamp and sets on SoundCloud, because OpenTubeX plays only their first song, and the short links of SoundCloud and Bilibili, which can lead to either.

**Spotify.** Press OK on a supported Spotify post or click a card to open the [Spotify Flatpak](https://flathub.org/apps/com.spotify.Client). Choose **Settings → Voice and video → Open Spotify links directly in Spotify** to change this. An absent app falls back to the usual browser flow. Qubes routing takes priority. Short links requiring a network redirect follow the regular link settings.

**Card appearance.** When **Settings → Chat → Show link preview cards** is on, a shared YouTube or Spotify link gets a native preview. Matty uses metadata attached to the post. It gets the cover art from the Mattermost server, from the copies its Matty Plugin keeps of such pictures (4.12.0 or newer, if an admin switched it on), or from its image proxy. A server with neither cannot pass the picture on, so Matty then asks YouTube or Spotify for it directly over HTTPS, without Mattermost credentials. Those services see your network address in that case. An illustration stands in when artwork is missing. The Qubes setting for other qubes stops these requests. To share Spotify’s size and color selections, copy the [Spotify embed code](https://developer.spotify.com/business/documentation/embeds/tutorials/creating-an-embed) and paste the complete snippet as its own message. Matty reads supported compact heights, dark theme and preferred width within the available space. It displays any supplied starting time. Opening the desktop app sends the resource ID and type only. A plain link cannot convey choices omitted by Spotify. Matty never runs pasted HTML. Other clients can see the original text.

On desktop, right-click a message for its menu. Over a link, a link card or a picture from a link, the menu starts with **Open link**, other apps for it and **Copy link** for exactly that address. **Copy link to message** gives the address of the message on your server.

Click a hashtag to search for it. To inspect destinations with a remote, select a message, hold **OK** and choose **Links and hashtags**. Use **Up/Down** to select a link, **OK** to open it, **Right** to copy it, or **Back** to cancel. A link to a post on the current server opens the thread and highlights the linked message. Links to other servers keep the existing external-link and Qubes settings.

On the desktop a live Matty Plugin stream plays beside the chat, and you can read, write, switch chats or servers and open settings while you watch. The member list moves below the picture, or the [chat of the stream](#chat-with-a-stream) does. In a window too low for both, the members button opens the list on its own. Drag the edge between the chat and the stream to change the width, which Matty remembers, or double-click the edge for the usual width. In a window narrower than 1080 pixels the picture goes above the chat, and a window that is also lower than 560 pixels has only the bar. So does a window with one column while it shows the channels. The buttons below the picture mute the stream, shrink it to a bar, show it full screen or stop it. Double-click the picture or press **F** in the player for full screen, and Escape to come back.

### Chat with a stream

A live stream has a chat of its own, in a box below the picture. Everybody who watches the stream can read and write there. It works like the chats you know: emoji, GIFs, mentions and reactions, and a right-click on a message to change, copy or delete it. The channel beside it stays in use, and each has its own text field.

- The chat begins with the first message and is in no channel list, search or notification, in Matty or in Mattermost. You find it only with the stream.
- **When the stream ends, the whole chat is deleted**, on the server and in its database as well, and there is no way to get it back. A stream that drops out for a moment keeps its chat. Matty saves nothing of it on this computer.
- A 24/7 channel never ends. With Matty Plugin 4.18.0 or newer your server's administrator can have its chat deleted once a day instead. The empty box then says at what time, and what you are writing stays in the text field.
- The × at the top of the box hides it, and the member list is there again. The chat button below the picture brings it back. Matty remembers the choice.
- In a window narrower than 1080 pixels, the same button shows the chat of the stream in place of the channel. **Back**, Escape or another channel in the list leads back.

**On your own stream** the box has a switch that turns the chat off and on, and **Your stream** in the Matty panel has the same one. It is on at first. Turning it off hides the chat from everybody at once, for this stream and later ones. What was written shows again if you turn it on before the stream ends. You can also delete messages of others there, and so can system admins.

This needs Matty Plugin 4.17.0 or newer, and an administrator can switch it off for the whole server. Twitch streams don't have it. Neither do full screen and Bigscreen.

### Player controls

On Bigscreen a live stream opens full screen. Full-screen Matty Plugin streams fade the controls after 3.5 seconds of inactivity. Press **OK** or move the mouse to reveal them. **Back** docks the stream and keeps it playing.

On Bigscreen you can see who is watching a stream with you, when the server's admins show that. The card of the stream in **Live** and the controls of the player have a few faces and names, with you first. From the card press **Right**, and in the player press a direction and then **Left**. **OK** opens the list of everybody, which follows who comes and goes. **OK** on a person opens their profile, and **Back** returns to the list and then to the stream. Over a full-screen stream the list closes after 15 seconds without a key. People whom the server cannot name, and everybody after the first 20, are only counted. For a stream on Twitch there is only its number of viewers.

Matty Plugin streams use a 300 ms network jitter buffer. Matty smooths corrections from the relay across frames and times the music by audio sample count. Opus can conceal packet loss and use recovery data when the sender supplies it. Playback is independent of the upload encoder.

For a local playback check, quit Matty and start `matty-plasma --bigscreen --live-timing` from a terminal. While watching a Matty Plugin stream, the terminal shows counters every ten seconds. `samples_add` and `samples_drop` count audio samples inserted or removed to repair a timing gap. `opusdec_plc-num-samples` counts decoder concealment, and `rtpjitterbuffer_num-lost` and `rtpjitterbuffer_num-late` cover both tracks. Look for increases while you hear a skip. The counters restart with each stream. They exclude media, user identifiers and URLs. The check is off on normal launches.

On the desktop a Matty clip opens over the page, inside Matty's window. Click the picture to pause it or go on, and use the bar below it to go to another place. The heart votes for the clip, and the buttons beside it save and share it, as far as you may. Double-click the picture, press **F** or use its button for full screen, and Escape to come back. Another Escape, the cross or a click beside the clip closes it.

On Bigscreen a clip opens full screen. On both the picture has the focus, and **OK** or **Space** pauses or resumes. **Left/Right** jumps ten seconds. Press **Down** to reach the controls, including voting, saving and sharing when permitted. In full screen **Info** hides or reveals the controls while the picture has focus. They also hide after 3.5 seconds of uninterrupted viewing. At the end the clip's thumbnail is shown. Press **OK** to replay from the selected start.

**Back** stops the clip and returns to the card. The last dismissed clip has a **Replay** badge. Selecting it checks access again. A clip stays open during a server switch, and actions for the source server are hidden in a different workspace. Live streams and separate attachment videos still support compact playback. **Back** from a full-screen live stream returns to the chat beside it on the desktop. On Bigscreen it returns to its card or to the current panel if the card is gone. From the compact controls, press **Down** or **Back** to return to the panel.

On an eligible clip, select **Save** on TV to save to Downloads or use the download button on desktop to choose a file. After changing the layout to Bigscreen in Settings, restart Matty so that Save goes straight to Downloads. Until then it asks where to save. The clip shows progress and the same button cancels the download. You can switch servers while the clip saves. Signing out of that server cancels its downloads. The limit is 1 GiB per clip.

While the tray icon shows, its menu lets you mute the microphone, leave a call, mute playback or stop the player while another workspace is open. The last two are for all that plays, also for a video from the chat, which plays on when you hide the window. When you minimize or hide Matty or lock Plasma, live WHEP audio can continue with video decoding paused. A live WHEP stream muted in the background for five uninterrupted minutes stops. Showing Matty or unmuting the stream resets the timer. Clips are exempt.

**Settings → Chat** controls compact spacing, link cards, incoming and outgoing typing indicators, Enter-to-send, immediate GIF sending and the double-click reaction. Ctrl+Enter sends even with Enter-to-send disabled. Shift+Enter inserts a line break. Choosing a GIF adds it to the draft by default. With immediate sending enabled, selecting a GIF sends a separate post and keeps the existing draft and uploads.

**React** opens six quick choices and the names of people who reacted. Press Down to browse the names and OK to view a profile. The plus button opens the full emoji picker. Unpinned positions use the double-click favorite and recent emoji. Recent emoji stay in the current login.

**Settings → Chat → Quick reactions** lets you pin any of the six positions. On TV, press **DVD Menu** on a reaction or **Up → Edit**. Use **Left/Right** to select a position and **OK** to choose an emoji. **Up** switches the scope and **Down → Unpin** restores the shared choice or automatic suggestion. **This account** supports server emoji and saves these choices locally until cleared or forgotten. **All servers** uses built-in emoji and works offline. Only the shared choices are included in exported [Qubes defaults](qubes.md).

**Sending…** appears immediately for a new post. A failed delivery offers **Retry** and **Discard** in the conversation. On TV, press OK on the failed post. A retry uses the original message ID for duplicate detection. Check the conversation if delivery was uncertain. A server rejection can return the text and files to an empty composer for correction. Pending posts stay in memory by default. [Encrypted outbox](cache.md#offline-outbox) can keep them across restarts. Posts queued while offline are sent on reconnect within the same run. After a restart or an uncertain result, review and retry manually.

Shared Matty clips and plans have cards in chat. Open a clip, vote, or join a plan from its card or from the TV message menu. Locked or expired items respect the server's access rules.

The card of a plan shows the picture of the movie or game, when it starts, who is in and **Join** or **Leave**. Once its time has come and somebody in it is live, **Watch** opens their stream. On the desktop, click the card to see it among the other plans. On Bigscreen, press **OK** on the post to open the plan full screen, with its cover and what it is about. **Join** is already selected there, so a second **OK** signs you up, and **Back** returns to the post. **All plans** leads to **Up next**. Pictures and descriptions are there when the plan was made with a title that the server looked up.

### Plans and when everyone’s free

**Up next** in the Matty panel lists the planned streams. With a linked stream account, **Plan a stream** asks for a title, whether it is a movie or show or a game, the day and the time. **Change** on your own plan opens the same sheet again. A title that was looked up stays linked while the plan is of the same kind, and the × beside it lets it go. A plan can be up to 90 days ahead. To look up a title with its cover, or to take a plan down, use Matty on Android or the web panel.

With Matty Plugin 4.14.0 or newer, **When everyone’s free** stands above the plans, for members who are linked or may join plans. Everyone is whoever has added their free times, and a line such as **The best time each day for Bob and you** says who that is. The card shows the next fourteen days in your time zone, each with the best time to start: tinted when everybody is free then, outlined when some can’t, and faint when no time suits enough people. Choose a day to read who isn’t free, who is on holiday, and what the clock says for people elsewhere. **Plan it** opens the sheet with that time. While you choose a time in the sheet, a line below it says who isn’t free then. If there is a better time close by, one press takes it.

While the card says **You’re not counted yet**, press **Add your free times**. It opens a week with a row for each day and a column each for the morning, the afternoon and the evening. Press the parts in which you’re usually free, and they turn to **Free**. The name of a day presses all of it, and **Evening** at the top every evening. Press again to take something back, then choose **Save**. The week repeats, so you do this once. An evening goes on until two at night.

Nothing else is needed. For whoever wants more, there is this around the week:

- **Set exact times** shows the times you’re free instead, such as Monday and Wednesday from 19:30 to 23:00. Add other times for other days. Times that end in the morning count as **next day**. **Back to the week** shows the same as parts of the days. A part you’re free for only some of is filled that far, and says **until 09:00** or **from 17:00**.
- **Add a holiday** starts tomorrow. Choose its days, and whether you’re **Away** or **Free all day**. A holiday on which you’re free can be in another time zone.
- **Change** chooses another time zone. When your times are in another one than this computer, the sheet says so and offers to use this one.
- **Remove my free times** asks first, then takes them and your holidays off the server, and you no longer count.

Others only see that you added these, whether you’re free or on holiday at a time, and your local time. They never see what you entered. On servers that have the achievement for it, adding your free times earns one, and it goes when you remove them. What you or somebody else saved with an earlier version stays, and shows as a week.

On Bigscreen, the plans come first and the calendar after them. Press **Down** from **Up next** to go through **Plan a stream**, the plans and then the calendar, which stands on top only while nothing is planned. While you’re not counted, **Add your free times** stands above the plans. Move through the days with the arrow keys. **OK** on a day plans a stream at its best time, **Up** from the first row leads to your free times, and **Down** from the last row to **Plan it**. **OK** on your own plan changes it. Days and times open as a grid, so that nothing needs typing. On a keyboard you can also type the time, such as 1930. **Back** leaves the grid without a change.

In the week of your free times, the arrow keys go from part to part and to the names around them, and **OK** presses. **Right** from the evenings leads to exact times, holidays and the time zone, and **Down** from the last day to **Save**. **Back** asks first if you changed something. A keyboard does the same with the arrow keys, **Space** and **Enter**, and **Tab** leads on from the week.

### Set up streaming

To stream with OBS, or anything else that streams with WHIP, you need a Broadcast Box bearer token. If you have none, the server can make you one. This needs Matty Plugin 4.15.0 or newer and an administrator who switched it on. Guests and bots can't have one.

Open the Matty panel and choose **Set up streaming**, on the page that asks for your bearer token or under **Plugin access**. That opens the panel as entering a bearer token does, with everything that comes with a stream of your own, and shows where to find the token:

- **Show** puts the token on the screen for 15 seconds, or for 60 seconds on Bigscreen, in letters you can read from the sofa. It goes sooner with **Hide**, when you leave the page and about a second after you minimize Matty. On the desktop it stays while you are in OBS.
- **Copy** also works without showing it. Plasma's clipboard history does not keep it, and it leaves the clipboard when you quit Matty. A click on the token selects all of it for **Ctrl+C**, which does the same as **Copy**. A middle click does not paste it.
- In OBS, under **Settings → Stream**, choose **WHIP**, then enter the address and the token.
- **Make a new one** replaces the token, and the old one stops working. Do that if somebody else may have seen it.

The token is a password. Whoever has it can stream as you. Matty asks the server for it only when you choose one of these buttons, never saves it, and never puts it in a notification.

The server makes a new token by itself when your password or your account changes, for example after an administrator unlinked you, or when an administrator resets the token. A notice at the top of the Matty panel says so until you have shown or copied the new one, and beside the token until you leave the page. The same notice comes if you leave the page before a new one you asked for is there.

**Unlink stream account…** says what you can still do afterwards. Unless an administrator unlinked you, you can set up streaming again at any time.

### Media uploads

On Bigscreen, press **Left** at the start of the composer and **OK** on the paperclip. **Recent** combines Pictures and Videos, including the first level of albums, newest first. Move Left for individual folders, Downloads or the regular file dialog under **Other files**. Press OK on files to select or deselect them across folders. Press **Up** from the top row and **OK** on **Attach** to upload to the draft. Back moves up a folder or cancels the picker. Browsing alone never uploads files. Desktop uses the regular file dialog.

Matty prepares chat attachments locally in the background. Your original stays unchanged. The attachment tile shows compression progress and then upload progress. On TV press **Up** from the composer, select the tile and press **OK** to cancel. Cancelling during preparation sends no file.

- For videos that need compression and are at least 720p or 8 MiB, Matty tries a supported VA-API H.264 encoder first. The tile shows **GPU** during that attempt. The result is MP4 with AAC audio when present. The confined RPM can use Intel i965 and AMD radeonsi when the installed driver and FFmpeg support the encoder.
- Qubes, software-only sessions and unsupported devices use H.264 in software, also as MP4 with AAC. Fedora leaves out a software encoder that works. Matty finds the one in the package `openh264` from Fedora’s Cisco repository, or an FFmpeg with x264. Matty also falls back to software if hardware encoding fails or the result fails validation.
- Without a software H.264 encoder, or if it fails, videos become VP9 and Opus in WebM. All paths target up to 1080p and 30 fps. Only a video that is still over the upload limit, or a lossless one that hardly gets smaller, is retried in software at 720p and 24 fps. Supported lossless audio such as WAV and FLAC converts to Ogg Opus.
- For photos of 128 KiB or more, Matty tries a high-quality WebP with a 2560-pixel long edge. PNG screenshots become a lossless WebP or a smaller PNG, so their pixels stay intact. HEIC and AVIF photos are always converted. Photos go as WebP only to a server with Matty Plugin 4.12 or newer that keeps its files on its own disk, and as JPEG anywhere else. Mattermost’s own previews of a WebP photo are washed out, and the plugin puts them right. Pictures with transparency stay PNG and animated images stay animated. Your Mattermost profile picture never becomes WebP or AVIF.
- Small files and efficient recordings usually skip lossy conversion. Matty still removes identifying metadata. Documents keep their names and contents.

To verify the installed RPM’s GPU encoder without connecting to a server, run `/usr/bin/matty-plasma --check-encoding "/path/to/recording.mp4"` as your desktop user. Choose a high-bitrate SDR recording under your home directory. This uses the normal upload preparation code with the default size limit and discards the output. Only a validated hardware result prints **PASS GPU**. A software retry or an already efficient video reports no GPU result and says whether H.264 works in software.

You can attach up to ten files. Supported local recording files can be up to 1 GiB before compression. The app allows up to 256 MiB per finished upload or the server’s advertised maximum, whichever is smaller. A server or proxy can impose a lower limit. Matty identifies HTTP 413 rejections separately. Clipboard image decoding is limited to 64 MiB.

Each media upload gets a fresh 128-bit random name with the final format’s extension. Matty removes source tags, camera details, timestamps, location data, attached cover art, chapters and embedded thumbnails from supported media. It can refuse files it cannot clean safely, including videos with separate subtitle tracks. It does not redact faces, visible text or sound. Technical details needed for playback, such as dimensions, duration, rotation, codec and animation timing, remain. Removing color profiles may change how wide-gamut colors appear. Remuxing may remove embedded captions or HDR enhancement data.

While the administrators of a server test AVIF with Matty Plugin, **Settings → Chat → Send photos as AVIF (test)** appears. When it is on, Matty also makes an AVIF of each photo that it would otherwise compress to WebP, at a quality that looks the same. It sends the smaller one and then shows both sizes and the extra time there. Small or already efficient photos keep their format and are not compared. The switch is off by default, needs the package `kf6-kimageformats` and has no effect on servers without the test. Mattermost’s website shows an AVIF photo as a file without a picture.

Chat previews hide photo, GIF, video and audio filenames. Captions and document names stay visible. Pictures and video previews fit their own proportions, including when a portrait and a landscape share a row. If a server supplies incorrect dimensions, the row can resize once the preview loads. Open a gallery item to save it. An open picture or video does not show its filename either, and neither does the small player. On desktop you can also hover over a preview to save it directly. On Bigscreen, a picture that makes its post slightly taller than the chat is shown smaller, so that one press moves on to the next post. Press **OK** to see it in full.

### Organize conversations

On desktop right-click a conversation or a category in the sidebar, or choose **Categories** in the workspace menu beside the team name. On Bigscreen open **Channels** and press **DVD Menu** on a category heading to edit it, or on a conversation to move it. Choose **New category** in the category list to create one for the current team. **All categories** also shows empty categories.

- Rename or delete a custom category, move categories up or down, and choose a sort order. Deleting a category keeps its conversations.
- Use **Move a conversation here** to add a channel, direct message or group message. Administrator-managed categories are read-only.
- Press **OK** on a heading to fold it for this session. Use **Collapse by default** or **Expand by default** in category settings to save the preference on the server.

### Channel details and administration

Open **Channel details** from the chat header. On TV press **DVD Menu** or hold **Right** on a post, move right to **Channel info** and press **OK**. **Search here** restricts results to the current conversation. **Links** lists links in the purpose and header. Move up from **Mute channel** to read a long description.

Choose **Manage** in a public or private channel. Matty checks your current roles and offers the actions they allow. The server makes the final decision.

- Change the display name, purpose or header independently. **Channel URL** changes the last part of the link. Review it carefully because existing links and mentions may stop working.
- Use **Add people** to find team members or **Manage members** to remove someone or grant or revoke a channel admin role.
- **Make public** can expose earlier messages and files to other team members. **Make private** keeps existing members. **Archive channel** closes the channel for everyone and clears local history and drafts. These prompts, URL changes and membership changes start on **Cancel**. On TV press **Right** and **OK** to confirm.

In **Browse channels**, search by name or purpose. **Joined** opens an existing conversation. Choose **Join** to become a member. **Create** lets you add an optional purpose and choose a public or private channel. In **People → Group**, pick recipients across searches and remove anyone by choosing their name at the top. One recipient opens a direct message.

**Your stream.** With a linked stream account, **Your stream** at the top of the Matty panel edits the title of your stream and says what is on: a game, or a movie or show, with suggestions as you type where the server can look titles up. It also has the switches for clips of your stream and for downloading them. The switches need Matty Plugin 4.11 or newer. With a chat for streams on the server, a switch for [the one of yours](#chat-with-a-stream) is there too. In voice, **Soundboard** plays the sounds of the server. See [Soundboard](voice.md#soundboard), also for keyboard shortcuts that work in every program.

### Connect Twitch, Steam and Hytale

Open **Your profile → Connected accounts**, or **Accounts** at the top of the Matty panel. Everyone who can open the Matty panel then sees your accounts on your profile and what you play on Steam. While you are live on Twitch, everyone on the server sees that, with your title, category, viewers and picture. The page offers the services that your server has set up, to people who linked their stream.

1. Choose **Connect**. The service's own page opens in your browser. Sign in there, so Matty never sees your password.
2. The page at the end says **Back to Matty**. Your browser may ask whether it may open Matty. Allow it.
3. Matty shows the page again with your account on it.

You have ten minutes for this. **Open again** opens the page once more if you closed it, and **Cancel** ends it. **Disconnect** removes the account from the server, after a question.

Connecting needs Matty Plugin 4.16.0. With an older one, from 4.11 on, the page shows what is connected and leads to the server's website, where you can connect accounts too. It also does so while your links open in another qube, because a sign-in cannot come back from there. On Bigscreen, use Matty on a computer or a phone, or the website. An account that you connect in one place shows in all of them.

The page is there while your server has one of the three services on. Before Matty Plugin 4.14 it does not know of Twitch alone. Where all three are off, disconnect an account on the website.

### Somebody's account

System admins choose **Manage** on a person's profile, or find the person under **Server admin**. There you can make or remove a system admin, turn off two-factor, deactivate or reactivate the account, send a reset email, set a password, sign out one device or all of them, and remove the person from a team. Each change asks first.

On Bigscreen the account fills the screen. Use **Up** and **Down** to choose **Account**, **Password**, **Devices** or **Teams**, and **Right** or **OK** to go in. **Back** leads to the sections again and then to where you came from. **Generate and show** makes a password and shows it. Note it down before you choose **Set password**, because it is gone from the screen afterwards.

### Matty Plugin settings

System admins can change the plugin's settings from here. Open **Server admin** from the workspace menu or your profile and choose **Plugin settings**. This needs Matty Plugin 4.10 or newer.

- Pick a section, or type in **Find a setting**. Edits in several sections are saved together with **Save**. Closing with unsaved edits asks first.
- A saved password or key is never shown. Type a new one to replace it, or choose **Remove the saved one**.
- Under **ntfy**, **Test these settings** sends a test to each topic with what is entered, saved or not, and says what ntfy answered. Nothing is saved by it. This needs Matty Plugin 4.14.0 or newer.
- Under **App check**, a change that would lock out this copy of Matty, or every browser, asks before it is saved. Undo it in the System Console, which stays open to system admins.
- If somebody else changes the settings meanwhile, Matty reads them again and keeps your edits for you to review.
- **Server admin** also lists everybody who **Can’t set up streaming**, because an administrator unlinked them. **Allow again** lets them [set up streaming](#set-up-streaming) once more. Nothing is shown while there is nobody. This needs Matty Plugin 4.15.0 or newer. To unlink somebody, use Matty on Android or the System Console.
- **Streams and bearer tokens**, under **Server admin**, lists everybody who has linked a stream or had one made, and says who looks after its bearer token. This needs Matty Plugin 4.16.0 or newer, with Broadcast Box's admin token entered in its settings. Otherwise the button is not there. **Take over** has the server look after a token that was set up by hand: its owner can look at it from then on, and gets another one when their password changes. The stream keeps its name, its hours and that token, so nothing changes in OBS. The stream then stays with that person for good, so look first at who has which. **Take over all** does it for everybody it can. If the server already looks after another stream of theirs, that one ends. Their row and the question say so first, and **Take over all** leaves that person out. **Reset token** gives somebody a new one, and the one in their OBS stops working. Somebody who has unlinked their stream is only told once they set up streaming again. Nobody's token is ever shown to an administrator. A 24/7 stream can't be taken over: its row says so if somebody has linked it, and otherwise it is not in the list. The server goes by its list of 24/7 streams as you press **Take over**. A stream it looks after already still gets a new token with its owner's new password, whatever that list says later.
- The birthday list and tools such as backups and clip moderation stay in the System Console. Each section names what it has there.

On TV, press **OK** on a choice to open its list, go through it with **Up** and **Down**, and press **OK** to choose. **Back** leaves it as it was.

### Reading messages

By default, the main chat shows thread replies in time order alongside other messages. Above a reply stands the first post of its thread. If the reply quotes a message of the thread, the quoted words and their writer stand there instead, in up to three lines. To quote one, open the thread and choose **Quote** in the menu of the message. Select the reply context to open its thread, at the quoted message if there is one. On TV, hold **OK** and choose **Reply in thread**. Thread drafts stay separate. To group replies under the original message, turn off **Settings → Chat → Show thread replies in main chat**.

A quote names nobody if two people wrote the same words, or until the whole thread has loaded. If its message was changed or deleted since, is not in the thread or could not be loaded, the quote stays in the reply and **View original message** stands above it. The quote also stays in a reply that has other words before it.

Earlier versions wrote the grouped default into every personal settings file. On upgrade Matty treats that value as unset, so the new default or your template setting applies. Your next choice persists. An explicit setting in an older public defaults file still works.

Channels and threads open at the latest message. Up and Down move through posts, pausing within tall messages so you can read each section. If you scroll up, incoming posts preserve your reading position until you jump back to the present.

Matty loads the latest 100 posts in a conversation. During an uninterrupted session, up to six recently visited conversations can reuse [bounded in-memory pages](cache.md) during refresh. Encrypted history remains optional. Matty preserves your reading position as late previews change size and honors JPEG rotation and mirroring in the viewer.

Matty prepares a few nearby posts while you read. Buffered GIFs pause offscreen. Page transitions and wheel and remote scrolling follow Plasma's animation settings.

On the desktop the mouse wheel moves every list, page and dialog by the same distance, which follows the lines per click in Plasma's mouse settings. Quick clicks add up, and lists stop at their ends without a bounce. Scroll bars appear while you scroll or when the pointer is at the right edge. Holding the mouse button and dragging doesn't push a list around as on a touch screen. When you open another chat or a thread, it scrolls in from below while the last one leaves at the top. Turning off animations in Plasma turns off these movements too.

The TV keypad still offers local word suggestions. Matty turns off KDE's automatic spellchecking in multiline fields to avoid a Flatpak dictionary scan under confinement.

The Threads list can show unread conversations only. Reply counts, participant pictures and a new-message divider help you catch up. The member list groups people by presence. Beside a name are the person's level and the awards they show, as many as fit. Hover over an award to read what it is for. Below the name is their status, the game they play or stream, or that they are live. A voice icon on someone's picture shows their call state when the plugin supplies it.

A card in a message, such as an announcement of Matty Plugin, shows the pictures in its text. A picture inside a link works as a button. Matty loads such a picture from your own server, or from another site only where it would load a GIF from it. Otherwise a link with the picture’s words stands in its place, and so it does where links and attachments open in other qubes. With the remote, press **OK** on the message for the links in its card.

GIFs play automatically. Once the image loads, Matty hides the redundant address and keeps the original message available for copy and edit. If a GIF cannot load, its link remains visible. Settings has separate controls for animation and remote GIFs. When your server's Matty Plugin keeps copies of the pictures people post (4.12.0 or newer, if an admin switched it on), Matty asks it for the copy first. Where there is a copy, the site a GIF came from is not contacted from your computer. Without one, remote GIFs use your Mattermost image proxy when available. Without either, Matty permits direct HTTPS media requests to Giphy and Tenor without Mattermost credentials. Qubes defaults block remote GIFs.

GIF search uses Giphy when your server provides a key. With Matty Plugin 4.14.0 or newer your server searches for you, unless an admin switched that off: it asks Giphy for the results and their previews and passes them on, so Giphy sees the server and not your computer. An admin decides with which key, up to which rating, and whether the server keeps what was searched for, the results and the previews for a while. It never keeps who searched. If it can't reach Giphy, the picker says so, and Matty does not ask Giphy itself. With an older plugin, without one, while it starts again or with that switched off, Matty asks Giphy directly. The previews then come through your Mattermost image proxy when available, but directly from Giphy where the server keeps copies of pictures, because it would keep these too. The GIF you send is Giphy's own address either way.

Open the smiley button, press **Yellow** on the remote or press **Ctrl+E**. When available, server emoji open first for chat, reactions and status. Select several server emoji in a row when writing a message. Servers without custom emoji open **All emoji**. For your favorite, choose **Settings → Chat → Double-click reaction** (**Double OK reaction** on TV). A server emoji applies only to your current account. If it is renamed, the shortcut follows the same emoji. If the emoji is unavailable, Matty asks you to choose another before sending a reaction. Choosing a built-in emoji clears the current account’s override and updates the shared default.

On TV, focus starts on the first tile. **OK** selects it. **DVD Menu** or **Left** at the start of a row opens the categories. Use **Up/Down**, then **Right** or **OK**. **CH +/−** pages the grid. **2–9** starts a T9 search with the remote number pad enabled. You can also press **Blue** or move up from the top row to search. **Back** closes the picker. For built-in emoji, use the tone button above the categories. On desktop, search in the small server popup appears for collections with more than twelve entries.

On Bigscreen, **Delete** opens a confirmation with **Cancel** focused. To delete, move right and press **OK** again. Back cancels. An edit, a different conversation or a server switch invalidates the prompt.

Uploads show progress with a picture or video frame when supported. Select a pending tile to cancel its upload, or remove a finished attachment from your draft. On TV press Up from the composer, move Left or Right and press OK. Canceling cannot recall bytes already received by the server.

For up to twelve recently opened channels, Matty keeps the membership list in workspace memory and refreshes it when you return. In the admin session list, Matty appears as **Android · Matty** and **Linux · Matty**, next to devices such as **Windows 10 · Chrome**. The Android app uses the same labels. A GitLab sign-in from Matty Plasma 0.43.0 or Matty for Android 0.1.45 and older shows as Chrome until that person signs in again.

On the desktop, typing **@** opens a list of the people in the chat above the text, with their pictures and both of their names. Go on typing either name to narrow it down. **Up** and **Down** choose, **Enter**, **Tab** or a click takes the person, and **Escape** closes the list. **~** lists channels, **:** lists emoji and **/** lists commands in the same way. There **Enter** only takes a row that you chose with the arrows, and otherwise sends.

Type an emoji shortcode such as `:rocket:` to see the icon in the composer. The original shortcode goes to Mattermost. Fenced code uses KDE syntax highlighting and has a copy action. The usual languages have colors, under names such as `python`, `js`, `bash` or `c++`. Code in others stays plain, and so does a block with a line of more than 1,000 characters. All the code in a message can have colors for up to 300 lines and 5,000 characters. A block that no longer fits stays plain. Of the lists in a message, the first 2,000 items show as a list and the rest as text. Paste a screenshot or files to review the destination before upload. Sending the message is a separate step.

From Dolphin choose **Share with Matty…** for up to ten local files. Select a server and conversation, review the destination and add the files to an unsent draft. Other applications can use `matty-plasma --share /absolute/file` or `matty-plasma --share-text "Message"`. Arguments can appear in process lists and shell history. Use the composer for private text.

[Watch Twitch in Matty](twitch.md) with the installed RPM, a compatible plugin and **Settings → Voice and video → Play Twitch inside Matty**. Disposable links take priority. On the desktop its window floats over Matty, which you can keep using below it. **Back** leaves the stream playing in a bar inside Matty, where **Return to the stream** opens it again.

Photos and videos from one post open in a shared gallery. On the desktop it stays inside Matty's window. **F** or its button shows it full screen, and Escape comes back. With a mouse, turn the wheel to zoom in and out at the pointer and drag to look around in an enlarged picture. Double-click to fit the picture in the window. That only ever makes it smaller, so a small picture keeps its own size. Drag left or right to swipe to the next picture of the post. In an enlarged picture, start the swipe at its edge. On TV a picture fills the screen, and a double click or **OK** switches between that and twice the size.

During playback the controls fade after four idle seconds, including after a seek. Press DVD Menu to toggle them manually. A video that has ended shows its thumbnail until you play it again or go to another place in it. The Matty player keeps a live stream open while you chat. Starting an attachment video pauses a clip or mutes a live stream. To change your profile banner, choose a JPEG, PNG, WebP, AVIF or animated GIF, position the crop and review it before uploading. GIF cropping shares the full animation with display coordinates.

**Settings → Voice and video → Normalize media volume** is on by default. Matty reduces loud passages in chat videos, clips and native live streams. The volume returns gradually as the sound gets quieter, up to the original level. Switching this off restores original playback volume immediately, including for a player in another workspace. It keeps mute, system volume, calls and browser playback unchanged. An offline defaults file can set `settings.normalizeMedia` to `false`.

The [encrypted cache](cache.md) can retain up to 400 recent posts in each of 200 conversations, within 96 MiB. If you enable encrypted history with the desktop wallet, Matty also caches recently viewed authenticated pictures, GIFs and video previews for the saved conversations. It keeps at most 400 cached media files or 96 MiB per account. Turning storage off clears the saved history. External images, full videos and downloads are outside this cache.

### The mark on a picture

Pictures, GIFs, videos and the covers of links have a small mark in their bottom left corner, in the chat and in the GIF picker. It says which way the picture came to this computer:

- **A faint shield**: from your Mattermost server. It is a file on the server, or a picture of another site that the server passed on, through its image proxy, from the copies its Matty Plugin keeps or through its GIF search. The site it is from did not see your network address for it. A GIF search itself can still go straight to Giphy, as described under [Reading messages](#reading-messages).
- **A yellow triangle**: straight from another site, which saw your network address. Resting the pointer on it says so too. That happens to a GIF from Giphy or Tenor and to the cover of a YouTube or Spotify link when the server has no image proxy and no copy of it. It also happens to the previews of a GIF search on a server that keeps copies but leaves the search to your computer.

The mark goes by where the picture was really loaded from. It is drawn over the picture and never in it, so a picture you open, copy or save has none. Very small pictures have no mark, and neither has the full-screen view. To load nothing from other sites, turn off **Allow remote GIFs and Giphy searches** and **Show link preview cards** in the settings.

## Profiles

A click on a picture or a name opens that person's profile, with **Message** selected. Your own opens from your picture. There, the bubble beside your picture sets your custom status, and the choices under your name set your presence. The button on the banner changes it, adjusts the part of a GIF that shows, or removes it. For system admins, the button on somebody else's banner removes their banner or their look. Each award is a square tile. The number on its corner is how many times the person has it, such as the months they won. Click a tile to read what it is for and when it was won. On the desktop, Escape, the round button at the top or a click beside the profile closes it.

On Bigscreen, use Left and Right within a row and Up and Down to move between rows and awards. The award you are on says what it is for, and when it was won, under the tiles. Animated banners pause after a second behind another profile screen.

## Controls

| Action | Key or gesture |
|---|---|
| Switch servers | Ctrl+Shift+S |
| Search messages | Ctrl+F |
| Browse channels | Ctrl+K |
| Matty panel | Ctrl+L |
| Player controls | Ctrl+J focuses the player or the Twitch bar, and otherwise the server's system-wide notification. F shows a live stream or a clip full screen. Back leaves full screen or stops a clip. M toggles mute |
| Gallery | Space on a selected media post, Left and Right to browse, OK to zoom or play, Ctrl+S to save. Mouse wheel to zoom, drag to move or swipe, double-click to fit |
| Paste a screenshot or files | Ctrl+V in the composer |
| Settings | Ctrl+, to open. Escape or a click beside the window closes them on desktop |
| Send or insert a line break | Enter or Shift+Enter |
| Message actions | Right click, long press, or Enter on a selected TV message |
| Favorite reaction | Double-click a message |
| Move between TV channels and chat | Left from chat, then Up or Down and OK to select |
| Back | Escape or remote Back |
| Quit, including tray mode | Ctrl+Q or Quit Matty from the tray |

The workspace menu beside the team name contains channels, categories, people, server plugins and server switching. Your picture and the Settings button are at the bottom left. **Switch server** opens the server list and keeps signed-in accounts connected. **Sign out** removes the saved session and encrypted history for the active account and requests server logout for password and SSO sessions. Personal access tokens must be revoked on the server.

## Install on Fedora 45

**Recommended:** [set up the signed repository](updates.md#set-up-a-fedora-desktop-once) once. It installs Matty and brings new versions with your other Fedora updates.

To install by hand instead, note that Matty comes as two RPMs. One contains the app and the other provides its SELinux policy. Download both and `SHA256SUMS` from the [latest release](https://github.com/vvilla-01/matty-plasma/releases/latest) into one directory, or [build them yourself](development.md#build-the-local-rpm).

The app inside a release carries a list of its files signed with both Matty release keys. **Settings → Verification** checks it, and Matty Plugin 4.9 uses it to recognize the release. The RPMs are also signed with the [package key](updates.md), since release 0.38.0. DNF does not check that signature on a file you downloaded yourself, so compare the checksums and read the [security and trust guide](security.md) first.

Run the following commands from the directory containing the RPMs.

```sh
sha256sum --check --ignore-missing SHA256SUMS
sudo dnf install ./matty-plasma-0.47.0-1.fc45.noarch.rpm ./matty-plasma-selinux-0.47.0-1.fc45.noarch.rpm
/usr/bin/matty-plasma --self-test-selinux
```

**Upgrading a per-user install** — Quit Matty including the tray, then run `./tools/install_confined.sh` from the source directory with both RPMs beside that directory. A signed release needs the package key first: check its fingerprint, then run `sudo rpmkeys --import signing/RPM-GPG-KEY-matty-plasma`. The script installs both packages, refreshes the labels of existing Matty settings, checks the installed files and runs a confined smoke test and an audit review. The previous stock launcher delegates to the system RPM after migration. See [policy scope and verification](selinux.md) for the manual steps and Qubes guidance.

The dedicated domains apply to the RPM launchers. With SELinux enabled, Matty requires enforcing mode and the expected domain. Systems with SELinux disabled lack this protection. Source and per-user installations are development builds without that automatic transition. For a source installation with Fedora dependencies already available, run `./install.sh` as your normal user. It copies the app under `~/.local`. To start directly from this tree, run `./matty-plasma --demo`. See [development](development.md) for the packages and tests. The installer does not change your firewall or enable network services.

## More guides

- [Build and test Matty](development.md) · [Feature coverage](coverage.md)
- [Qubes OS and offline defaults](qubes.md) · [SELinux confinement](selinux.md) · [Signed automatic updates](updates.md)
- [Direct Mumble and plugin voice](voice.md) · [Notifications while Matty is closed](push.md) · [Encrypted history](cache.md)

## License

Matty Plasma’s original code is dedicated to the public domain under [The Unlicense](../LICENSE). Bundled material retains its own terms. See the notices for [Mumble](../matty/Mumble-LICENSE), [emoji data](../matty/emoji-NOTICE.txt), [number-pad data](../matty/keypad-NOTICE.md), [word frequencies](../matty/wordfreq-NOTICE.md), [awards](../matty/awards/README.md) and the [speech model](../data/speech-model-NOTICE.md).
