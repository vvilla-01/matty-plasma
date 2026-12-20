# Notifications with the window closed

Ordinary Matty alerts come over each account's WebSocket while the app runs. **Keep running in the system tray when closed** is useful on desktops with a tray. **UnifiedPush** also works when Matty has quit. It is an optional, separate registration for each saved session. No distributor is installed or chosen automatically.

## Set up one account

1. Install the matching Fedora app and SELinux RPMs. Start a trusted Linux distributor that implements the [UnifiedPush D-Bus specification](https://unifiedpush.org/developers/spec/dbus/), including Distributor2, in the same login session. In Qubes it must run inside the application qube.
2. Select your Mattermost server in Matty. It needs HTTPS, Matty Plugin 4.1.0 or later, working Mattermost push notifications and permission for your distributor's push endpoint. The administrator must enable push in the plugin.
3. Enable **Save sessions in the desktop wallet** and **Notify about mentions**. Open **Settings → Notifications → Find desktop distributors**. If several are running, **Change distributor** cycles through them. Check the name on the Enable button before pressing OK.
4. Wait for confirmation, then choose **Send a test notification**. If delivery fails, check the plugin, distributor, desktop wallet and push host rules, then choose **Retry registration**. If you change distributors or the VAPID key rotates, switch push off and register afresh.

When a live connection is available, the usual in-app notification rules and actions apply. With Matty closed the distribution package provides a D-Bus activated receiver. It can show an alert without opening a chat or keeping a WebSocket active. These alerts are informational. Open Matty to reply or mark them read. The receiver exits after a short idle period. Delivery needs an active desktop login, a running distributor, access to the saved session and an available notification service. Suspended or stopped qubes cannot receive events.

## Privacy and removal

The distributor sees the registration, push traffic and timing. It receives a random identifier per login. The plugin receives the distributor endpoint, subscription public key, authentication secret and the server's public key. Matty uses the platform cryptography library for [RFC 8291 Web Push](https://www.rfc-editor.org/rfc/rfc8291.html). The private key and authentication secret stay in Secret Service. The registration marker in the personal settings directory contains the distributor name and digests for matching and duplicate detection. Template exports exclude all registration state.

The app checks the sending service, registration, session, recipient and message time. A test and registration confirmation contact the configured server. Receiving an ordinary encrypted message does not require fetching a chat. **Include server, sender and message preview** controls whether message content is shown on screen. Qubes defaults hide it.

Choose **Turn off push for this server** before switching distributor. Turning notifications or wallet storage off, forgetting credentials or signing out also clears local registration. Matty attempts to remove the server and distributor registrations. If either is offline, stale encrypted deliveries can continue until the remote registration expires or is removed. Local removal prevents Matty from opening them.
