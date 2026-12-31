# Saved conversations and load ahead

On Plasma Desktop or Bigscreen, open **Settings → Sessions and storage**. Enable the wallet, then enable encrypted recent messages. **Load ahead** is a separate choice. Both cache settings default to off. A Qubes TemplateVM can set these preferences offline. Writing chat history requires a signed-in account and a saved wallet key in the running qube.

## Returning to a conversation

Matty requests the latest 100 posts in each opened conversation. Scrolling up loads older pages without rebuilding the formatting and media cards of unchanged posts. With encrypted history enabled, older saved pages can also appear immediately. Short snapshots from older releases stay visible during the first full refresh.

When encrypted history is off, an online session can reuse the latest 100 eligible posts and their formatted message text while a fresh page loads. Unsent drafts, deleted posts and temporary notices do not count toward the 100. Matty holds up to six conversations in RAM with limits of 4 MiB per page and 8 MiB total. The least recently used page is evicted first. Pages stay eligible throughout the connected team session, including rapid switches while refreshes are pending.

Matty discards these pages on disconnect, account or team changes, and invalidates affected conversations when it receives message or reaction changes. When Mattermost denies access, the displayed page is cleared. A refusal that is not in Mattermost's own form comes from a web server in front of it and counts as a connection problem: Matty keeps the sign-in, the messages and the outbox. It asks for the conversation again when you open it or the connection returns, and with encrypted history on also by itself. This feature adds no disk storage, background fetches or TemplateVM requests.

## What stays on disk

| Per account | Limit |
|---|---|
| Conversation snapshots | 400 recent posts each, up to 200 conversations and 96 MiB in total |
| Private pictures | 400 files and 96 MiB in total |
| Recent display names and picture versions | 2,000 people, up to 4 MiB |
| Matty Plugin board and banner directories | Up to 4 MiB each |

Matty encrypts each file with AES-GCM using the wallet-backed key. The server, user and content type are authenticated with each file. Chat snapshots and image variants also belong to a specific conversation. An unrecognized or unreadable cache entry is a cache miss. Matty does not wait for the disk when it writes these files, so a power cut can leave one incomplete. It then counts as missing too. The first open after upgrading from 0.9 refreshes the old chat format from the server.

Opening a conversation shows its saved messages while Matty checks for changes. The server supplies the update time for the next check. Edits and deletions update the saved conversation. A new message in a conversation that is not open leaves the saved ones in place, and joins them when you open it. Until it has come, the conversation stays unread. A full change page triggers a fresh read to avoid a gap. Loading older pages extends the saved window. Switching between inline and collapsed replies requires a matching snapshot. The application still needs an authenticated session to open a workspace.

If you dismiss a server's system-wide notification, Matty remembers that in `dismissed-notifications` beside its settings. The file has one line for each account, up to 256, with a hash of the account and a hash of the text. It names no server, person or words. Signing out removes the line. Matty writes the file only while it saves sessions in the wallet, and never in a TemplateVM.

The display-name index omits email addresses, roles, status messages and presence. Matty fetches current profiles again. For boards and banner listings, the plugin must grant current access and confirm the saved version before use. The plugin cache excludes banner image bytes, live activity, last seen, linked accounts and playback tickets.

## What stays in memory

Matty reserves a separate 16 MiB budget for small avatars, custom emoji, team icons and attachment previews. Full photos, GIFs and larger images share another 40 MiB. Each group holds at most 1,024 entries and evicts the least recently used first. Switching workspaces or ending a session clears these images. This works even when disk storage is off.

Matty also keeps up to 32 MiB of decoded attachment thumbnails in the current session. A background reader applies the photo's orientation and limits the longest edge to 1,080 pixels. Revisiting a thumbnail reuses those pixels immediately. If Matty evicts the pixels but still has the compressed preview, it remembers the displayed proportions and can decode the thumbnail again without moving the surrounding messages. The full-screen viewer applies the original photo's orientation separately.

The server makes no preview of an AVIF. Matty then loads the picture itself when it is no larger than 16 MiB and makes the thumbnail here.

For videos without a usable server preview, Matty requests up to 2 MiB from the beginning. An MP4 with its index at the end can use one more range of up to 512 KiB. If the server ignores ranges or Matty cannot decode a frame, playing the video can supply the missing thumbnail. The encrypted picture cache stores only the resulting WebP picture when permitted. Full video playback uses a separate temporary memory file.

## What loads ahead

Power Saver pauses speculative loading. The confined app reads the desktop power profile portal. An unconfined Fedora session can also read the system PowerProfiles service. Matty leaves power settings untouched. If neither source reports a profile, the network and foreground checks still apply.

While Matty is visible and active, it uses Qt network information to check for a reachable, unmetered connection. If the check is unavailable, preloading stays off. Matty prioritizes unread conversations and those you visited recently. It can fetch the next older page for the open chat, then warm up to 12 other conversations, one at a time, without marking them read. It can also check board and banner listings when the plugin grants access.

Each round can request up to 60 picture previews, with a 2 MiB limit per picture and 24 MiB overall. These are authenticated avatars, image or video previews, and custom emoji on the same Mattermost server. Compact mode skips avatar preloading. Opening a chat can load its full GIFs and images as usual. Public GIFs, external links, full videos and entire original attachments are excluded from speculative downloads.

Signing out or disabling storage clears the corresponding saved data. Turning off load ahead stops speculative loading and leaves existing history available. The optional pending-message queue has its own setting. This cache is disposable and can be removed by system cleanup.

## Offline outbox

Enable **Keep an encrypted outbox and send queued posts on reconnect** under **Sessions and storage** after enabling the wallet and encrypted history. Up to 64 pending posts per account are kept in the app's cache directory. Each saved post includes its text, destination, pending ID and references to files already uploaded. Matty does not copy local file paths or attachment bytes into the outbox. New file uploads, slash commands and edits need a working connection.

If you press Send while that server is disconnected, Matty submits those queued posts in order when its authenticated connection returns during the same run. An attempted send without a receipt always needs a manual retry. A restart also requires review, even if a post was still waiting for a connection. Select **Review unsent messages** on that server to jump to the earliest unresolved conversation. On TV press OK on the post to retry or discard. Check for late confirmations to avoid duplicates. Previously uploaded file references may have expired.

Disabling this option cancels automatic dispatch and removes the saved queue. Unsent items stay available in memory until you quit. Turning off history or the wallet, signing out or losing access to a conversation also clears corresponding saved entries. Removing the application cache can remove unsent messages.
