"""Contract 4 integration for the optional Matty server plugin."""

import base64
import collections
import json
import re
import secrets
import time
import weakref
from pathlib import Path
from urllib.parse import urlencode

from PySide6.QtCore import Property, QBuffer, QIODevice, QObject, QSaveFile, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImageReader

from .banner import BannerEditor, GifPreview, crop_rect
from .clip_cards import SHARE_ID, ClipCards
from .config import check_export
from .release import verify_release
from .whep import Player

BASE = "/plugins/ceo.villa.matty/api/v1"
PREFIX = "custom_ceo.villa.matty_"
LIVE, CLIPS, PLANS, VOICE, BOARDS, ACCOUNT = range(6)
REFRESH = {"streams", "accounts", "boards", "banners"}


def clean_token(value):
    return re.sub(r"^Bearer\s+", "", value.strip(), count=1, flags=re.I).strip()


def looks_like_token(text):
    return bool(re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", clean_token(text), re.I))


def _map(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _query(endpoint, **params):
    return endpoint + "?" + urlencode(params)


def _image(raw):
    """Accept only bounded, recognizable picture formats. Never hand a server URL to QML."""
    if not isinstance(raw, bytes) or len(raw) > 8 * 1024**2:
        return ""
    buf = QBuffer()
    buf.setData(raw)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    size = reader.size()
    fmt = bytes(reader.format())
    if (
        fmt not in (b"png", b"gif", b"jpeg", b"webp")
        or size.isEmpty()
        or size.width() * size.height() > 16777216
    ):
        return ""
    return f"data:image/{fmt.decode()};base64," + base64.b64encode(raw).decode()


class Plugin(QObject):
    changed = Signal()
    imagesChanged = Signal()
    cardsChanged = Signal()
    shareChanged = Signal()
    sectionChanged = Signal()
    notice = Signal(str)
    releaseResult = Signal(int, str)

    def __init__(self, api, *, account=None):
        super().__init__()
        self.api = api
        self._account = weakref.ref(account) if account is not None else None
        self._voice = None
        self._player = Player(self)
        self._share_owner = secrets.token_hex(16)
        self._shared = ClipCards(self)
        self._banner_editor = BannerEditor(self)
        self._profile_movie = GifPreview()
        self._revision = self._epoch = self._generation = 0
        self._timer = QTimer(self, interval=50000)
        self._timer.timeout.connect(self._periodic)
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self.refreshAccess)
        self.releaseResult.connect(self._verified)
        self.reset()

    def _notify(self):
        self._revision += 1
        self.changed.emit()

    @property
    def voice(self):
        return self._voice

    @voice.setter
    def voice(self, val):
        self._voice = val
        val.refreshRequested.connect(self.refreshAccess)
        self._roster()

    def _roster(self):
        # A person may have multiple voice sessions. Only show deafened if
        # none of their visible connections can hear.
        self._deafened = {}
        for person in _rows(_map(self._snapshot.get("voice")).get("people")):
            uid = person.get("userId")
            if isinstance(uid, str) and uid:
                self._deafened[uid] = self._deafened.get(uid, True) and person.get("deaf") is True
        if self.voice is not None:
            self.voice.roster(self._access, self._snapshot)

    def reset(self):
        self._epoch += 1
        self._timer.stop()
        self._retry.stop()
        self.in_call = False
        self._preview = self._visible = self._busy = False
        self._access = {}
        self._section = LIVE
        self._last_check = 0
        self._problem = self._target = self._verified_text = ""
        self._pending = set()
        self._tags = {}
        self._cache = collections.OrderedDict()
        self._drop()
        self._notify()
        self.sectionChanged.emit()

    def _drop(self):
        self._generation += 1
        self._player.stop()
        self._banner_editor.cancel()
        self._profile_movie.clear()
        self._banners_dirty = False
        self._pending.clear()
        self._tags.clear()
        self._cache.clear()
        self._shared.clear()
        self._snapshot = self._accounts = self._boards = self._banners = {}
        self._clips = []
        self._clips_version = None
        self._profile = ""
        self._seen = {}
        self._roster()
        self.shareChanged.emit()
        self.cardsChanged.emit()
        self.imagesChanged.emit()

    def park(self):
        # Keep access and roster updates on the original authenticated socket.
        # Forms, profile media and editor state belong to the visible panel.
        self.panelVisible(False)
        self._banner_editor.cancel()
        self.closeProfile()
        self._target = ""

    def start(self):
        self.reset()
        self.refresh()

    def demo(self):
        self.reset()
        self._preview = True
        self._access = dict(
            name="Matty",
            contract=4,
            access="linked",
            version="4.7.0",
            configured=True,
            voice={"talk": "off", "reason": "Sign in to join a voice channel."},
        )
        self._verified_text = "Offline preview"
        self._snapshot = {
            "configured": True,
            "people": {
                "mara": {"live": "a", "voice": "open", "awards": [{"label": "Top Snooper"}]},
                "finn": {"voice": "muted"},
                "sofia": {"live": "b"},
            },
            "streams": [
                dict(
                    title="Mara Chen",
                    handle="a",
                    userId="mara",
                    viewers=7,
                    nowPlaying={"title": "Hades II"},
                    motd="A first trip to the surface",
                ),
                dict(
                    title="Sofia Vale",
                    handle="b",
                    userId="sofia",
                    viewers=3,
                    nowPlaying={"title": "Stardew Valley"},
                    motd="Spring on the farm",
                ),
            ],
            "schedule": [
                dict(
                    title="Friday co-op",
                    id="plan1",
                    startsAt=int(time.time() * 1000) + 3600000,
                    who="Finn Ross",
                    userId="finn",
                    joined=[{"who": "Mara Chen", "userId": "mara"}],
                ),
                dict(
                    title="Puzzle night",
                    id="plan2",
                    startsAt=int(time.time() * 1000) + 90000000,
                    who="Zara Khan",
                    userId="zara",
                    joined=[],
                ),
            ],
            "voice": {
                "connected": True,
                "channels": [{"id": 0, "name": "Lounge"}, {"id": 2, "name": "Game night"}],
                "people": [
                    {"name": "Mara Chen", "session": 1, "channel": 2, "userId": "mara"},
                    {"name": "Finn Ross", "session": 2, "channel": 2, "userId": "finn", "muted": True},
                ],
            },
            "clips": {"enabled": True, "keepTop": True},
        }
        self._clips = [
            dict(
                id="clip1",
                title="A close finish",
                streamer={"name": "Mara Chen"},
                durationMs=24000,
                upvotes=14,
                top=1,
                canVote=True,
            ),
            dict(
                id="clip2",
                title="Two in a row",
                streamer={"name": "Sofia Vale"},
                durationMs=54000,
                upvotes=7,
                top=2,
                canVote=True,
            ),
        ]
        self._accounts = {
            "people": {
                "mara": {"activity": {"title": "Hades II", "kind": "streaming"}},
                "finn": {"activity": {"title": "Balatro", "kind": "playing"}},
                "sofia": {"activity": {"title": "Stardew Valley", "kind": "streaming"}},
            }
        }
        self._boards = {
            "month": [
                dict(rank=i + 1, title=n, seconds=s)
                for i, (n, s) in enumerate(
                    [("Sofia Vale", 42650), ("Mara Chen", 35670), ("Noah Reed", 20410)]
                )
            ]
        }
        self._boards["allTime"] = [
            dict(rank=i + 1, title=n, seconds=s)
            for i, (n, s) in enumerate(
                [("Mara Chen", 528650), ("Sofia Vale", 250212), ("Finn Ross", 106540)]
            )
        ]
        self._roster()
        self.cardsChanged.emit()
        self._notify()

    revision = Property(int, lambda self: self._revision, notify=changed)
    shareOwner = Property(str, lambda self: self._share_owner, constant=True)
    scheduleLoaded = Property(bool, lambda self: bool(self._snapshot), notify=cardsChanged)
    available = Property(bool, lambda self: bool(self._access), notify=changed)
    name = Property(str, lambda self: str(self._access.get("name") or "Matty"), notify=changed)
    version = Property(str, lambda self: str(self._access.get("version") or ""), notify=changed)
    access = Property(str, lambda self: str(self._access.get("access") or "unknown"), notify=changed)
    error = Property(str, lambda self: self._problem, notify=changed)
    demoMode = Property(bool, lambda self: self._preview, notify=changed)
    busy = Property(bool, lambda self: self._busy, notify=changed)
    verification = Property(str, lambda self: self._verified_text, notify=changed)
    contract = Property(int, lambda self: self._access.get("contract", 0), notify=changed)
    liveCount = Property(
        int,
        lambda self: sum(not x.get("paused") and not x.get("alwaysOn") for x in self.streams),
        notify=changed,
    )
    twitchEmbed = Property(bool, lambda s: s._snapshot.get("twitchEmbed") is True, notify=cardsChanged)
    streams = Property(
        "QVariantList", lambda self: _rows(self._snapshot.get("streams")), notify=cardsChanged
    )
    boards = Property("QVariantMap", lambda self: self._boards, notify=cardsChanged)
    keepTop = Property(
        bool, lambda self: bool(_map(self._snapshot.get("clips")).get("keepTop")), notify=cardsChanged
    )
    section = Property(int, lambda self: self._section, notify=sectionChanged)
    selectedId = Property(str, lambda self: self._target, notify=cardsChanged)
    player = Property(QObject, lambda self: self._player, constant=True)
    bannerEditor = Property(QObject, lambda self: self._banner_editor, constant=True)
    # Profile banners are available independently of streaming setup and link status.
    bannersAvailable = Property(
        bool,
        lambda self: (
            self.contract >= 4 and not self._preview and not self._blocked() and bool(self.api.my_id)
        ),
        notify=changed,
    )
    enabled = Property(
        bool,
        lambda self: (
            self.contract >= 4
            and self._access.get("configured") is True
            and self.access in ("letIn", "linked")
            and not self._blocked()
        ),
        notify=changed,
    )

    @Property("QVariantList", notify=cardsChanged)
    def plans(self):
        plans = _rows(self._snapshot.get("schedule"))
        return sorted(
            [
                dict(
                    p,
                    attendees=", ".join(str(a.get("who", "")) for a in _rows(p.get("joined"))),
                    attending=any(a.get("userId") == self.api.my_id for a in _rows(p.get("joined"))),
                )
                for p in plans
            ],
            key=lambda p: p.get("id") != self._target,
        )

    @Property("QVariantList", notify=cardsChanged)
    def clips(self):
        return sorted(self._clips, key=lambda p: p.get("id") != self._target)

    def _blocked(self):
        app = _map(self._access.get("app"))
        return app.get("check") == "require" and app.get("state") != "verified"

    @Slot(bool)
    def panelVisible(self, visible):
        self._visible = visible
        if visible and not self._preview:
            self.refresh()

    def _periodic(self):
        # A direct Mumble call also depends on the panel's room permissions.
        watching = self._player.active or self.in_call
        if watching:
            self.refreshAccess()
        if self.enabled and (self._visible or watching):
            self._read("streams")
            if self._visible and self._section == BOARDS:
                self._read("boards")

    def _request(self, method, path, callback, body=None, **options):
        if self._preview:
            return
        epoch, generation = self._epoch, self._generation

        def done(data, error, status, headers):
            if epoch != self._epoch or (path != "/access" and generation != self._generation):
                return
            code = _map(data).get("code")
            if error and code in ("locked", "watch_only", "app_outdated", "app_unverified"):
                if path != "/access":
                    self.refreshAccess()
                if code in ("locked", "app_outdated", "app_unverified"):
                    self._access["access"] = "locked"
                    self._problem = error
                    self._drop()
                    self._notify()
            callback(data, error, status, headers)

        return self.api.request(method, BASE + path, done, body, **options)

    @Slot()
    def refreshAccess(self):
        elapsed = time.monotonic() - self._last_check
        if elapsed < 2:
            self._retry.start(max(1, int(2001 - 1000 * elapsed)))
        else:
            self._check(False)

    @Slot()
    def refresh(self):
        self._check(True)

    def _check(self, force):
        if self._preview or self._busy:
            return
        self._last_check = time.monotonic()
        self._busy = True
        self._notify()

        def checked(data, error, status, headers):
            self._busy = False
            if status == 404:
                self._access = {}
                self._drop()
                self._timer.stop()
                self._problem = "Matty Plugin is not installed on this server."
            elif error or not isinstance(data, dict):
                self._problem = error or "Could not read the plugin's access settings."
            elif data.get("access") == "unknown":
                self._problem = "The server could not check access. Try again shortly."
            else:
                changed = self.access != data.get("access") or self.version != data.get("version")
                previous = self.enabled
                self._access = data
                if type(data.get("contract")) is not int:
                    data["contract"] = 0
                self._problem = ""
                if self.contract < 4:
                    self._problem = "Matty Plugin 4.0.0 or newer is required."
                elif self._blocked():
                    self._problem = "This server requires hardware attestation from Matty for Android."
                elif not data.get("configured"):
                    self._problem = "The server administrator needs to configure Broadcast Box."
                if not self.enabled or (changed and previous):
                    self._drop()
                if self.enabled:
                    self._timer.start()
                    if changed or force or not previous:
                        self._read("streams")
                        self._read("accounts")
                        self._read_section()
                        if changed and self._plugin_history() and self._account().client._ahead.allowed():
                            self._read("boards")
                            self._read("banners")
                else:
                    self._timer.stop()
                if self.contract >= 4 and (changed or not self._verified_text):
                    self._release()
                self._roster()
            self._notify()

        self._request("GET", "/access", checked)

    def _release(self):
        epoch, version = self._epoch, self.version
        self._verified_text = "Checking release signatures…"

        def loaded(data, error, *_):
            if version != self.version:
                return
            if error:
                self._verified(epoch, "Could not read the release manifest")
            else:
                from PySide6.QtCore import QThreadPool

                QThreadPool.globalInstance().start(
                    lambda: self.releaseResult.emit(epoch, verify_release(_map(data), version))
                )

        self._request("GET", "/release", loaded)

    @Slot(int, str)
    def _verified(self, epoch, result):
        if epoch == self._epoch:
            self._verified_text = result
            self._notify()

    def _read_section(self):
        if self._section == CLIPS:
            self._read("clips")
        elif self._section == BOARDS:
            self._read("boards")

    def _plugin_history(self):
        """Only a currently authorized reader in the active, cached account."""
        owner = self._account() if self._account else None
        if not (owner and not owner.closed and owner.active and self.enabled and not self._preview):
            return None
        history = owner.history
        if (
            history
            and owner.client.history is history
            and owner.api is self.api
            and self.api.token
            and (self.api.base, self.api.my_id) == (history.base, history.user)
            and owner.client.settings["remember"]
            and owner.client.settings["cache"]
        ):
            return history

    def _read(self, key):
        allowed = self.bannersAvailable if key == "banners" else self.enabled
        if not allowed or self._preview or key in self._pending:
            return
        self._pending.add(key)
        tag = self._tags.get(key)
        history = self._plugin_history() if key in ("boards", "banners") else None
        held = None
        if history and not tag:
            kept = history.read_kept(key)
            if (
                kept.get("access") == self.access
                and kept.get("version") == self.version
                and re.fullmatch(r'(?:W/)?"[A-Za-z0-9._:-]{1,128}"', str(kept.get("tag", "")))
                and isinstance(kept.get("data"), dict)
            ):
                tag, held = kept["tag"], kept["data"]
        headers = {"If-None-Match": tag} if tag else {}

        def receive(data, error, status, meta):
            self._pending.discard(key)
            if key == "banners" and self._banners_dirty:
                self._banners_dirty = False
                return self._read("banners")  # A save completed during this read.
            if history:
                # Private, no-cache permits storage but requires revalidation.
                # Never expose a disk copy until the current server confirms it.
                same = self._plugin_history() is history
                if same and (
                    "no-store" in meta.get("cache-control", "").lower() or status in (403, 404, 410)
                ):
                    history.keep(key, None)
                elif same and status == 200 and not error and isinstance(data, dict):
                    etag = meta.get("etag", "")
                    history.keep(
                        key,
                        dict(tag=etag, data=data, access=self.access, version=self.version)
                        if etag
                        else None,
                    )
                if status == 304 and held is not None and not error:
                    if not same:
                        return
                    data, status = held, 200
                    meta = dict(meta, etag=tag)
            if error or not isinstance(data, dict) or status == 304:
                if error and self._visible and key in ("streams", "clips", "boards"):
                    self.notice.emit(error)
                return
            if key == "streams" and tag != self._tags.get(key):
                return  # A newer snapshot arrived by WebSocket.
            if key in REFRESH:
                self._tags[key] = meta.get("etag", "")
            if key == "streams":
                self._update(data)
            elif key == "accounts":
                self._accounts = data
            elif key == "boards":
                self._boards = data
                self.cardsChanged.emit()
            elif key == "banners":
                self._banners = data
                self._banner()
            elif key == "clips":
                self._clips = _rows(data.get("clips"))
                self._clips_version = _map(self._snapshot.get("clips")).get("version")
                self.cardsChanged.emit()
            self._notify()

        self._request("GET", "/" + key, receive, headers=headers)

    def _update(self, snapshot):
        if snapshot.get("configured") is False:
            self._access["configured"] = False
            self._drop()
            self.refreshAccess()
            return
        if _map(self._snapshot.get("clips")) != _map(snapshot.get("clips")):
            self._shared.changed()
        self._snapshot = snapshot
        if self._player.handle and not any(s.get("handle") == self._player.handle for s in self.streams):
            self._player.stop()
        if self._visible and self._section == CLIPS:
            if self._clips_version != _map(snapshot.get("clips")).get("version"):
                self._read("clips")
        if self._boards and self._boards.get("version") != _map(snapshot.get("boards")).get("version"):
            self._read("boards")
        self._roster()
        self.cardsChanged.emit()

    def event(self, name, data=None):
        if data is None:
            return super().event(name)
        if self._preview or not isinstance(name, str) or not name.startswith(PREFIX):
            return
        kind = name[len(PREFIX) :]
        if kind == "me":
            self.refreshAccess()
        elif kind == "accounts":
            self._read("accounts")
        elif kind == "streams" and self.enabled:
            try:
                payload = json.loads(data.get("payload", ""))
            except (TypeError, ValueError, RecursionError):
                return
            tag = data.get("tag", "")
            if not isinstance(payload, dict) or not isinstance(tag, str):
                return
            self._tags["streams"] = f'"{tag}"' if re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", tag) else ""
            self._update(payload)
            self._notify()

    @Slot(int)
    def selectSection(self, index):
        if LIVE <= index <= ACCOUNT:
            self._section = index
            self._target = ""
            self.sectionChanged.emit()
            self.cardsChanged.emit()
            self._read_section()

    @Slot(str, str)
    def showPost(self, kind, ident):
        self.selectSection(CLIPS if "clip" in kind else PLANS)
        self._target = ident
        self.cardsChanged.emit()
        if self._section == PLANS:
            self._read("streams")

    def _action(self, path, body=None, *, method="POST", done=None, headers=None):
        def posted(data, error, status, meta):
            if error:
                self.notice.emit(error)
            elif done:
                done(_map(data))

        self._request(method, path, posted, body, headers=headers)

    @Slot(str)
    def link(self, value):
        token = clean_token(value)
        if not token:
            self.notice.emit("Paste your stream token first.")
        elif self.contract >= 4 and not self._blocked():
            self._action("/me/link", {"token": token}, done=lambda _: self.refresh())

    @Slot()
    def unlink(self):
        if self.access == "linked":
            self._action("/me/link", method="DELETE", done=lambda _: self.refresh())

    @Slot(str, bool)
    def trackClip(self, ident, shown):
        if not shown or (self.enabled and not self._preview):
            self._shared.track(ident, shown)

    @Slot(str, result="QVariantMap")
    def sharedClip(self, ident):
        if not SHARE_ID.fullmatch(ident):
            return {"state": "invalid"}
        if not self.enabled:
            return {"state": "locked"}
        return self._shared.get(ident)

    @Slot(str, result=str)
    def sharedPoster(self, ident):
        if ident not in self._shared.visible:
            return ""
        thumb = self.sharedClip(ident).get("thumb")
        return self._picture(_query("/clips/thumb", id=ident, v=thumb)) if thumb else ""

    @Slot(str)
    def retryClip(self, ident):
        if self.enabled and not self._preview:
            self._shared.retry(ident)

    @Slot(str)
    def playSharedClip(self, ident):
        card = self.sharedClip(ident)
        if card["state"] == "ready" and ident in self._shared.visible and not self._preview:
            self._player.clip(card["title"] or "Clip", _query("/clips/video", id=ident))

    @Slot(str, bool)
    def vote(self, ident, up):
        clip = self.sharedClip(ident)
        if clip["state"] in ("loading", "invalid", "retry"):
            clip = next((c for c in self._clips if c.get("id") == ident), {})
        key = "vote:" + ident
        if not clip.get("canVote") or self.access != "linked" or key in self._pending:
            return

        def voted(data):
            self._shared.voted(ident, data)
            for row in self._clips:
                if row.get("id") == ident:
                    row.update({k: data[k] for k in ("voted", "upvotes") if k in data})
            self.cardsChanged.emit()

        if self._preview:
            voted({"voted": up, "upvotes": clip["upvotes"] + int(up) - int(clip.get("voted", False))})
        else:
            self._pending.add(key)

            def result(data, error, status, _):
                self._pending.discard(key)
                if status == 410 and self.enabled:
                    self._shared.gone(ident)
                if error:
                    self.notice.emit(error)
                elif isinstance(data, dict):
                    voted(data)

            self._request("POST", _query("/clips/vote", id=ident), result, {"up": up})

    @Slot(str, bool)
    def join(self, ident, joining):
        if joining and self.access != "linked":
            return
        if self._preview:
            for plan in self.plans:
                if plan.get("id") == ident:
                    plan["joined"][:] = [p for p in plan["joined"] if p["userId"] != self.api.my_id]
                    if joining:
                        plan["joined"].append({"userId": self.api.my_id, "who": "You"})
            self.cardsChanged.emit()
        else:
            self._action(
                "/schedule/join", {"id": ident, "join": joining}, done=lambda _: self._read("streams")
            )

    @Slot(str, str, str)
    def share(self, kind, ident, channel):
        if not self.enabled or self.access != "linked" or not channel or channel != self.api.channel_id:
            self.notice.emit("Choose a conversation and try again.")
            return
        path, data = "/schedule/share", {"id": ident, "channelId": channel}
        if kind == "clip":
            path, data = _query("/clips/share", id=ident), {"channelId": channel}
        self._action(path, data, done=lambda _: self.notice.emit("Shared to this conversation."))

    def load_media(self, path, callback):
        if not self.enabled:
            return

        def loaded(data, error, status, headers):
            if status == 410 and self.enabled and path.startswith("/clips/video?id="):
                self._shared.gone(path.split("=", 1)[1])
            callback(data, error, status, headers)

        return self._request("GET", path, loaded, raw=True, media=True)

    def offer(self, body, handle, callback):
        if self.enabled and self.api.allow_webrtc:
            self._request(
                "POST",
                "/whep",
                callback,
                body,
                raw=True,
                headers={"Content-Type": "application/sdp", "X-Stream-Handle": handle},
            )

    @Slot(str)
    def watch(self, handle):
        row = next((s for s in self.streams if s.get("handle") == handle), None)
        if self._preview:
            self.notice.emit("Sign in to watch live streams.")
        elif row and self.enabled and row.get("source") != "twitch":
            self._player.watch(str(row.get("title", "")), handle)

    @Slot(str)
    def playClip(self, ident):
        row = next((c for c in self._clips if c.get("id") == ident), None)
        if self._preview:
            self.notice.emit("Sign in to play clips.")
        elif row and self.enabled:
            self._player.clip(str(row.get("title", "")), _query("/clips/video", id=ident))

    @Slot(str, str)
    def download(self, ident, destination):
        file = QUrl(destination)
        if self._preview or not file.isLocalFile() or file.host() or self.access != "linked":
            return
        row = next((c for c in self._clips if c.get("id") == ident), None)
        if not row or not row.get("canDownload"):
            return

        def write(data, error, status, headers):
            if error or not isinstance(data, bytes) or data[4:8] != b"ftyp":
                self.notice.emit(error or "Invalid MP4 video.")
                return
            try:
                check_export(Path(file.toLocalFile()))
            except OSError as exc:
                self.notice.emit(str(exc))
                return
            output = QSaveFile(file.toLocalFile())
            if output.open(QIODevice.WriteOnly) and output.write(data) == len(data) and output.commit():
                self.notice.emit("Clip saved.")
            else:
                self.notice.emit("Could not save this clip.")

        def redirect(data, error, status, meta):
            location = meta.get("location", "")
            if status == 303 and re.fullmatch(r"download\?d=[A-Za-z0-9._-]{1,256}", location):
                self.load_media("/clips/" + location, write)
            else:
                self.notice.emit(error or "The server sent an unexpected clip address.")

        def ticket(data):
            url = data.get("url")
            if isinstance(url, str) and re.fullmatch(
                re.escape(BASE) + r"/clips/download\?t=[0-9a-f]{64}", url
            ):
                self.load_media(url[len(BASE) :], redirect)
            else:
                self.notice.emit("The server sent an invalid download ticket.")

        self._action("/clips/download-ticket", {"id": ident}, done=ticket)

    def _picture(self, path, profile=False):
        allowed = self.bannersAvailable if profile else self.enabled
        if not path or not allowed or self._preview:
            return ""
        key = path
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if key not in self._pending:
            self._pending.add(key)

            def loaded(data, error, *_):
                self._pending.discard(key)
                self._cache[key] = "" if error else _image(data)
                while len(self._cache) > 60 or sum(len(s) for s in self._cache.values()) > 32 * 1024**2:
                    self._cache.popitem(last=False)
                if profile:
                    self._notify()
                else:
                    self.imagesChanged.emit()

            self._request("GET", path, loaded, raw=True, media=True)
        return ""

    @Slot(str, str, result=str)
    def preview(self, kind, key):
        if kind == "clip":
            row = next((c for c in self._clips if c.get("id") == key), {})
            if row.get("thumb"):
                return self._picture(_query("/clips/thumb", id=key, v=row["thumb"]))
        elif kind == "stream":
            row = next((s for s in self.streams if s.get("handle") == key), {})
            for prop, route in (
                ("previewVersion", "/twitch/preview"),
                ("stillVersion", "/stills"),
                ("thumbnailVersion", "/channel/thumbnail"),
                ("pictureVersion", "/channel/picture"),
            ):
                if row.get(prop):
                    return self._picture(_query(route, handle=key, v=row[prop]))
        return ""

    def _banner_row(self):
        row = _map(_map(self._banners.get("people")).get(self._profile))
        return row if re.fullmatch("[0-9a-f]{16}", str(row.get("v", ""))) else {}

    def _banner(self):
        row = self._banner_row()
        if row:
            return self._picture(_query("/banner", user=self._profile, v=row["v"]), profile=True)
        return ""

    @Slot(str)
    def profile(self, uid):
        if not self.bannersAvailable or not uid:
            return
        if uid != self._profile:
            self._banner_editor.cancel()
            self._profile_movie.clear()
        self._profile = uid
        self._seen = {}
        self._read("boards")
        if not self._banners or self._banners.get("version") != _map(self._snapshot.get("banners")).get(
            "version"
        ):
            self._read("banners")
        else:
            self._banner()
        self._notify()

    @Slot()
    def closeProfile(self):
        self._profile = ""
        self._seen = {}
        self._profile_movie.clear()

    @Slot(str)
    def lastSeen(self, uid):
        if (
            not self.bannersAvailable
            or not uid
            or uid != self._profile
            or uid == self.api.my_id
            or self._access.get("lastSeen") is not True
        ):
            return
        # A no-store result belongs only to the current opening of this profile.
        reading = self._seen

        def seen(data, error, *_):
            if (
                not error
                and reading is self._seen
                and self._access.get("lastSeen") is True
                and _map(data).get("id") == uid
                and type(data.get("seen")) is int
            ):
                reading[uid] = data["seen"]
                self._notify()

        self._request("GET", _query("/people/seen", id=uid), seen)

    @Slot(str, result="QVariantMap")
    def person(self, uid):
        banner = self._banner_row() if self._profile == uid and uid else {}
        record = _map(_map(self._snapshot.get("people")).get(uid))
        account = _map(_map(self._accounts.get("people")).get(uid)) if self.enabled else {}
        activity = _map(account.get("activity"))
        kind = activity.get("kind")
        if kind not in ("playing", "streaming"):
            kind = ""
        title = str(activity.get("title") or "").strip() if kind else ""
        line = "Streaming" if kind == "streaming" else "Playing" if kind == "playing" else ""
        steam = _map(account.get("steam"))
        in_game = _map(self._accounts.get("steam")).get("on") is True and steam.get("inGame") is True
        steam_url = str(steam.get("url") or "")
        fan = {}
        if uid == self._profile and self.enabled and self._boards.get("fansOn") is True:
            fan = next((f for f in _rows(self._boards.get("fans")) if f.get("streamerId") == uid), {})
        return {
            "live": bool(record.get("live")),
            "handle": str(record.get("live") or "") if self.enabled else "",
            "voice": record.get("voice") in ("open", "muted"),
            "muted": record.get("voice") == "muted",
            "deafened": self._deafened.get(uid, False),
            "badge": str(record.get("badge") or ""),
            "game": title,
            "kind": kind,
            "activity": f"{line} {title}" if title else "In a game" if kind == "playing" else "",
            "steamName": str(steam.get("name") or "") if in_game else "",
            "steamGame": (str(steam.get("game") or "").strip() or "In a game") if in_game else "",
            "steamUrl": steam_url
            if in_game and re.fullmatch(r"https://steamcommunity\.com/profiles/[0-9]{17}", steam_url)
            else "",
            "awards": [str(x["label"]) for x in _rows(record.get("awards")) if x.get("label")],
            "rows": _rows(_map(_map(self._boards.get("people")).get(uid)).get("rows")),
            "fan": str(fan.get("fan") or ""),
            "fanHours": fan.get("hours", 0),
            "banner": self._profile_movie.show(self._banner()) if banner else "",
            "bannerType": str(banner.get("type") or ""),
            "bannerCrop": crop_rect(banner.get("crop")),
            "hasBanner": bool(banner),
            "seen": self._seen.get(uid, 0) if self._access.get("lastSeen") else 0,
        }

    def _banner_changed(self, data):
        history = self._plugin_history()
        if history:
            history.keep("banners", None)
        row = self._banner_row()
        if row and row["v"] != _map(data).get("v"):
            self._profile_movie.clear()
            self._cache.pop(_query("/banner", user=self._profile, v=row["v"]), None)
        self._banners_dirty = "banners" in self._pending
        self._tags.pop("banners", None)
        self._banners = {}
        self._read("banners")
        self._notify()

    @Slot(str)
    def clearBanner(self, uid):
        if not self.bannersAvailable or uid != self._profile or not self._banner_row():
            return
        path = "/me/banner" if uid == self.api.my_id else _query("/admin/banner", user=uid)
        self._action(path, method="DELETE", done=self._banner_changed)
