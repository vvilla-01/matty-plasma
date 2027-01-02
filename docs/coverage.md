# Feature coverage

Compared with [Matty Android 0.1.40](https://github.com/vvilla-01/matty/tree/b4200de48f2cdb9f48d6ca6fd40bc0a2c2b4da79) and [Matty Plugin 4.8.0](https://github.com/vvilla-01/matty-plugin/tree/ff118eddd08b92ed3af8d2b3f0a17d75e0286957), with the desktop app check of Matty Plugin 4.9. The desktop app is a separate 0.47.0 development build. The following describes implemented paths and known limits. The test evidence is in [development](development.md).

## Changes in 0.47.0

- A live stream has a chat of its own. On the desktop it is in a box below the picture, next to the channel you read, with emoji, GIFs, reactions, mentions, editing and deleting as in other chats, but without files and threads. It is in no channel list, and when the stream ends it is deleted from the server. In a wide window it takes the place of the member list below the picture. The × at the top of the box hides it and brings the members back, and the chat button below the picture shows it again. Streamers can turn it off. It needs Matty Plugin 4.17.0 or newer. See [the guide](guide.md#chat-with-a-stream).
- On Bigscreen no keyboard comes up any more while you write with the number keys of the remote. Plasma's own did so in most fields, in the title of your stream among them. **OK** goes on to the next row, and the keyboard is one press to the right of the text. Only where the number keys write no letters, as in passwords, codes and the settings of Matty Plugin, **OK** opens it. See [the guide](guide.md#hp-media-center-number-pad).
- On Bigscreen the forms and lists fill the screen now, like Settings and the page for managing somebody: your stream, your profile, status and look, plans and free times, connected accounts, members, servers, categories, channel details and administration, new channels, the soundboard, quick reactions, Direct Mumble and its sign-in, server plugins, server administration and the settings of Matty Plugin. They were small windows with the fields and buttons of the desktop. In most forms **Save** is at the left, and almost every page has **Cancel**, **Close** or **Back** at the top right. Every row is as high as the ones in Settings, and the keys that work are named at the bottom. **OK** on a choice opens its list, where it stepped to the next one before.
- On Bigscreen the menu of a message also has the buttons and the lists that an integration puts below it. A remote could not reach those before. Every entry of that menu has an icon.
- On Bigscreen following a thread is one of the large buttons at the top of it, and the names of files, link previews and reactions are easier to read from the sofa.
- On Bigscreen the icons of all buttons and menus are drawn with the same line, on the home screen and in the channel list and the emoji picker too. Some were thin and a few only filled squares.
- A plan that somebody shared in a chat has the card that it has on Android, on the desktop and on Bigscreen: how far off it is, the faces and names of those who are in, **Join**, and the wide picture of the movie or game if its title was looked up, on Android or in the web panel. Once its time has come and somebody in it is live, **Watch** opens their stream. Before, it was a small box with the date.
- On Bigscreen **OK** on such a post opens the plan full screen, with the cover, what the movie or game is about and **Join** already selected. **Back** returns to the post. Hold **OK** for the message actions. See [the guide](guide.md#chat-and-media).
- A plan that is over and one that was cancelled say which of the two it is.
- On Bigscreen you can see who is watching a stream: a few faces and names on its card and in the controls of its player, and a list of everybody behind **OK**, which leads to their profiles. It needs no newer Matty Plugin, and shows nobody while an admin has the names off. Before, there was only a number. See [the guide](guide.md#chat-and-media).
- If the server shows who is watching, the number of people watching counts somebody with two players once, as on Android.
- **OLED burn-in protection** on Bigscreen also takes a dark break of one minute about once an hour, without a setting of its own. It waits until nobody has touched the remote for a minute and never comes while a video or stream plays. Any button ends it. See [the guide](guide.md#oled-burn-in-protection).
- The viewer for pictures and videos no longer shows file names, on the desktop either, and neither does the bar of a video that plays on while you browse. Matty gives what you send a random name anyway.
- In a desktop window the bar at the top is as high as the one of Dolphin, 46 pixels instead of 62 with KDE's usual settings, and follows KDE's font and icon theme. The name of a channel and its description share one line, and so do the names of the team and the server.
- The Matty logo at the top left is gone in a desktop window. The name there opens the list of servers, and a number beside it counts what waits on the others. Bigscreen keeps the logo.
- Icons have KDE's sizes, 22 pixels in bars and 16 pixels beside words, and are KDE's own in profiles and Settings too. A few of them were only filled squares before.
- The lines beside the channel list and the member list and the one below the bar have the colors that Dolphin gives them, also while another window is in use.
- What **@**, **~**, **:** and **/** offer while you write is a list of its own above the text in a desktop window, with the alternating rows of Dolphin. People show with their picture, name and user name, can be found by either name, and are chosen with the arrow keys, Enter, Tab or a click. Before, the names stood among the messages like text. Bigscreen keeps its rows.
- In a desktop window **Send**, the text and **Attach files** take the first click while the emoji and GIF picker is open. Before, that click only closed the picker. After a click on **Send** the cursor stays in the text.

## Changes in 0.46.0

- **Your profile → Connected accounts** connects your Twitch, Steam and Hytale accounts, where this was only possible in a browser or on Android before. You sign in with your own browser, and it brings you back to Matty. It is also at the top of the Matty panel. Connecting needs Matty Plugin 4.16.0. On Bigscreen it shows what is connected and can disconnect it. See [the guide](guide.md#connect-twitch-steam-and-hytale).
- **Server admin** has a page for everybody's stream. An administrator can have the server look after a bearer token that was set up by hand, for one person or for all of them, without a change to the stream, and can give somebody a new token. It needs Matty Plugin 4.16.0. See [the guide](guide.md#matty-plugin-settings).
- The notice about a new bearer token also names a reset by an administrator.
- **When everyone’s free** asks for one thing only: when you are usually free. Press the mornings, afternoons and evenings of a week, or set exact times. It asks whoever is not counted yet with a button of its own, on Bigscreen above the plans. What you saved before shows as a week, and it still works with Matty Plugin 4.14.0. See [the guide](guide.md#plans-and-when-everyones-free).
- The calendar there says what its times are and what its colors mean, and names the days of the week by more than a letter.
- Adding your free times earns an achievement. Its coin shows on profiles and beside names, as far as the server has it. Nothing says what somebody entered.
- When the remote comes down to the calendar under the plans, all of it is on screen.
- **Settings → Notifications → Also notify for every message in unmuted channels** shows each new message, on the desktop and on Bigscreen. It is off at first. Without it a message in a channel often makes only a sound. On Bigscreen, notifications over other apps need a program that shows them, which Plasma does not have there yet. See [the guide](guide.md#find-unread-chats).
- In a desktop window the theme **System** has exactly the colors of Plasma's color scheme, so Matty matches Dolphin and other KDE applications beside it. Before, only the accent was the same. With **Light**, **Dim** and **OLED**, KDE's buttons, fields, menus and title bar take on Matty's colors.
- One line runs below the tops of all columns. The one above the envelope was two pixels too high.
- The circles of profile pictures are smooth, in lists, in messages and on opened profiles, also with a scaled display.
- The sidebar has four entries: **Search**, **Activity**, **Mumble** and **Matty**. Activity brings together what is unread, mentions, threads and saved posts. A right-click on a conversation or a category edits its category.
- **Settings** has its pages on the left and shows one at a time. Dialogs with nothing to save close with **×**, **Esc** or a click beside them.
- On Bigscreen a second mention within a few seconds has its banner too, and none is hidden by the on-screen keyboard or by the clock of a resting screen.
- The banner for a direct message says so, instead of that you were mentioned, and an earlier mention in a channel no longer makes each later message there look like one.
- A muted channel in a team you have not opened yet no longer brings a banner.
- **Mark as read** works for a thread you do not follow. The server has nothing to mark there and answered with an error.
- On the desktop a clip opens over the page, inside Matty's window, and a video from the chat stays in the window as well. Before, both took the whole screen. **F**, a double click on a clip or the button shows it full screen, and Escape comes back. See [the guide](guide.md#chat-and-media).
- A maximized window is maximized again after full screen. Before, it came back in its smaller size.
- A live stream that you start in a low window begins in the bar, not in full screen.
- When a web server in front of Mattermost refuses requests for a while, Matty stays signed in and keeps saved and unsent messages.
- What you read on another device or in the browser is read here at once, also on a server in the background.
- With encrypted recent messages on, a conversation with new messages opens with the saved ones at once, and the new ones follow.
- Matty reads settings that a newer version has added something to, and leaves the addition in the file. A settings file that it cannot read is kept as `settings.json.bad` beside the new one. See [going back to an older version](updates.md#go-back-to-an-older-version).
- A notification for a message in a channel names the server first, then the channel and the sender. Names show characters such as `&` as they are.
- The tray menu can mute and stop a video from the chat too.
- A message that Matty cannot draw shows as its plain text, and two pictures written directly behind each other have a name and a link each.
- Code in a message has colors in the usual languages and up to a usual length, and stays plain otherwise. See [the guide](guide.md#reading-messages).

## Changes in 0.45.0

- A reply that quotes somebody shows the quoted words and who wrote them above it in the main chat, where the first post of the thread stood before. A quote at the start of a reply is not repeated in the message. This also works for quotes made in a browser, on Android and in earlier versions, and for threads older than the loaded messages. Nobody is named when two people wrote the same, or when the words are not quite those of the message. A click opens the thread at the quoted message. See [the guide](guide.md#reading-messages).
- **Quote** puts the quote on lines of its own with a blank line below. Before, the answer became part of the quote.
- **Set up streaming** has the server make you a bearer token for OBS, without asking an administrator for one. The page of your stream account then shows it for a moment, copies it or replaces it, and says when the server made another one. It needs Matty Plugin 4.15.0. See [the guide](guide.md#set-up-streaming).
- **Server admin** lists whom an administrator kept from setting up streaming, and can allow it again. It needs Matty Plugin 4.15.0.
- What Matty called your stream token is now your bearer token everywhere, as OBS and the other Matty apps call it.
- The question before you share a clip or unlink your stream account closes once you confirm it, and the arrow keys and a remote reach everything on the page of your stream account.
- When a system admin has a password made for somebody, it has 43 characters, with extended ones such as Æ and ¶ among them, and at least 300 bits of entropy. Before, it had 16 characters and under 100 bits, unless the server asked for longer ones.
- The on-screen keyboard on Bigscreen has accented letters and the other characters of extended ASCII. See [the guide](guide.md#hp-media-center-number-pad).
- YouTube links open in VacuumTube, OpenTubeX or FreeTube, whichever is installed, or in the one you choose under **Open YouTube in**. With OpenTubeX, videos and music from Twitch, Rumble, Kick, Odysee, SoundCloud and other sites open there too. The menu of a link offers the other apps and the browser. See [the guide](guide.md#chat-and-media).
- When a video or clip ends, its thumbnail shows behind the play button instead of its last picture, which is often black. On Bigscreen the viewer no longer names the file.
- Pictures, GIFs, videos and covers in the chat and in the GIF picker have a small mark in their corner that says which way they came: a faint shield for what your server handed out, a yellow triangle for what came straight from another site. See [the guide](guide.md#the-mark-on-a-picture).
- On Bigscreen, **Manage** on somebody's profile opens a page made for the remote instead of the desktop's dialog. It fills the screen like Settings, with **Account**, **Password**, **Devices** and **Teams** on the left and one wide row for each thing you can do. Signing out one device or removing somebody from a team was out of the remote's reach before. A line at the bottom says what was done. **Back** leads to the sections and then to the profile. See [the guide](guide.md#somebodys-account).
- The picture on the TV home moves a little away from the focus, and the tiles above it look like frosted glass with a soft shadow. The menu stands still, and nothing moves where Plasma's animations are off.
- A custom status that never clears can be saved again. With a remote, **Clear after** steps through its choices.
- The people found under **Server admin** can be reached with the remote and with **Tab**.
- The button that approves a change to somebody's account says what it does. A quick second **OK** or **Space** no longer approves a question that has only just opened.

## Changes in 0.44.0

- Profiles take less room. The level is a small ring beside the name. Point at it, click it or reach it with the remote to read how far the next level is, the rank and the messages that counted.
- The services somebody connected show as small Steam, Twitch and Hytale icons beside their @username. Steam and Twitch open their page, Hytale copies the name. Twitch needs Matty Plugin 4.14.0.
- While somebody streams, their profile shows the picture of the stream, as far as the server takes previews. A click on it watches.
- The awards on a profile no longer say how many there are in all.
- **Plugin settings** has a button under **ntfy** that sends a test with what is entered there, before you save it, and says what ntfy answered. It needs Matty Plugin 4.14.0. See [the guide](guide.md#matty-plugin-settings).
- **When everyone's free** stands above the plans. Add your work hours and holidays, and it shows the best time to start on each of the next two weeks' days, on every person's own clock. Nobody sees the hours you entered. **Plan a stream** makes a plan here, and you can change your own. Taking a plan down is still for Android and the web panel. Free times, work hours and holidays need Matty Plugin 4.14.0. See [the guide](guide.md#plans-and-when-everyones-free).
- GIF search goes through your server, so Giphy sees the server and not you, unless an administrator switched that off. The server can have a Giphy key and a rating of its own. It needs Matty Plugin 4.14.0. See [the guide](guide.md#chat-and-media).
- The achievements have two new families, for opening the official Matty for Android and the official Matty Plasma. A signed Matty Plasma earns its own on servers that do not verify computers too. See [verification](verification.md#the-achievement-for-the-official-app).
- Cards in messages show their pictures as buttons and banners, so the server's ready-made announcement of the Matty apps looks as it does in a browser.
- A GIF you just picked shows at once on servers with Mattermost's image proxy on. Before, a link stood in its place until the next start.
- A click on a GIF, an emoji, a sound or something in a profile no longer also presses a link or button in the chat behind it.
- **Server plugins** lists the Matty Plugin under its own name and icon with a short description, whatever the server calls it.
- An administrator's list of somebody's devices says **Linux · Matty** and **Android · Matty**. A sign-in made with an older version is named that way here too, except one through GitLab, which gets the name at the next sign-in.

## Changes in 0.43.0

- Profiles have a new look, on the desktop and on Bigscreen: the banner from edge to edge, the custom status in a bubble beside the picture, **Message**, **Mention** and **Manage** side by side, the level in a ring, a card for a live stream with **Watch**, and the awards as square tiles, with a number on the corner of one won more than once. Without a banner the top takes the person's own color. On the desktop a click beside a profile closes it. What changes or removes a banner is behind the button on the banner. See [the guide](guide.md#profiles).
- A server's **System-wide notification** shows as a bar above every page, on the desktop and on Bigscreen, in the colors its administrator chose. It changes at once, opens to the whole text with its links, and can be dismissed where the administrator allows that. See [the guide](guide.md#system-wide-notifications).
- On Bigscreen, **Up** from the top row of a conversation reaches the controls of a call or a player. **Links and hashtags** also lists links that have a title.
- The soundboard keeps to the wait the server sets, and its bars run evenly. With Matty Plugin 4.13.0 the wait is exact, and one that follows a sound you played on another device shows here at once.
- The TV home shows the server's emblem from the Matty Plugin instead of the landscape with the moon. It can be an SVG. Each server has its own, and a server without one keeps the landscape.

## Changes in 0.42.0

- **Direct messages** on the desktop lists all your direct and group messages, with a search field. Online, away and offline dots stay current and no longer disappear when somebody changes their profile.
- The member list shows awards beside names, colors the names and says what people are doing. Offline people are dimmed.
- New messages make a soft sound. **Settings → Notifications → Sound for** offers all messages, mentions or none. Muted chats, Do Not Disturb, deafening and dictation silence it.
- The server's soundboard plays while you are in voice, from the call bar and the **Voice** tab. On the desktop a sound can have a shortcut that works in every program.
- **Your stream** in the Matty panel changes your title, what is on and what others may do with clips of your stream, as far as the server's plugin supports each part.
- In the picture viewer the mouse wheel zooms, a drag moves a large picture or turns the page, and the next picture slides in.
- A right-click on a link offers **Open link** and **Copy link** for that link. YouTube and Spotify previews show their cover on servers without an image proxy too. See [Media and links](guide.md#chat-and-media).
- Lists scroll in the same way everywhere, with the wheel, a touchpad and the scroll bar. The wheel no longer changes a setting it passes over.
- Moving WebP pictures play as GIFs do.
- On a server whose Matty Plugin keeps copies of pictures from other sites, posted pictures, GIFs and covers come from the server first.
- The tray icon shows only while **Keep running in the system tray when closed** is on.
- The Twitch player stays above Matty's own window on Wayland. The width you give a stream beside the chat is remembered.
- A video keeps showing when you switch servers and enlarge it again. **Install** for a newer Matty Plugin first checks that the server's Mattermost is new enough for it.
- Dictation understands more. A newer offline English model replaces the old one, writes punctuation and capitals, and copes better with fast speech, echo and a TV in the background. It knows the names of members and channels.
- Dictation no longer loses sound while the interface is busy, and it hears the last word when you release the key early. Matty's own videos and streams stay silent while you dictate.
- On Bigscreen, a picture that makes its post slightly taller than the chat becomes small enough to fit. One press moves on to the next post.
- Screenshots are sent as lossless WebP where that is clearly smaller, and photos as WebP on servers whose Matty Plugin keeps their previews right. Elsewhere photos stay JPEG. Profile banners and pictures behind names are WebP on servers whose Matty Plugin takes it, and otherwise JPEG or PNG as before.
- Videos are sent as H.264 in MP4 also without a graphics card for it, if a software encoder such as Fedora’s `openh264` package is installed. Otherwise they still become VP9 in WebM. See [Media uploads](guide.md#media-uploads).
- Profile banners can come from a WebP or AVIF file.
- AVIF pictures show in the chat instead of an empty tile.
- While a server tests AVIF with Matty Plugin, a switch in the chat settings also makes photos in that format, sends the smaller file and compares the two.

## Changes in 0.41.0

- Matty no longer reads or writes your personal files itself. A helper shows the desktop's file dialog and hands over what you pick. In 0.40.0 and earlier, a compromised Matty process could read ordinary files in your home directory and create files that run at your next login. See [SELinux](selinux.md#your-files).
- Files you attach, voice calls and Mumble voices are processed in separate programs, as pictures and videos already were.
- Matty plays and records through a filter, which keeps the sound of other programs away from it. It reads the state of the network through another one, which refuses the rest of the system bus.
- The key that proves this computer to a server stays in the wallet helper, with the same fingerprint as before.
- Exported defaults and saved downloads get the usual SELinux label of their folder.
- On the desktop a live stream plays beside the chat, or above it in a narrow window. A Twitch stream floats over Matty in a window of its own. Neither blocks the chat.
- Leaving a Twitch stream keeps it playing. A bar with a still picture returns to it, mutes it or stops it. See [Twitch](twitch.md).
- Stream and clip pictures, profile banners and pictures behind names show again when you are signed in. They were missing since 0.38.0. Failed pictures are asked for again.
- The picture behind a name is blurred less.

## Changes in 0.40.0

- Matty no longer reaches the saved passwords of other programs. A small helper in its own SELinux domain reads and saves Matty's own entries. Saved logins stay. See [SELinux](selinux.md#session-bus-and-session-sockets).
- The session bus filter passes single functions instead of whole programs. In 0.39.0 and earlier, a compromised Matty process could run scripts in Plasma's own shell, outside its sandbox.
- Videos and clips played in full are decoded in the separate media program too. Voice and files you attach are still processed in the main program.
- Files in `~/.local/share` can no longer be attached from the RPM, because KWallet keeps its file there. Copy them to another folder first.

## Changes in 0.39.0

- Matty starts again. The session bus filter of 0.38.0 refused the name that every normal start needs, so 0.38.0 quit before it opened a window.
- **OLED burn-in protection** appears under **Settings → Appearance** with the OLED theme and starts on. It moves and softens the picture, dims it when idle and shows a drifting clock on Bigscreen. See [the guide](guide.md#oled-burn-in-protection).

## Changes in 0.38.0

- Pictures, video thumbnails and live streams are decoded in separate programs with their own SELinux domains. See [security](security.md).
- The session bus is filtered. In 0.37.0 a compromised Matty process could use it to start programs outside its sandbox.
- Packages are signed and update through DNF, Discover and Qubes Update. See [updates](updates.md).
- System admins can change the settings of Matty Plugin 4.10 under **Server admin → Plugin settings**. See [the guide](guide.md#matty-plugin-settings).

## Changes in 0.37.0

- A signed copy can prove itself to Matty Plugin 4.9 where an administrator accepts computers. [Verification](verification.md#proving-this-computer-to-a-server) shows this computer's fingerprint and the server's reason.
- Members let in without a stream account can vote on clips and join plans where the server allows it.
- With Matty Plugin 4.8, names show levels, profiles show a rank card and **Boards** lists chat levels.
- Profile looks set your name color, the background or picture behind your name, and a profile accent. Open **Your profile → Your look**. Colorful names follow the existing **Color names in chat** setting. GIFs behind names show their first frame.
- **Plugin access** shows the server's WHIP address for OBS and similar apps.
- Plugin voice can use TCP on servers that offer it. Leaving a call tells the server at once.

## Changes in 0.36.0

- **Unread** brings mentions, direct messages and channel activity from connected servers together. Press **Ctrl+U** or use **Guide** twice on an HP MCE remote.
- Bigscreen Home, chat, the channel list, the plugin panel and Settings show pending activity. In-app banners respect notification and preview settings.
- A covered or minimized conversation stays unread until you return to its latest messages. The list also follows read receipts from other devices.

## Changes in 0.35.0

- Matty opens with a spinning logo while it restores the initial workspace. Bigscreen goes directly to Home without displaying the server picker or a partially loaded channel list first.

- [Verification](verification.md) shows app file integrity, the plugin manifest and the server session separately. Signed builds require both Matty release signatures. Unsigned builds say so.
- Plugin requests identify Plasma for app checks and minimum versions. Server refusals revoke protected actions for the affected account. Plugin 4.7.0 only accepts Android hardware attestation.

## Changes in 0.34.0

- Channel history and new replies appear together by default. **Settings → Chat → Show thread replies in main chat** switches back to grouped threads. Replies sent from notifications stay in their thread.
- Configure destinations for web links, YouTube, other media and documents in **Privacy and Qubes OS**. See [Qubes setup](qubes.md) for disposable templates, named qubes and the view-only attachment workflow.

## Changes in 0.33.1

- Bigscreen uses antialiased curves for the composer, channel tools, media controls and other TV icons. Desktop controls keep the KDE icon theme.

## Changes in 0.33.0

- Hold Record on the remote or F9 in chat for offline US English dictation. Release to insert the transcript into the draft. Review and send it yourself.
- **Voice and video → Microphone** selects a local input for dictation, direct Mumble and the voice bridge. The default follows KDE. Capture stops if you change the input or unplug a selected microphone.

## Changes in 0.32.1

- Down from Voice focuses the first available Join or Move button. On the two-column TV layout, Left opens the controls column and Right returns to the same channel.

## Changes in 0.32

- Full-screen Matty Plugin live playback fades its controls after 3.5 idle seconds. OK reveals the controls and Back still docks the player.
- The profile header places the avatar, name and presence on the selected banner. Other people's profiles open on Message. Android sessions use the same device naming rule as Matty Android.
- The workspace rail uses a transparent background and a thick outline for the selected team. Remote focus has its own outline.

## Changes in 0.31

- Plugin playback smooths relay clock corrections, keeps adjacent audio samples together and avoids repeated PulseAudio clock jumps. Optional `--live-timing` counters help distinguish packet loss from local timing changes.
- Closing from Bigscreen Tasks ends playback and releases the session. Ordinary minimize and desktop tray behavior are preserved. The audio device monitor exits if the parent process dies.
- Member updates reuse rendered messages. A busy channel can merge new posts into the first page without restarting its download. A stalled WebSocket handshake has a deadline, and recovered accounts catch up after the first connection gap.

## Changes in 0.30

- Native Matty Plugin streams present the latest clocked video frame without polling the UI at 50 Hz. The audio path handles changing latency and lost Opus packets.
- Bigscreen profiles use the TV action buttons. Up and Down move between rows and into awards, keeping the preferred column through shorter rows.
- The installed RPM can check the hardware upload encoder in its enforcing SELinux domain on a local recording without uploading it.

## Changes in 0.29

- The TV attachment picker combines recent Pictures and Videos with a folder browser and in-memory previews. VA-API can encode large videos on supported hardware. Qubes and software sessions keep the software encoder.
- TV themes preview while highlighted. Left and Right move between channels, shortcuts and teams. Down returns from Earlier messages to the timeline.
- TV live actions use icons with accessible names. Uploaded video controls fade after seeking.

## Changes in 0.28.1

- Server-aware file limits, a smaller retry when an encode exceeds the limit, separate compression and upload progress, and serialized large transfers.
- Media uploads use fresh 128-bit filenames and discard source metadata even when the audio or video is already compressed.

## Changes in 0.28

- Automatic local compression covers the file picker, drag and drop, clipboard attachments and Dolphin. Cancel from the upload tile during preparation or transfer. The app checks recording duration, stream types and size before sending an encoded file.

## Changes in 0.25

- The latest 100 messages can appear from the session cache while a channel refreshes. The timeline anchors the selected post as images and older history arrive. Static pictures honor EXIF orientation.
- **Settings → Controller** shows the HP MCE 438584-001, a basic TV remote and a keyboard. DVD Menu or a long Right press reaches channel tools without relying on Plasma’s Info key. Keyboard users can add Vim shortcuts.
- YouTube and Spotify cards use native controls and bounded artwork. Spotify links can open directly in the Spotify Flatpak. Copied Spotify embed markup can carry compact sizing and dark-theme preferences.

## Changes in 0.24

- Press **Info** or **Menu** in Bigscreen chat for the labelled channel tools. Direct and group messages live under **Messages** on Home.
- A single **OK** opens a link, presents multiple destinations or plays an uploaded video full screen. YouTube previews support direct VacuumTube handoff. Disposable-qube routing retains priority.
- Returning to recent chats reuses their rendered pages in memory. Small images have a separate cache and missing video thumbnails can recover from limited file reads or playback.
- Loading history preserves the selected message during key repeats. Adjacent copies of the same server emoji are visible in the draft.

## Changes in 0.23

- Bigscreen restores **Open conversation** after automatic sign-in. Returning from a live stream keeps the remote on visible controls, even after a refresh or a server switch.
- Press **OK** once on a photo or decoded GIF for a full-screen view, hold it for actions or press it twice to react. Choose a server emoji for the current account in **Settings → Chat**. The same choice works on desktop with a double-click.
- The Settings section list stays in place. The incoming settings move vertically. Live cards and the end-of-clip replay prompt use shorter labels.

## Changes in 0.22

- Mixed photo and video previews use each file's proportions. The timeline reuses text documents, prepares nearby posts ahead of the remote and pauses offscreen GIFs. Home, chat, the guide, search, settings and the plugin panel animate without delaying remote input.
- Supported YouTube links prefer VacuumTube on Fedora. The browser remains available and disposable qubes retain priority. See [chat and media](guide.md#chat-and-media).
- [Offline T9](prediction.md#improvements-in-022) recognizes additional chat shorthand and improves next-word and two-digit predictions.
- Cold-start portal registration, quitting while the tray is enabled and a KDE dictionary lookup under SELinux have targeted fixes. See [confinement](selinux.md).

## Changes in 0.21

- [Categories and channel administration](guide.md#organize-conversations) work on desktop and Bigscreen. Category changes apply to your sidebar in one team. Channel changes affect other members. The [Mattermost channel API](https://github.com/mattermost/mattermost/blob/master/api/v4/source/channels.yaml) and your current roles determine which changes are available.
- The TV home starts on **Open conversation**. **Messages** opens the inbox without focusing a text field. Closing Settings restores remote focus. The reaction editor and its picker appear above Settings. Voice login, session recovery and confirmation dialogs use TV controls. Scrolling no longer shows direction notices.
- Live post and reaction updates reuse formatted text, media and cards for unaffected messages. Repeated presence reports with the same status skip the roster rebuild. [Offline T9](prediction.md#improvements-in-021) uses sentence openings, related words and two-digit prefixes to rank suggestions.
- The RPM can start minimized and restore saved sessions at graphical login. This user preference is off by default and stays out of [Qubes templates](qubes.md). With SELinux enabled, the [RPM launcher](selinux.md) requires enforcing mode. It clears inherited Qt and GStreamer plugin paths and debug settings. The transport limits incoming buffers and filters additional secrets from server errors.

## Earlier versions

Version 0.20 brings the [Android clip viewer](https://github.com/vvilla-01/matty/blob/130fa5081dcbb2047b52de190a2e76e640cb715f/app/src/main/java/ceo/villa/matty/plugins/villanet/VillaNetUi.kt) controls into full-screen playback. Where allowed, viewers can vote, save or share without leaving the clip. Matty fetches the individual clip details for a shared post. On seekable media it skips the keyframe lead-in specified by the server, including on replay. Back discards the video and leaves a replay action on the card. Live streams can still be minimized.

The six quick reaction positions accept shared built-in defaults and account-specific overrides, including custom server emoji. The TV editor works with the D-pad and OK. The message list now requests only the rows it displays and updates changed rows in place. The offline keypad uses up to three preceding words.

Version 0.19 extends [channel details](https://github.com/vvilla-01/matty/blob/130fa5081dcbb2047b52de190a2e76e640cb715f/app/src/main/java/ceo/villa/matty/ui/home/ChannelScreens.kt) to show separate purpose and header sections, remote scrolling, link selection, guest and pin counts where available, and conversation search in direct and group messages. Search uses the current team’s Mattermost search with a channel filter and discards results from any other channel. A server that does not support a particular conversation filter may return no results.

The [emoji picker](https://github.com/vvilla-01/matty/blob/130fa5081dcbb2047b52de190a2e76e640cb715f/app/src/main/java/ceo/villa/matty/ui/picker/ExpressionPicker.kt) starts with custom server emoji where supported. The TV version has a category list, page keys, grid focus and number-pad search. Bigscreen message deletion and leaving a conversation use Cancel-first confirmations.

Version 0.18 added the [Android channel and recipient workflows](https://github.com/vvilla-01/matty/blob/130fa5081dcbb2047b52de190a2e76e640cb715f/app/src/main/java/ceo/villa/matty/ui/home/ChannelScreens.kt). Browse channels shows membership, visibility and purpose. Channel creation takes an optional purpose of up to 250 characters. People shows presence and supports reviewing or removing recipients across searches. In Group, selecting one person starts a direct conversation. Matty keeps the selection available after a server error. Directory results depend on the current team, server permissions and loaded pages.

Media previews omit filenames while retaining captions, document labels, accessibility names and original download names. [T9](prediction.md) inserts spaces on acceptance in chat and uses conversational suggestions across a variable middle word.

Version 0.17 brought the Android Activity feeds together. On TV, use **Activity** on Home. On desktop choose **Mentions**, **Threads** or **Saved**. Mentions uses the current team’s Mattermost search for your @username and requests 60 results. It does not collect every @channel notification or notify-key match. Saved posts are account-wide. Threads cover the first 60 with an unread filter. Choose the active tab again to refresh. Exact reply targeting depends on the loaded thread and access to its channel.

Bigscreen now clears idle mouse hover and uses its own quit prompt. [Offline T9](prediction.md) ranks conversational continuations and completes likely words after two digits. Post links target a reply inside the loaded thread. Matty does not automatically join channels from linked posts. The link picker lists up to 64 distinct destinations per post.

## Current coverage

| Area | Included in this build | Remaining differences and limits |
|---|---|---|
| Accounts | Concurrent connections to several Mattermost servers, quick switching, isolated drafts and uploads, independent retries and network recovery, password plus MFA, personal token, GitLab, wallet restore, optional minimized startup at login and offline defaults | One user per normalized server URL and one foreground workspace. One voice call and one plugin player can stay active on their original servers across switches. Chat video can continue in a mini-player. Plugin actions use the selected server. Qubes starts with storage and automatic sign-in off. |
| Conversations | Team unread indicators, category creation, renaming, sorting, reordering and deletion, conversation moves, folding, channel browsing and creation, details, mute, leave, direct and group inbox, presence, typing, live updates, voice rooms, speaking indicators and reconnect | Administrator-managed categories are read-only. Folding a heading is temporary. The default collapse setting is saved on the server. |
| Channel management | Display name, URL, purpose, header, member additions and removals, channel admin roles, public or private visibility and archiving | Public and private channels only. Town Square keeps its URL and visibility and cannot be archived. Member lists stop at 5,000 and management searches return up to 50 results. Server policies may restrict changes. Restoring archives and permanent deletion are unavailable. |
| Messages | Markdown, mentions, channel links, emoji, edit, delete, configurable quick reactions, a searchable server emoji popover, who reacted, compact spacing, independent typing controls, optional link cards and immediate GIF sending, pin, save, copy, quote, unread, search, new-message divider and automatic earlier pages near the top | KDE syntax highlighting, emoji shortcodes in the composer and edit-window checks use server metadata. Custom emoji use still thumbnails. The server has the final say on edits. Double-click and double-OK favorites support server emoji. Favorite and quick reaction overrides are local to the account on this installation. Recents are scoped to a live login. |
| Threads | Collapsed or inline replies, inline quotes, participant pictures, unread thread filter, follow, unfollow, per-thread drafts and read updates | Opens up to 200 posts in one thread. Drafts are held for the current session. |
| Files | Photo and video metadata cleaning for supported formats, native picker, Dolphin file sharing, text shares, clipboard and drag-in uploads, per-file progress, sanitized picture and video frame previews, cancellation, downloads, gallery with wheel zoom and swipes, inline GIF playback with link fallback, video posters, Qt video, YouTube and Spotify cards | 64 MiB per upload, up to 10 files. Video playback buffers up to 128 MiB. A preview uses the first 2 MiB, so some files show only a play icon. Upload previews are transient. Unsupported or slow video decoders fall back to a file icon. Codecs vary by machine. Cards use server metadata, covers from YouTube and Spotify, and local icons if artwork is unavailable. |
| Social | Profiles, custom status with emoji and expiry, local time, presence and voice indicators, availability, photo, 3:1 banner editor with animated GIF support, last seen, play activity, voice, live with the stream's picture, connected Steam, Twitch and Hytale accounts, connecting and disconnecting your own, and illustrated awards with the months they were won where available | Accounts are connected through your own browser, so not on Bigscreen or with links that open in other qubes. Stills are cropped locally. GIFs share the entire animation. The emoji index reads up to 100 pages of 200 entries. Giphy search needs the remote GIF setting and a server key, and goes through the server where its Matty Plugin (4.14.0 or newer) offers that. |
| Integrations | Slash commands and completion, post buttons, selects, native dialogs, installed plugins, admin people/session controls, Matty Plugin settings and updates | Third-party web UIs and arbitrary plugin JavaScript are unsupported. Admin operations need server permissions and live validation. |
| Matty Plugin | Revision 4 access, server name, token unlock, setting up streaming with a bearer token of the server's making, events, signature checks, the server's copies of GIFs and covers from other sites, GIF search by way of the server, live WHEP, shared clip and plan cards with remote actions, clips and votes, kept-clip ranks, cancellable clip downloads with per-clip progress and TV quick save, planning a stream and changing your own plan, plan joins and shares, your free times and holidays, when everyone’s free over the next two weeks and at a time you choose, boards, clips over the page or full screen, live player beside the chat, full screen or as a bar, the chat of a live stream below its picture, with a switch for your own stream, background live audio with muted timeout, embedded Twitch, direct Mumble and optional bridge with per-call output, playing the soundboard, desktop shortcuts for its sounds, editing the title, what is on and the clip switches of your own stream | One stream at a time. The chat of a stream is on the desktop only and not in full screen, and takes no files. Sounds are added and removed in Matty on Android or the web panel. Taking a plan down and looking up its title need those too. Twitch needs the RPM browser helper, an eligible account, supported codecs and an enabled plugin. Android hardware attestation is unavailable. Protected routes can be denied on Android-only servers. |
| Direct voice | Integrated Mumble via TLS and Opus, per-site default in the plugin panel, server pin, channel tree, initial mute, push to talk, server mute, deafen, per-call output device, sound cues, muted reconnect, headset loss protection and lock screen call controls | See [Voice](voice.md) for identity and transport limits. |
| Notifications | Simultaneous KDE alerts, per-server counters, scoped read and inline reply, open on the originating server, mute and DM controls, hidden previews, a sound for new messages that follows Do Not Disturb, the server's system-wide notification, optional tray and per-server [UnifiedPush](push.md) | Closed-app alerts need an available distributor and wallet. Open Matty for reply and read actions. Missed alerts are not guaranteed to be backfilled. Action support depends on the desktop notification service. The system-wide notification is written in Mattermost's System Console. |
| Storage | Optional encrypted posts, names and viewed private chat images, GIFs and video previews, incremental updates, board and banner listings, foreground preloading, encrypted outbox, per-user wallet | Up to 400 posts each in 200 chats, 400 pictures and 64 pending posts per account with [storage limits](cache.md). A fresh launch requires authentication to open the workspace. Recovered posts need review. Settings and saved downloads are ordinary files. |
| Plasma | Plasma launcher and taskbar identity, tray call and playback controls, KDE controls, automatic desktop or TV session layout, full-screen TV home, channel guide, TV settings, D-pad focus, TV keyboard, media keys, lock screen voice controls, system theme, light, dim and OLED chat palettes, OLED burn-in protection | Qt key injection covered common couch workflows. Bigscreen uses media shortcuts while locked. Physical remotes, CEC mappings, external file and wallet dialogs, web sign-in and a live Bigscreen login still need hands-on testing. |
