"""Per-session UnifiedPush subscriptions. Secrets stay in Secret Service, outside public defaults."""

import hashlib
import html
import json
import re
import secrets
import time
from urllib.parse import urlsplit

from PySide6.QtCore import Property, QCoreApplication, QObject, QTimer, Signal, Slot

from . import policy, unreads, webpush
from .config import Config, atomic, read_regular, unlink_private
from .conversations import valid_id
from .network import Transport
from .plugin import BASE
from .push_bus import SERVICE, Connector, provider
from .wallet import Wallet


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def endpoint(value):
    try:
        if (
            not isinstance(value, str)
            or not re.fullmatch(r"[!-~]{1,1000}", value)
            or any(c in value for c in "#\\")
        ):
            return False
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and url.port != 0 and url.username is None)
    except ValueError:
        return False


def packet(keys, body):
    data = json.loads(webpush.open_record(keys, body))
    if (
        not isinstance(data, dict)
        or data.get("v") != 1
        or data.get("user") != keys["uid"]
        or type(data.get("at")) is not int
        or not -300000 <= time.time() * 1000 - data["at"] <= 86400000
    ):
        raise ValueError
    kind = data.get("type")
    if kind == "message":
        if not all(valid_id(data.get(k)) for k in ("channel", "post")):
            raise ValueError
        for key in ("root", "team"):
            if data.get(key) and not valid_id(data[key]):
                raise ValueError
    elif kind == "hello":
        webpush.decode(data["nonce"], 16)
    elif kind not in ("clear", "ended", "test"):
        raise ValueError
    return data


