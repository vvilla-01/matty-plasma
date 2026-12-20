# Saved conversations and load ahead

On Plasma Desktop or Bigscreen, open **Settings → Sessions and storage**. Enable the wallet, then enable encrypted recent messages. **Load ahead** is a separate choice. Both cache settings default to off. A Qubes TemplateVM can set these preferences offline. Writing chat history requires a signed-in account and a saved wallet key in the running qube.

## What stays on disk

| Per account | Limit |
|---|---|
| Conversation snapshots | 400 recent posts each, up to 200 conversations and 96 MiB in total |
| Private pictures | 400 files and 96 MiB in total |
| Recent display names and picture versions | 2,000 people, up to 4 MiB |
| Matty Plugin board and banner directories | Up to 4 MiB each |

Matty encrypts each file with AES-GCM using the wallet-backed key. The server, user and content type are authenticated with each file. Chat snapshots and image variants also belong to a specific conversation. An unrecognized or unreadable cache entry is a cache miss. The first open after upgrading from 0.9 refreshes the old chat format from the server.

Opening a conversation shows its saved messages while Matty checks for changes. The server supplies the update time for the next check. Edits and deletions update the saved conversation. A full change page triggers a fresh read to avoid a gap. Loading older pages extends the saved window. Switching between inline and collapsed replies requires a matching snapshot. The application still needs an authenticated session to open a workspace.

The display-name index omits email addresses, roles, status messages and presence. Matty fetches current profiles again. For boards and banner listings, the plugin must grant current access and confirm the saved version before use. The plugin cache excludes banner image bytes, live activity, last seen, linked accounts and playback tickets.

## What loads ahead

Power Saver pauses speculative loading. The confined app reads the desktop power profile portal. An unconfined Fedora session can also read the system PowerProfiles service. Matty leaves power settings untouched. If neither source reports a profile, the network and foreground checks still apply.

While Matty is visible and active, it uses Qt network information to check for a reachable, unmetered connection. If the check is unavailable, preloading stays off. Matty prioritizes unread conversations and those you visited recently. It can fetch the next older page for the open chat, then warm up to 12 other conversations, one at a time, without marking them read. It can also check board and banner listings when the plugin grants access.

Each round can request up to 60 picture previews, with a 2 MiB limit per picture and 24 MiB overall. These are authenticated avatars, image or video previews, and custom emoji on the same Mattermost server. Compact mode skips avatar preloading. Opening a chat can load its full GIFs and images as usual. Public GIFs, external links, full videos and entire original attachments are excluded from speculative downloads.

Signing out or disabling storage clears the corresponding saved data. Turning off load ahead stops speculative loading and leaves existing history available. The optional pending-message queue has its own setting. This cache is disposable and can be removed by system cleanup.

## Offline outbox

Enable **Keep an encrypted outbox and send queued posts on reconnect** under **Sessions and storage** after enabling the wallet and encrypted history. Up to 64 pending posts per account are kept in the app's cache directory. Each saved post includes its text, destination, pending ID and references to files already uploaded. Matty does not copy local file paths or attachment bytes into the outbox. New file uploads, slash commands and edits need a working connection.

If you press Send while that server is disconnected, Matty submits those queued posts in order when its authenticated connection returns during the same run. An attempted send without a receipt always needs a manual retry. A restart also requires review, even if a post was still waiting for a connection. Select **Review unsent messages** on that server to jump to the earliest unresolved conversation. On TV press OK on the post to retry or discard. Check for late confirmations to avoid duplicates. Previously uploaded file references may have expired.

Disabling this option cancels automatic dispatch and removes the saved queue. Unsent items stay available in memory until you quit. Turning off history or the wallet, signing out or losing access to a conversation also clears corresponding saved entries. Removing the application cache can remove unsent messages.