class Push(QObject):
    changed = Signal()

    def __init__(self, cfg, client=None, inactive=False):
        super().__init__(client)
        self.cfg, self.client = cfg, client
        self.bus = None
        self._retired = False
        self.statuses = {}
        self.pending = {}
        self.requests = set()
        self.names = []
        self.started = set()
        self.idle = QTimer(self, singleShot=True, interval=5000)
        if cfg.template or inactive:
            return
        if client:
            client.accountChanged.connect(self.update)
            client.prefs.connect(self.update)
            client.credentialsCleared.connect(self.remove)
        else:
            self.idle.timeout.connect(self.exit_idle)
            self.idle.start()
        self.connect_bus()

    def exit_idle(self):
        if self.requests:
            self.idle.start()
        else:
            QCoreApplication.quit()

    def connect_bus(self):
        if self.bus is None:
            try:
                self.bus = Connector(self.handle)
            except Exception:
                return

    def retire(self):
        # Retire immediately, before the queued Qt quit. A late delivery
        # must not return an acknowledgement when its work would be lost.
        self._retired = True
        self.pending.clear()

    def close(self):
        self.retire()
        if self.bus is not None:
            self.bus.close()
            self.bus = None
        for req in tuple(self.requests):
            req.reset()
        self.requests.clear()

    def path(self, site):
        return self.cfg.path.with_name("push-" + digest(site))

    def marker(self, site):
        if site and not self.cfg.template:
            try:
                path = self.path(site)
                data = json.loads(read_regular(path, 4096, private_levels=1))
                if isinstance(data, dict) and provider(data.get("provider")):
                    return data
            except (OSError, ValueError, RecursionError):
                pass
        return {}

    def record(self, site):
        marker = self.marker(site)
        if not marker:
            raise ValueError
        vault = Wallet()
        session = vault.get(site)
        keys = vault.get(site + "#unifiedpush")
        if not (
            keys.get("uid")
            and keys["uid"] == session["uid"]
            and keys["session"] == digest(session["token"])
            and digest(keys["token"]) == marker["hash"]
            and marker["provider"] == keys["provider"]
        ):
            raise ValueError
        return keys, session["token"]

    def current(self):
        a = self.client._active if self.client else None
        return a.site if a and not a.closed and a.cached and not self.client.isDemo else ""

    def say(self, site, text):
        self.statuses[site] = text
        self.changed.emit()

    @Property(str, notify=changed)
    def status(self):
        site = self.current()
        if not site:
            return "Sign in and save the session in your wallet to use UnifiedPush."
        if site in self.statuses:
            return self.statuses[site]
        return "Choose a trusted distributor for this server. It receives encrypted messages."

    @Property(bool, notify=changed)
    def available(self):
        return bool(self.current() and self.cfg.settings["remember"] and self.cfg.settings["notifications"])

    @Property(bool, notify=changed)
    def enabled(self):
        return bool(self.marker(self.current()))

    @Property("QStringList", notify=changed)
    def choices(self):
        return [s.removeprefix("org.unifiedpush.Distributor.") for s in self.names]

    @Slot()
    def discover(self):
        self.names = []
        if self.available:
            self.connect_bus()
            try:
                self.names = self.bus.names()
            except Exception:
                pass
            if not self.names and not self.enabled:
                self.say(self.current(), "No UnifiedPush distributor is running in this desktop session.")
            elif self.names and not self.enabled:
                self.statuses.pop(self.current(), None)
        self.changed.emit()

    def update(self):
        if self._retired:
            return
        c = self.client
        if not self.cfg.settings["notifications"] or not self.cfg.settings["remember"]:
            self.pending.clear()
        if not c or self.cfg.template or c.isDemo:
            return
        for site in [s["url"] for s in self.cfg.servers]:
            if not self.marker(site):
                continue
            if not self.cfg.settings["notifications"] or not self.cfg.settings["remember"]:
                self.remove(site)
                continue
            a = c._accounts.get(site)
            if a and a.cached and a.user and a.serial not in self.started:
                self.started.add(a.serial)
                self.subscribe(a, "")
        self.changed.emit()

    @Slot(int)
    def enable(self, index):
        if self.available and 0 <= index < len(self.names) and not self.enabled:
            a = self.client._active
            self.started.add(a.serial)
            self.subscribe(a, self.names[index])

    def subscribe(self, account, name):
        if self._retired:
            return
        site = account.site
        ticket = (account, account.api.epoch)
        if self.pending.get(site) == ticket:
            return
        if not site.startswith("https://") or not self.bus:
            self.say(site, "UnifiedPush needs an HTTPS server and a desktop distributor.")
            return
        # A late reply must never consume the next account's registration.
        self.pending[site] = ticket
        self.say(site, "Checking this server…")

        def access(data, error, *_):
            if self.pending.get(site) is not ticket:
                return
            self.pending.pop(site)
            if (
                account.closed
                or not account.cached
                or account.api.epoch != ticket[1]
                or self.bus is None
                or self.cfg.warning
                or not self.cfg.settings["remember"]
                or not self.cfg.settings["notifications"]
                or (self.client and self.client._accounts.get(site) is not account)
            ):
                return
            if not error and isinstance(data, dict):
                denial = policy.denial(data.get("app"))
                if denial:
                    self.say(site, policy.message(denial))
                    return
            word = data.get("push") if isinstance(data, dict) else None
            if error or not isinstance(word, dict) or word.get("state") != "on":
                self.say(
                    site, "Push is unavailable. Check Matty Plugin and Mattermost notification settings."
                )
                return
            try:
                vapid = word["key"]
                webpush.public_key(webpush.decode(vapid, 65))
                if not name:
                    keys, token = self.record(site)
                    if token != account.api.token or keys["vapid"] != vapid:
                        self.say(site, "Server key or session changed. Turn push off and register again.")
                        return
                else:
                    vault = Wallet()
                    session = vault.get(site)
                    if session.get("token") != account.api.token or session.get("uid") != account.api.my_id:
                        raise ValueError
                    keys = dict(
                        webpush.new_keys(),
                        uid=account.api.my_id,
                        session=digest(account.api.token),
                        token=secrets.token_urlsafe(32),
                        vapid=vapid,
                        provider=name,
                    )
                    vault.save(site + "#unifiedpush", keys)
                    atomic(
                        self.path(site),
                        json.dumps(dict(provider=name, hash=digest(keys["token"]))).encode(),
                    )
                self.register(site, keys)
            except Exception:
                self.say(site, "Could not open this push registration. Check the wallet and server key.")

        account.api.request("GET", BASE + "/access", access)

    def register(self, site, keys):
        self.say(site, "Waiting for " + keys["provider"].split(".")[-1] + "…")

        def done(reply):
            if (
                self.marker(site).get("hash") == digest(keys["token"])
                and reply.get("success") != "REGISTRATION_SUCCEEDED"
            ):
                self.say(site, "Distributor could not register. Start it, then retry.")

        self.bus.request(
            keys["provider"],
            "Register",
            dict(
                service=SERVICE,
                token=keys["token"],
                description="Matty · Mattermost notifications",
                vapid=keys["vapid"],
            ),
            done,
        )

    @Slot()
    def retry(self):
        if self.available and self.enabled:
            self.subscribe(self.client._active, "")

    @Slot()
    def test(self):
        site = self.current()
        if self.available and self.enabled:
            try:
                keys, token = self.record(site)
                self.send(site, token, "POST", "/test", {}, keys)
                self.say(site, "Asked this server for a test notification.")
            except Exception:
                self.say(site, "Check your desktop wallet and sign-in.")

    @Slot()
    def disable(self):
        self.remove(self.current())

    def remove(self, site):
        self.pending.pop(site, None)
        if not self.marker(site):
            return
        self.cancel_requests(site)
        try:
            keys, token = self.record(site)
            self.send(site, token, "DELETE", "", None, keys)
            if self.bus:
                self.bus.request(keys["provider"], "Unregister", {"token": keys["token"]}, lambda _: None)
        except Exception:
            # Always try local removal even if the server or distributor is unavailable.
            self.say(site, "Could not contact the distributor. Removing the local registration.")
        try:
            unlink_private(self.path(site))
            Wallet().forget(site + "#unifiedpush")
            self.say(site, "Push is off on this device.")
        except Exception:
            self.say(site, "Could not confirm removal. Check the wallet and distributor.")

    def cancel_requests(self, site):
        for req in tuple(self.requests):
            if req.base == site:
                self.requests.discard(req)
                req.reset()
                req.deleteLater()

    def send(self, site, token, method, suffix, body, keys):
        if self._retired or not site.startswith("https://") or self.cfg.template:
            return
        api = Transport()
        api.base, api.token = site, token
        self.requests.add(api)
        # Background delivery owns a short-lived transport. Relay a refusal only
        # to the matching live session, never to a replacement login.
        account = self.client._accounts.get(site) if self.client else None
        if account and not account.closed and account.api.token == token:
            epoch = account.api.epoch

            def refused(code):
                if (
                    not self._retired
                    and not account.closed
                    and self.client._accounts.get(site) is account
                    and account.api.epoch == epoch
                    and account.api.token == token
                ):
                    account.api.appRefused.emit(code)

            api.appRefused.connect(refused)

        def done(data, error, *_):
            self.requests.discard(api)
            api.deleteLater()
            if method == "DELETE" or self.marker(site).get("hash") != digest(keys["token"]):
                return
            if error:
                refusal = policy.message(data.get("code")) if isinstance(data, dict) else ""
                self.say(
                    site,
                    refusal
                    or "The server could not complete push setup. Check its push settings and retry.",
                )
            elif suffix == "/confirm" or (isinstance(data, dict) and data.get("state") == "confirmed"):
                self.say(
                    site,
                    "Confirmed with "
                    + keys["provider"].split(".")[-1]
                    + ". Notifications can arrive with Matty closed.",
                )
            elif method == "PUT":
                self.say(site, "Waiting for an encrypted confirmation from the server…")

        api.request(method, BASE + "/me/push" + suffix, done, body)

    def handle(self, token, matches, method, fields):
        if (
            self._retired
            or self.cfg.warning
            or self.cfg.template
            or not self.cfg.settings["remember"]
            or not self.cfg.settings["notifications"]
        ):
            return False
        for row in self.cfg.servers:
            site = row["url"]
            marker = self.marker(site)
            if marker.get("hash") != digest(token) or not matches(marker["provider"]):
                continue
            keys, bearer = self.record(site)
            if self._retired or not secrets.compare_digest(token, keys["token"]):
                return False
            if not self.client:
                self.idle.start()
            if method == "Unregistered":
                self.pending.pop(site, None)
                self.cancel_requests(site)
                unlink_private(self.path(site))
                Wallet().forget(site + "#unifiedpush")
                self.send(site, bearer, "DELETE", "", None, keys)
                self.say(site, "The distributor stopped delivery.")
            elif method == "NewEndpoint":
                url = fields.get("endpoint")
                if not endpoint(url):
                    return False
                self.send(
                    site,
                    bearer,
                    "PUT",
                    "",
                    dict(endpoint=url, key=keys["vapid"], p256dh=keys["p256dh"], auth=keys["auth"]),
                    keys,
                )
            elif method == "Message":
                body = bytes(fields["message"])
                data = packet(keys, body)
                kind = data["type"]
                if kind == "hello":
                    self.send(site, bearer, "POST", "/confirm", dict(nonce=data["nonce"]), keys)
                elif kind == "ended":
                    self.remove(site)
                elif kind == "test":
                    self.bus.notify("Matty", "Encrypted push notifications are working.")
                elif kind == "message":
                    self.message(row, data, marker)
                elif kind == "clear" and self.client:
                    a = self.client._accounts.get(site)
                    if a:
                        a.seen(data.get("channel"), data.get("root") or "", data["at"])
            return True
        return False

    def message(self, row, data, marker):
        site = row["url"]
        pid = data["post"]
        seen = marker.get("seen", [])
        hashed = digest(pid)
        if hashed in seen:
            return
        marker["seen"] = (seen + [hashed])[-48:]
        atomic(self.path(site), json.dumps(marker).encode())
        a = self.client._accounts.get(site) if self.client else None
        if a and (a.api.my_id != data["user"] or a.online or pid in a.recent or pid in a.alerts):
            return
        title, text = "Matty", "New message"
        if self.cfg.settings["previews"]:
            title = row["name"]
            text = (
                html.escape(
                    " · ".join(
                        str(data.get(k) or "")[:160]
                        for k in ("sender_name", "channel_name", "text")
                        if data.get(k)
                    )
                )
                or text
            )
        if a and a.user and a.api.my_id == data["user"]:
            thread = data.get("root") or ""
            kind = data.get("channel_type")
            direct = kind in ("D", "G")
            # Push does not carry an explicit mention bit. Classify DMs
            # separately and leave ambiguous packets as ordinary unread.
            a.note_unread(
                pid,
                unreads.Event(
                    data["channel"],
                    thread,
                    data["at"],
                    data.get("team") or "",
                    kind in ("O", "P"),
                    direct,
                    str(data.get("channel_name") or "")[:160],
                ),
            )
            a.record(data["channel"], thread, pid, data["at"])
            self.client.serverNotification.emit(
                a.serial, title, text, data["channel"], thread, pid, data.get("team") or "", data["at"]
            )
        else:
            self.bus.notify(title, text)


def receive():
    app = QCoreApplication(["MattyPush"])
    push = Push(Config())
    if not push.bus:
        return 1
    try:
        return app.exec()
    finally:
        push.close()
