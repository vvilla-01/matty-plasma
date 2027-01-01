"""Contract 4 integration for the optional Matty server plugin."""

import base64
import collections
import math
import random
import re
import secrets
import time
import weakref
from urllib.parse import urlencode, urlsplit

from PySide6.QtCore import (
    Property,
    QObject,
    QThreadPool,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtNetwork import QNetworkRequest
from shiboken6 import isValid

from . import __version__, attest, looks, policy, verification
from .audience import audience
from .banner import ROW, BannerEditor, crop_rect
from .clip_cards import SHARE_ID, ClipCards
from .computer_key import Key, fingerprint
from .emblem import Emblem
from .files import desktop_files
from .free_times import FreeTimes
from .linked_accounts import SERVICES, LinkedAccounts
from .my_stream import IDENT, MyStream
from .network import BOOTSTRAP, FETCHED_ADDRESS
from .own_token import PATH as OWN_TOKEN
from .own_token import OwnToken, offer
from .picture_encoding import avif_ready
from .picture_info import probe
from .planning import Planning
from .profile_awards import beside, profile_awards
from .release import check_release
from .sample import SampleChats, SampleHours
from .selfcheck import installed_release
from .server_json import loads
from .soundboard import Soundboard
from .wallet import Wallet
from .whep import Player
from .work_hours import WorkHours

BASE = "/plugins/ceo.villa.matty/api/v1"
PREFIX = "custom_ceo.villa.matty_"
LIVE, CLIPS, PLANS, VOICE, BOARDS, ACCOUNT = range(6)
REFRESH = {"streams", "accounts", "boards", "banners", "levels", "looks"}
PEOPLE = ("levels", "looks")  # Lists the snapshot names a version for, from Matty Plugin 4.8.
CLIP_LIMIT = 1 << 30  # Matty Plugin's maxClipBytes.
KINDS = ("png", "gif", "jpeg", "webp")
AVIF_ROUTES = ("/stills?", "/clips/thumb?")  # Also kept as AVIF while the server tests it.
# Refusals about a bearer token that say the server no longer offers what the page shows.
STALE_OFFER = ("blocked", "guest", "linked", "not_made", "off")


def clean_token(value):
    return re.sub(r"^Bearer\s+", "", value.strip(), count=1, flags=re.I).strip()


def looks_like_token(text):
    return bool(re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", clean_token(text), re.I))


def _map(value):
    return value if isinstance(value, dict) else {}


PANEL_BOX = (720, 720)
TITLE_BOXES = {"backdrop": (1920, 1920), "cover": PANEL_BOX}  # The wide one can fill a television.


def _rows(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _query(endpoint, **params):
    return endpoint + "?" + urlencode(params)


def _copy(url):
    return BASE + _query("/picture", url=url)


def _image(raw, kinds=KINDS, side=0):
    """Accept only bounded, recognizable picture formats. Never hand a server URL to QML."""
    if not isinstance(raw, bytes) or len(raw) > 8 * 1024**2:
        return ""
    found = probe(raw)
    if not found:
        return ""
    fmt, width, height = found
    if fmt not in kinds or (side and max(width, height) > side) or width * height > 16777216:
        return ""
    return f"data:image/{fmt};base64," + base64.b64encode(raw).decode()


class _ClipDownload:
    """One account's short-lived ticket, redirect and cancellable local export."""

    def __init__(self, plugin, ident, output, saved):
        self.plugin, self.ident, self.output, self.saved = plugin, ident, output, saved
        self.stage = "queued"
        self.percent = -1
        self.reply = None
        self.header = b""
        self.size = 0

    def current(self):
        # A late callback must never affect a retry with the same clip ID.
        return self.plugin._downloads.get(self.ident) is self

    def stop(self):
        reply, self.reply = self.reply, None
        if reply is not None and reply.isRunning():
            reply.abort()
        output, self.output = self.output, None
        if output is not None:
            output.cancel()

    def finish(self, message):
        if self.current():
            del self.plugin._downloads[self.ident]
            self.stop()
            self.plugin._download_result(self.ident, message)
            self.plugin._next_ticket()

    def start(self):
        self.stage = "ticket"
        self.reply = self.plugin._request("POST", "/clips/download-ticket", self.ticket, {"id": self.ident})

    def ticket(self, data, error, status, headers):
        if not self.current():
            return
        url = _map(data).get("url")
        if error or status != 200:
            return self.finish(self.failure(status))
        if not isinstance(url, str) or not re.fullmatch(
            re.escape(BASE) + r"/clips/download\?t=[0-9a-f]{64}", url
        ):
            return self.finish("The server sent an invalid download ticket.")
        self.stage = "redeem"
        self.reply = self.plugin.load_media(url[len(BASE) :], self.redirect)

    def redirect(self, data, error, status, headers):
        if not self.current():
            return
        # Transport reports redirects as errors. Only this precise relative
        # GET on the original authenticated plugin route is expected.
        location = headers.get("location", "")
        if status != 303:
            return self.finish(self.failure(status))
        if not isinstance(location, str) or not re.fullmatch(
            r"download\?d=[A-Za-z0-9._-]{1,256}", location
        ):
            return self.finish("The server sent an unexpected clip address.")
        self.stage = "transfer"
        self.reply = self.plugin.load_media("/clips/" + location, self.received)
        if self.reply is not None:
            self.reply.readyRead.connect(self.drain)
            self.reply.downloadProgress.connect(self.progress)
        self.plugin._next_ticket()

    @staticmethod
    def failure(status):
        # Keep server URLs, grants and untrusted response bodies out of the UI.
        if status in (401, 403):
            return "The server no longer allows this download."
        if status in (404, 410):
            return "This clip or its download link expired."
        if status == 429:
            return "Download limit reached. Try again later."
        return "Clip download failed. Try again."

    def progress(self, done, total):
        if not self.current():
            return
        if total > CLIP_LIMIT or done > CLIP_LIMIT:
            return self.finish("Clips must be 1 GiB or smaller.")
        # The last percent includes validating and committing the saved file.
        value = min(99, max(0, done * 100 // total)) if total > 0 else -1
        if value > self.percent:
            self.percent = value
            self.plugin.downloadsChanged.emit()

    def drain(self):
        if not self.current() or self.reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) != 200:
            return
        # Drain incrementally before Transport's final readAll. Preserve error
        # responses for its normal handling and never buffer a whole movie.
        while self.current() and self.reply.bytesAvailable():
            chunk = bytes(self.reply.read(256 * 1024))
            if not chunk or not self.append(chunk):
                return

    def append(self, chunk):
        if self.size + len(chunk) > CLIP_LIMIT:
            return self.finish("Clips must be 1 GiB or smaller.")
        self.header += chunk[: 12 - len(self.header)]
        if len(self.header) >= 8 and self.header[4:8] != b"ftyp":
            return self.finish("Invalid MP4 video.")
        try:
            self.output.write(chunk)
        except OSError:
            return self.finish("Could not write this clip. Check available disk space.")
        self.size += len(chunk)
        return True

    def received(self, data, error, status, headers):
        if not self.current():
            return
        if error or status != 200 or not isinstance(data, bytes):
            return self.finish(self.failure(status))
        if data and not self.append(data):
            return
        if len(self.header) < 12:
            return self.finish("Invalid MP4 video.")
        if "content-length" in headers and str(self.size) != headers["content-length"]:
            return self.finish("The clip download was incomplete. Try again.")
        # The transport deletes the reply now, and the helper answers later.
        self.reply = None
        output, self.output = self.output, None
        self.stage = "saving"
        output.commit(lambda error: self.finish(error or self.saved))


class Plugin(QObject):
    changed = Signal()
    profileAwardsChanged = Signal()
    profileAwards = Property("QVariantList", lambda self: self._profile_awards, notify=profileAwardsChanged)
    imagesChanged = Signal()
    cardsChanged = Signal()
    shareChanged = Signal()
    downloadsChanged = Signal()
    sectionChanged = Signal()
    peopleChanged = Signal()
    lookChanged = Signal()
    streamChatted = Signal(object)  # Something changed in the chat of a stream that the reader looks at.
    notice = Signal(str)
    releaseResult = Signal(int, str, str)
    releaseRead = Signal(int, str, object)

    def __init__(self, api, *, account=None):
        super().__init__()
        self.api = api
        self._account = weakref.ref(account) if account is not None else None
        self._voice = None
        self._player = Player(self)
        self.imagesChanged.connect(self._player.find_poster)
        self.cardsChanged.connect(self._player.watched)
        self._share_owner = secrets.token_hex(16)
        self._shared = ClipCards(self)
        self._banner_editor = BannerEditor(self)
        self._row_editor = BannerEditor(self, ROW)
        self._soundboard = Soundboard(self)
        self._my_stream = MyStream(self, looks_like_token)
        self._own_token = OwnToken(self)
        self._linked_accounts = LinkedAccounts(self)
        self._free_times = FreeTimes(self)
        self._work_hours = WorkHours(self)
        self._planning = Planning(self, looks_like_token)
        self.sample = None
        self._emblem = Emblem(self, _image)
        self._cache = collections.OrderedDict()
        self._gallery = None
        self._profile_awards = []
        self._people = {}
        self._people_revision = 0
        self._look_busy = False
        self._look_error = ""
        # Everybody's app sees a new version at the same moment. Spread the reads.
        self._people_timer = QTimer(self, singleShot=True)
        self._people_timer.timeout.connect(self._read_people)
        self._downloads = {}
        self._download_results = {}
        self._parked_results = {}
        self._revision = self._epoch = self._generation = 0
        self._timer = QTimer(self, interval=50000)
        self._timer.timeout.connect(self._periodic)
        # Whether the server asks Giphy for the GIF search. None until it has said.
        self._gif_search = None
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self.refreshAccess)
        self._release_ticket = self._access_ticket = 0
        self.releaseResult.connect(self._verified)
        self._proof_ticket = 0
        self._session_key = None
        self.releaseRead.connect(self._release_read)
        if account is not None and hasattr(api, "appRefused"):
            api.appRefused.connect(self._refused)
        self.reset()

    def _notify(self):
        self._revision += 1
        self._came_in()
        self._own_token.follow(self._access if self.enabled else {})
        if self._profile or self._profile_awards:
            self._refresh_profile_awards()
        self.changed.emit()

    @property
    def voice(self):
        return self._voice

    @voice.setter
    def voice(self, val):
        self._voice = val
        val.refreshRequested.connect(self.refreshAccess)
        val.changed.connect(self._soundboard.follow)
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
        self._soundboard.follow()

    def reset(self):
        self._epoch += 1
        self._timer.stop()
        self._retry.stop()
        self.in_call = False
        self._preview = self._visible = self._busy = False
        self.sample_chats = None
        self._access = {}
        self._gif_search = None
        self._emblem.clear()
        self._section = LIVE
        self._last_check = 0
        self._problem = self._target = self._refusal = ""
        self._entering, self._awaited = "", None
        self._access_ticket += 1
        self._proof_ticket += 1
        self._proving, self._fingerprint = False, ""
        self._proof_problem = self._proof_reason = ""
        self._proof_after, self._proof_gap = 0, 60
        self._earning, self._earn_after, self._earn_gap = False, 0, 60
        self._invalidate("disconnected")
        self._pending = set()
        self._tags = {}
        self._drop()
        self._notify()
        self.sectionChanged.emit()

    def _drop(self):
        self._generation += 1
        downloads, self._downloads = self._downloads, {}
        for task in downloads.values():
            task.stop()
        self._download_results.clear()
        owner = self._account() if self._account else None
        if not owner or owner.closed:
            self._parked_results.clear()
        self.downloadsChanged.emit()
        if downloads:
            self._trim_downloads()
        self._player.clear_session()
        self._banner_editor.cancel()
        self._row_editor.cancel()
        self._banners_dirty = False
        self._people_timer.stop()
        self._people, self._people_failed = {}, {}
        self._people_dirty = set()
        self._rank = {}
        self._look_busy, self._look_error = False, ""
        self.lookChanged.emit()
        self._people_updated()
        self._pending.clear()
        self._tags.clear()
        for path in self._cache:
            self._forget_picture(path)
        self._cache.clear()
        self._shared.clear()
        self._snapshot = self._accounts = self._boards = self._banners = {}
        self._clips = []
        self._clips_version = None
        self._profile = ""
        self._seen = {}
        self._roster()
        self._soundboard.clear()
        self._my_stream.clear()
        self._own_token.close()
        self._linked_accounts.clear()
        self._free_times.clear()
        self._work_hours.clear()
        self._planning.clear()
        self.shareChanged.emit()
        self.cardsChanged.emit()
        self.imagesChanged.emit()

    def park(self):
        # Keep access and roster updates on the original authenticated socket.
        # Forms, profile media and editor state belong to the visible panel.
        self.panelVisible(False)
        self._banner_editor.cancel()
        self._row_editor.cancel()
        self._soundboard.show(False)
        self._my_stream.clear()
        self._own_token.close()
        self._linked_accounts.hide()
        self._work_hours.clear()
        self._planning.hide()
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
            version="4.8.0",
            configured=True,
            voice={"talk": "off", "reason": "Sign in to join a voice channel."},
        )
        self._emblem.heard(self._access)
        self._invalidate("preview")
        self.sample = SampleHours(self.api.my_id)
        self.sample_chats = SampleChats()
        self._snapshot = {
            "configured": True,
            "people": {
                "mara": {
                    "live": "a",
                    "voice": "open",
                    "awards": [
                        dict(kind="snooper", rank=1, label="Top Snooper"),
                        dict(kind="alltime", rank=1, label="1st for airtime, all time"),
                        dict(kind="ach", family="streamed", tier=7, label="Streamed 500 hours"),
                    ],
                },
                "finn": {
                    "voice": "muted",
                    "awards": [
                        dict(kind="clipper", rank=1, label="Best Clipper, all time"),
                        dict(kind="ach", family="thumbs", tier=3, label="50 upvotes on their clips"),
                    ],
                },
                "sofia": {"live": "b", "awards": [dict(kind="month", rank=2, label="2nd this month")]},
            },
            "streams": [
                dict(
                    title="Mara Chen",
                    handle="a",
                    userId="mara",
                    viewers=7,
                    watchers=[
                        {"userId": "finn", "who": "Finn Ross"},
                        {"userId": "sofia", "who": "Sofia Vale"},
                        {"userId": "zara", "who": "Zara Khan"},
                        {"userId": "noah", "who": "Noah Reed"},
                    ],
                    others=3,
                    nowPlaying={"title": "Hades II"},
                    motd="A first trip to the surface",
                    chat=True,
                ),
                dict(
                    title="Sofia Vale",
                    handle="b",
                    userId="sofia",
                    viewers=3,
                    watchers=[{"userId": "noah", "who": "Noah Reed"}],
                    others=2,
                    nowPlaying={"title": "Stardew Valley"},
                    motd="Spring on the farm",
                    chat=True,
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
            "levels": {"version": "demo"},
            "looks": {"version": "demo"},
            "freeTimes": {"version": "demo"},
        }
        self._people = {
            "levels": {"version": "demo", "people": {"mara": 12, "finn": 7, "sofia": 9, "zara": 3}},
            "looks": {
                "version": "demo",
                "people": {
                    "mara": {
                        "name": "#f2c14e",
                        "nameOnDark": "#f2c14e",
                        "nameOnLight": "#866500",
                        "background": "#1d2b4f",
                        "text": "#ffffff",
                    }
                },
            },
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
            "steam": {"on": True},
            "twitch": {"on": True},
            "hytale": {"on": True},
            "people": {
                "mara": {
                    "activity": {"title": "Hades II", "kind": "streaming"},
                    "steam": {"name": "maramoon", "state": "online"},
                    "twitch": {"login": "maramoon", "name": "MaraMoon"},
                    "hytale": {"name": "MaraMoon"},
                },
                "finn": {
                    "activity": {"title": "Balatro", "kind": "playing"},
                    "steam": {"name": "finnegan", "state": "away"},
                },
                "sofia": {"activity": {"title": "Stardew Valley", "kind": "streaming"}},
            },
        }
        self._boards = {
            "people": {
                "mara": {
                    "rows": [
                        dict(
                            kind="board",
                            id="alltime",
                            rank=1,
                            title="Champion",
                            board="All time",
                            seconds=528650,
                        ),
                        dict(
                            kind="board",
                            id="snooper",
                            rank=1,
                            title="Top Snooper",
                            seconds=80400,
                            doing="watching others",
                        ),
                        dict(
                            kind="achievements",
                            title="Achievements",
                            steps=[
                                dict(id="streamed", tier=3, name="Streamed 100 hours"),
                                dict(id="podium", tier=2, name="On the podium 3 months"),
                                dict(id="freetimes", tier=1, name="Added free times"),
                                dict(id="android", tier=1, name="Official Matty for Android"),
                                dict(id="plasma", tier=1, name="Official Matty Plasma"),
                            ],
                        ),
                    ]
                }
            },
            "month": [
                dict(rank=i + 1, title=n, seconds=s)
                for i, (n, s) in enumerate(
                    [("Sofia Vale", 42650), ("Mara Chen", 35670), ("Noah Reed", 20410)]
                )
            ],
        }
        self._boards["allTime"] = [
            dict(rank=i + 1, title=n, seconds=s)
            for i, (n, s) in enumerate(
                [("Mara Chen", 528650), ("Sofia Vale", 250212), ("Finn Ross", 106540)]
            )
        ]
        self._boards["chat"] = [
            dict(rank=i + 1, title=n, level=level, xp=xp)
            for i, (n, level, xp) in enumerate(
                [("Mara Chen", 12, 7270), ("Sofia Vale", 9, 3980), ("Finn Ross", 7, 2310)]
            )
        ]
        self._boards["chatTotal"] = 3
        self._people_updated()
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
    appBlocked = Property(bool, lambda self: self._blocked(), notify=changed)

    @Property("QVariantMap", notify=changed)
    def verificationReport(self):
        return verification.report(
            self._access,
            self._policy_status,
            self._release_result,
            self._refusal,
            dict(
                busy=self._proving and not self._earning,
                problem=self._proof_problem,
                reason=self._proof_reason,
                fingerprint=self._fingerprint,
                ready=self._access.get("app")
                and attest.wanted(self._access["app"], __version__, again=True),
            ),
        )

    contract = Property(int, lambda self: self._access.get("contract", 0), notify=changed)
    # Whether the server keeps copies of pictures from other sites. See keeps_copy.
    keepsPictures = Property(
        bool, lambda self: isinstance(self._access.get("pictures"), dict), notify=changed
    )
    liveCount = Property(
        int,
        lambda self: sum(not x.get("paused") and not x.get("alwaysOn") for x in self.streams),
        notify=changed,
    )
    twitchEmbed = Property(bool, lambda s: s._snapshot.get("twitchEmbed") is True, notify=cardsChanged)
    # The server is trying out AVIF. Its pictures and the photos in chat may use it until that ends.
    avifTest = Property(
        bool, lambda self: _map(self._snapshot.get("pictures")).get("avif") is True, notify=cardsChanged
    )
    # An AVIF photo is made beside a WebP, and only where one may go.
    avifPhotos = Property(
        bool, lambda self: self.avifTest and self.takes("image/webp", "photos"), notify=cardsChanged
    )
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
    soundboard = Property(QObject, lambda self: self._soundboard, constant=True)
    myStream = Property(QObject, lambda self: self._my_stream, constant=True)
    ownToken = Property(QObject, lambda self: self._own_token, constant=True)
    linkedAccounts = Property(QObject, lambda self: self._linked_accounts, constant=True)
    freeTimes = Property(QObject, lambda self: self._free_times, constant=True)
    workHours = Property(QObject, lambda self: self._work_hours, constant=True)
    planning = Property(QObject, lambda self: self._planning, constant=True)
    emblem = Property(QObject, lambda self: self._emblem, constant=True)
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

    member = Property(
        bool,
        lambda self: self.access == "letIn" and self._access.get("everybody") is True,
        notify=changed,
    )
    canVote = Property(bool, lambda self: self._may("vote"), notify=changed)
    canJoin = Property(bool, lambda self: self._may("join"), notify=changed)
    canPlan = Property(bool, lambda self: self.enabled and self.access == "linked", notify=changed)
    # Whether the server makes this reader a bearer token, and with it a stream of their own.
    canSetUp = Property(
        bool,
        lambda self: self.contract >= 4 and not self._blocked() and offer(self._access) == "make",
        notify=changed,
    )
    # The way in that is being tried: "link", "make" or none. The other one waits.
    entering = Property(str, lambda self: self._entering, notify=changed)
    streamAddress = Property(
        str,
        lambda self: looks.stream_address(self._access.get("whip")) if self.enabled else "",
        notify=changed,
    )
    peopleRevision = Property(int, lambda self: self._people_revision, notify=peopleChanged)
    levelsOn = Property(bool, lambda self: bool(self._word("levels")), notify=peopleChanged)
    looksOn = Property(bool, lambda self: bool(self._word("looks")), notify=peopleChanged)
    lookPictures = Property(
        bool,
        lambda self: (
            self.bannersAvailable
            and self.looksOn
            and _map(self._snapshot.get("looks")).get("pictures") is True
        ),
        notify=peopleChanged,
    )
    rowEditor = Property(QObject, lambda self: self._row_editor, constant=True)
    lookBusy = Property(bool, lambda self: self._look_busy, notify=lookChanged)
    lookError = Property(str, lambda self: self._look_error, notify=lookChanged)

    def takes(self, mime, use="types"):
        """Whether this server takes a newer picture type. Matty Plugin 4.11 and older name none.

        types is for the pictures that go to the plugin. photos is for those in
        messages. Mattermost's previews of a WebP photo are washed out, and the
        plugin names the type only where it puts them right.
        """
        types = _map(self._snapshot.get("pictures")).get(use)
        return isinstance(types, list) and mime in types

    def _may(self, action):
        """Linked readers may do everything. A member let in may do only what the server lists."""
        if not self.enabled:
            return False
        allowed = self._access.get("can")
        return self.access == "linked" or (isinstance(allowed, list) and action in allowed)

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
        return bool(self._refusal or policy.denial(self._access.get("app")))

    def _invalidate(self, status):
        self._policy_status = status
        self._release_ticket += 1
        self._release_key = None
        self._release_result = ("unavailable", "No current plugin manifest.")

    @Slot(str)
    def _refused(self, code, retry=True):
        # A denial from any plugin surface invalidates an older /access in flight.
        if self._preview or code not in ("app_outdated", "app_unverified"):
            return
        self._access_ticket += 1
        self._busy = False
        self._refusal = code
        self._access["access"] = "locked"
        self._problem = policy.message(code)
        self._timer.stop()
        self._drop()
        self._notify()
        if retry:
            self.refreshAccess()

    @Slot(bool)
    def panelVisible(self, visible):
        self._visible = visible
        if not visible:
            self._free_times.left()
        elif not self._preview:
            self.refresh()

    def _periodic(self):
        # A direct Mumble call also depends on the panel's room permissions.
        watching = self._player.active or self.in_call
        if watching or self._visible:
            self.refreshAccess()
        if self.enabled and (self._visible or watching):
            self._read("streams")
            if self._visible and self._section == BOARDS:
                self._read("boards")
            if self._visible and self._section == PLANS:
                self._free_times.tick()

    def _request(self, method, path, callback, body=None, *, lasting=False, **options):
        """lasting is for an answer that still counts once the access was read anew."""
        bootstrap = path[1:] in BOOTSTRAP
        if self._preview or (not bootstrap and self._blocked()):
            return
        epoch, generation = self._epoch, self._generation

        def done(data, error, status, headers):
            if epoch != self._epoch or (not (bootstrap or lasting) and generation != self._generation):
                return
            code = _map(data).get("code")
            if error and not bootstrap and code in ("app_outdated", "app_unverified"):
                self._refused(code)
                return
            if error and code in ("locked", "watch_only"):
                if path != "/access":
                    self.refreshAccess()
                if code == "locked":
                    self._access["access"] = "locked"
                    self._problem = error
                    self._drop()
                    self._notify()
            callback(data, error, status, headers)

        return self.api.request(method, BASE + path, done, body, **options)

    @Slot()
    def refreshAccess(self):
        elapsed = time.monotonic() - self._last_check
        if self._busy:
            # The answer under way can be older than what this is about.
            self._retry.start(1000)
        elif elapsed < 2:
            self._retry.start(max(1, int(2001 - 1000 * elapsed)))
        else:
            self._check(False)

    @Slot()
    def refresh(self):
        self._retry_pictures()
        self._check(True)

    def _check(self, force):
        if self._preview or self._busy:
            return
        self._retry.stop()
        self._access_ticket += 1
        ticket = self._access_ticket
        if not self._access:
            self._invalidate("checking")
        self._last_check = time.monotonic()
        self._busy = True
        self._notify()

        def checked(data, error, status, headers):
            if ticket != self._access_ticket:
                return
            self._busy = False
            unknown = not error and _map(data).get("access") == "unknown"
            if status in (404, 501):
                # No such plugin, or none at all.
                self._gif_search = False
            elif not error and isinstance(data, dict):
                self._gif_search = data.get("gifSearch") is True
            if unknown and _map(data.get("app")):
                # The plugin computes app verification separately from stream
                # membership. Reuse an existing grant only for the latter.
                data = dict(data, access=self.access if self.enabled else "unknown")
                # It leaves these out as well, and an open page would lose them for a moment.
                for name in ("whip", "publishKey") if self.enabled else ():
                    if name in self._access:
                        data.setdefault(name, self._access[name])
            if status == 404:
                self._invalidate("absent")
                self._refusal = ""
                self._access = {}
                self._emblem.heard({})
                self._drop()
                self._timer.stop()
                self._problem = "Matty Plugin is not installed on this server."
            elif error or not isinstance(data, dict) or (unknown and not _map(data.get("app"))):
                self._invalidate("unavailable")
                self._problem = error or "The server could not check access. Try again shortly."
                self._emblem.heard(None)
                # Keep an unrestricted session on transient network failures. Never
                # preserve a required verification through a failed policy read.
                previous_app = _map(self._access.get("app"))
                denial = policy.denial(_map(data).get("app"))
                code = _map(data).get("code")
                if code in ("app_unverified", "app_outdated"):
                    denial = code
                if not denial and previous_app.get("check") == "require":
                    denial = "app_policy_unknown"
                if denial:
                    self._problem = policy.message(denial)
                    self._refusal = denial
                    self._access["access"] = "locked"
                    self._drop()
            else:
                changed = self.access != data.get("access") or self.version != data.get("version")
                previous = self.enabled
                self._access = data = dict(data)
                self._emblem.heard(data)
                self._refusal = policy.denial(data.get("app"))
                if type(data.get("contract")) is not int:
                    data["contract"] = 0
                self._problem = ""
                if self.contract < 4:
                    self._invalidate("unsupported")
                    self._problem = "Matty Plugin 4.0.0 or newer is required."
                elif self._blocked():
                    self._problem = policy.message(self._refusal)
                elif unknown:
                    self._problem = "The server could not check access. Try again shortly."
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
                if self.contract >= 4:
                    self._policy_status = "current"
                    self._release(force)
                    self._prove()
                self._roster()
            self._notify()

        self._request("GET", "/access", checked)

    def _release(self, force):
        version = self.version
        hint = _map(self._access.get("release"))
        state = hint.get("state")
        key = (version, state, hint.get("version"))
        if not force and self._release_key == key and self._release_result[0] != "unavailable":
            return
        self._release_key = key
        self._release_ticket += 1
        ticket = self._release_ticket
        if "release" in self._access and (
            state not in ("signed", "unsigned", "altered") or hint.get("version") != version
        ):
            self._release_result = ("failed", "The server reported inconsistent release details.")
            return
        if state == "altered":
            self._release_result = ("failed", "The server reports changed plugin files.")
            return
        self._release_result = ("checking", "Checking the plugin manifest…")

        def loaded(data, error, *_):
            if ticket != self._release_ticket:
                return
            if error:
                code = _map(data).get("code")
                if code in ("app_unverified", "app_outdated"):
                    self._refused(code, retry=False)
                self._verified(ticket, "unavailable", "Could not read the plugin manifest.")
                return
            verification.background_check(
                self, "releaseResult", ticket, lambda: check_release(data, version, state)
            )

        self._request("GET", "/release", loaded)

    def _prove(self, again=False):
        """Answer the server's app check from an installed, signed release. Unsigned copies stay silent."""
        now, app = time.monotonic(), self._access.get("app")
        if self._preview or not self.api.my_id or (self._proving and not self._earning):
            return
        # A server that keeps answering "none" must not turn every refresh into a proof.
        if attest.wanted(app, __version__, again=again):
            if now < self._proof_after and not again:
                return
            # This takes over from a proof for the achievement alone, whose answers then come too late.
            self._proof_after = now + self._proof_gap
            self._proof_gap = min(2 * self._proof_gap, 1800)
            self._earning = False
            self._proof_problem = self._proof_reason = ""
        elif not self._proving and attest.earns(app) and now >= self._earn_after:
            # For the achievement alone: nothing waits for it, so nothing is said of it either.
            self._earn_after = now + self._earn_gap
            self._earn_gap = min(2 * self._earn_gap, 1800)
            self._earning = True
        else:
            return
        self._proving = True
        self._proof_ticket += 1
        target, ticket = weakref.ref(self), self._proof_ticket

        def read():
            state, _, release = installed_release()
            receiver = target()
            if receiver is not None and isValid(receiver):
                receiver.releaseRead.emit(ticket, state, release)

        QThreadPool.globalInstance().start(read)

    @Slot(int, str, object)
    def _release_read(self, ticket, state, release):
        if ticket != self._proof_ticket or not self._proving:
            return
        if release is None:
            self._earn_after = math.inf
            return self._proved(
                "This copy has no signed release to show."
                if state == "unsigned"
                else "The installed files did not pass their own release check."
            )
        site, uid = self.api.base, self.api.my_id
        if self._earning:
            # The server keeps nothing of this computer, so its own key and the wallet stay out of it.
            return self._send_proof(ticket, Key(), site, uid, release)
        try:
            key = self._computer_key(site, uid)
        except Exception:
            return self._proved("Could not open this computer's key. Unlock your wallet, then try again.")
        self._fingerprint = fingerprint(key.public)
        self._send_proof(ticket, key, site, uid, release)

    def _computer_key(self, site, uid):
        owner = self._account() if self._account else None
        if owner is not None and owner.client.settings["remember"]:
            return Wallet().computer(site, uid)
        # Nothing is kept for this session, so neither is its key.
        if self._session_key is None or self._session_key[0] != (site, uid):
            self._session_key = (site, uid), Key()
        return self._session_key[1]

    def _send_proof(self, ticket, key, site, uid, release, retry=True):
        def answered(data, error, status, _):
            if ticket != self._proof_ticket:
                return
            if status == 409 and retry:
                return self._send_proof(ticket, key, site, uid, release, retry=False)
            if error:
                return self._proved("The server did not take this computer's proof.", error)
            if _map(data).get("state") in ("verified", "unverified"):
                # An administrator's change makes a verdict "none" again. Answer that soon.
                self._proof_after, self._proof_gap = time.monotonic() + 10, 60
                if self._earning:
                    self._earn_after = math.inf  # It is there now, or this copy cannot earn it.
            self._proved("")
            self._check(False)

        def challenged(data, error, *_):
            if ticket != self._proof_ticket:
                return
            word = attest.challenge(data)
            if error or not word:
                return self._proved("The server did not offer a challenge.", error)
            try:
                proof = attest.body(key, site, uid, word, release)
            except Exception:  # The wallet has closed since it gave out the public half.
                return self._proved(
                    "Could not open this computer's key. Unlock your wallet, then try again."
                )
            self._request("POST", "/app/attest", answered, proof)

        self._request("POST", "/app/challenge", challenged)

    def _proved(self, problem, reason=""):
        self._proving = False
        if self._earning:
            return
        self._proof_problem = problem
        self._proof_reason = attest.reason({"reason": reason})
        self._notify()

    @Slot()
    def proveAgain(self):
        """The person asked, for example after an administrator approved this computer."""
        self._prove(again=True)
        self._notify()

    @Slot(int, str, str)
    def _verified(self, ticket, state, detail):
        if ticket == self._release_ticket:
            self._release_result = (state, detail)
            self._notify()

    def _read_section(self):
        if self._section == CLIPS:
            self._read("clips")
        elif self._section == BOARDS:
            self._read("boards")
        elif self._section == PLANS:
            self._free_times.read()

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
            if key in PEOPLE:
                if key in self._people_dirty:
                    self._people_dirty.discard(key)
                    return self._read(key)
                if not self._word(key):
                    return  # Turned off while this read was out.
                if error:
                    self._people_failed[key] = time.monotonic()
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
            elif key in PEOPLE:
                self._people_failed.pop(key, None)
                rows = _map(data.get("people"))
                self._people[key] = {
                    "version": data.get("version"),
                    "people": looks.levels(rows)
                    if key == "levels"
                    else {uid: row for uid, entry in rows.items() if (row := looks.look(entry))},
                }
                self._people_updated()
                self._read_rank()
            elif key == "clips":
                self._clips = _rows(data.get("clips"))
                owner = self._account() if self._account else None
                if self._parked_results and owner and owner.active:
                    allowed = {r["id"] for r in self._clips if isinstance(r.get("id"), str)}
                    self._download_results.update(
                        (key, msg) for key, msg in self._parked_results.items() if key in allowed
                    )
                    self._parked_results.clear()
                    self.downloadsChanged.emit()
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
        held = self._player.held
        self._snapshot = snapshot
        if self._player.handle and not any(s.get("handle") == self._player.handle for s in self.streams):
            self._player.stop()
        elif held != self._player.held:
            self._player.changed.emit()
        if self._visible and self._section == CLIPS:
            if self._clips_version != _map(snapshot.get("clips")).get("version"):
                self._read("clips")
        self._follow_people()
        if self._boards and self._boards.get("version") != _map(snapshot.get("boards")).get("version"):
            self._read("boards")
        self._free_times.follow(self._visible and self._section == PLANS)
        self._roster()
        self.cardsChanged.emit()

    def _word(self, key):
        """The snapshot's version of a list, or nothing while its feature is off."""
        word = _map(self._snapshot.get(key)).get("version")
        return word if isinstance(word, str) else ""

    def _people_updated(self):
        self._people_revision += 1
        self.peopleChanged.emit()

    def _follow_people(self):
        for key in PEOPLE:
            word = self._word(key)
            if not word:
                self._tags.pop(key, None)
                self._people_failed.pop(key, None)
                if key == "levels":
                    self._rank = {}
                if key == "looks" and self._row_editor.draft:
                    self._row_editor.cancel()
                self._people.pop(key, None)
            elif key not in self._people:
                if time.monotonic() - self._people_failed.get(key, -60) >= 30:
                    self._read(key)
            elif self._people[key]["version"] != word and not self._people_timer.isActive():
                self._people_timer.start(random.randrange(3000))
        self._people_updated()

    def _read_people(self):
        for key in PEOPLE:
            if self._word(key) and _map(self._people.get(key)).get("version") != self._word(key):
                self._read(key)

    @Slot(str, bool, result=int)
    def level(self, uid, unlisted):
        """A level to show beside a name, or -1. Unlisted people have level 0, bots and guests none."""
        if not uid or not self.levelsOn or "levels" not in self._people:
            return -1
        return self._people["levels"]["people"].get(uid, 0 if unlisted else -1)

    def _look(self, uid):
        return _map(_map(self._people.get("looks")).get("people")).get(uid, {}) if self.looksOn else {}

    @Slot(str, result="QVariantMap")
    def look(self, uid):
        row = self._look(uid)
        if "picture" not in row:
            return row
        crop = crop_rect(row["picture"].get("crop"))
        animated = row["picture"]["type"] == "gif"
        row = {key: value for key, value in row.items() if key != "picture"}
        if self.lookPictures:
            row.update(picture=True, animated=animated, crop=crop)
        return row

    @Slot(str, result=str)
    def lookPicture(self, uid):
        path = self._look_path(uid)
        return self._shown(path, profile=True, look=True) if path else ""

    def _look_path(self, uid):
        picture = self._look(uid).get("picture")
        if picture and self.lookPictures:
            return _query("/look/picture", user=uid, v=picture["v"])
        return ""

    def editable_picture(self, banner):
        if banner:
            return self._banner_row(), self._banner()
        uid = self.api.my_id
        return self._look(uid).get("picture", {}), self._picture(
            self._look_path(uid), profile=True, look=True
        )

    def look_changed(self):
        if "looks" in self._pending:
            self._people_dirty.add("looks")
        else:
            self._read("looks")

    def _change_look(self, method, path, body=None):
        if self._look_busy or self._preview or not self.bannersAvailable:
            return
        self._look_busy, self._look_error = True, ""
        self.lookChanged.emit()

        def changed(data, error, *_):
            self._look_busy, self._look_error = False, error or ""
            self.lookChanged.emit()
            if not error:
                self.look_changed()

        self._request(method, path, changed, body)

    @Slot("QVariantMap")
    def saveLook(self, colors):
        if not self.looksOn:
            return
        body = {}
        for part in looks.PARTS:
            value = str(colors.get(part) or "").strip().lower()
            if value and not looks.COLOR.fullmatch(value):
                self._look_error = "Write a color as #rrggbb."
                self.lookChanged.emit()
                return
            body[part] = value or None
        self._change_look("PUT", "/me/look", body)

    @Slot()
    def clearLookPicture(self):
        self._change_look("DELETE", "/me/look/picture")

    @Slot(str)
    def removeLook(self, uid):
        """A system administrator's action. The server checks the permission."""
        if uid and uid == self._profile and uid != self.api.my_id:
            self._change_look("DELETE", _query("/admin/look", user=uid))

    def _read_rank(self):
        uid = self._profile
        if not uid or not self.levelsOn or not self.bannersAvailable or "rank" in self._pending:
            return
        self._pending.add("rank")

        def loaded(data, error, *_):
            self._pending.discard("rank")
            if uid != self._profile:
                return self._read_rank()
            if not error and self.levelsOn:
                self._rank = {uid: looks.rank(data)}
                self._people_updated()

        self._request("GET", _query("/levels/person", id=uid), loaded)

    @Slot(str, result="QVariantMap")
    def rankCard(self, uid):
        return self._rank.get(uid, {})

    def event(self, name, data=None):
        if data is None:
            return super().event(name)
        if self._preview or not isinstance(name, str) or not name.startswith(PREFIX):
            return
        kind = name[len(PREFIX) :]
        if kind == "me":
            self.refreshAccess()
            self._linked_accounts.heard()
        elif kind == "accounts":
            self._read("accounts")
        elif kind == "sound":
            self._soundboard.heard(data)
        elif kind == "stream_chat":
            self.streamChatted.emit(data)
        elif kind == "streams" and self.enabled:
            try:
                payload = loads(data.get("payload", ""))
            except (TypeError, ValueError):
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
            if index != PLANS:
                self._free_times.left()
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
        if self._entering:
            return
        token = clean_token(value)
        if not token:
            self.notice.emit("Paste your bearer token first.")
        elif self.contract >= 4 and not self._blocked():
            self._enter("link", "/me/link", {"token": token})

    @Slot()
    def setUpStreaming(self):
        """Have the server make the reader a stream with a bearer token, and link it to their account."""
        if self.canSetUp:
            self._enter("make", OWN_TOKEN)

    def _enter(self, way, path, body=None):
        if self._entering or self.access == "linked":
            return
        self._entering, self._awaited = way, (asked := object())
        self._notify()

        def answered(data, error, *_):
            if self._awaited is not asked:
                return  # The server's own event came first, and the panel is open.
            self._awaited = None
            if error:
                self._entering = ""
                self._notify()
                self.refused(data, error)
                return
            # What is under way may have been answered before this.
            self._access_ticket += 1
            self._busy = False
            self.refresh()

        # Behind the lock, every read of the access begins the panel anew.
        self._request("POST", path, answered, body, lasting=True)

    def _came_in(self):
        """Whether the way in that is being tried has led somewhere, or can't any more."""
        way = self._entering
        if not way:
            return
        if self.access == "linked":
            self._entering, self._awaited = "", None
            if way == "make":
                # Where the token can be shown, so that the reader sees what comes next.
                self.selectSection(ACCOUNT)
        elif self._blocked() or not (self._awaited or self._busy):
            # This copy of Matty is kept out itself, or the server's yes did not open anything.
            self._entering, self._awaited = "", None

    def refused(self, data, error):
        """Say why not, and read the access again if the page showed what is no longer offered."""
        self.notice.emit(error)
        if _map(data).get("code") in STALE_OFFER:
            self.refreshAccess()

    @Slot()
    def unlink(self):
        if self.access == "linked" and not self._blocked():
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
        return self.clip_picture(ident, self.sharedClip(ident).get("thumb"))

    def clip_picture(self, ident, thumb):
        return self._shown(_query("/clips/thumb", id=ident, v=thumb), still=True) if thumb else ""

    @Slot(str)
    def retryClip(self, ident):
        if self.enabled and not self._preview:
            self._shared.retry(ident)

    @Slot(str)
    def playSharedClip(self, ident):
        card = self.sharedClip(ident)
        if card["state"] == "ready" and ident in self._shared.visible and not self._preview:
            self._player.clip(card["title"] or "Clip", _query("/clips/video", id=ident), card, lookup=True)

    def clip_details(self, ident, callback):
        # A shared post has a summary without trim offset or download rights.
        if not self.enabled or not SHARE_ID.fullmatch(ident):
            return

        def loaded(data, error, status, headers):
            if status == 410 and self.enabled:
                self._shared.gone(ident)
            callback(data, error, status, headers)

        return self._request("GET", _query("/clips/clip", id=ident), loaded)

    @Slot(str, bool)
    def vote(self, ident, up):
        clip = self.sharedClip(ident)
        if clip["state"] in ("loading", "invalid", "retry"):
            clip = next((c for c in self._clips if c.get("id") == ident), {})
        key = "vote:" + ident
        if not clip.get("canVote") or not self.canVote or key in self._pending:
            return

        def voted(data):
            self._player.update_vote(ident, data)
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
        if joining and not self.canJoin:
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

    def demo_plan(self, sent):
        """Keep a plan of the demo in this session."""
        plans = [p for p in self._snapshot["schedule"] if p["id"] != sent.get("id")]
        mine = {"id": f"plan{len(plans) + 1}", "who": "You", "userId": self.api.my_id, "joined": []}
        plans.append(mine | sent)
        self._snapshot["schedule"] = sorted(plans, key=lambda p: p["startsAt"])
        self.cardsChanged.emit()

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

    def keeps_copy(self, url):
        """Whether the server may be asked for its own copy of that picture from another site."""
        word = self._access.get("pictures")
        if not isinstance(word, dict) or self._preview or self._blocked() or not self.api.token:
            return False
        try:
            host = (urlsplit(url).hostname or "").rstrip(".")
        except ValueError:
            return False
        if len(self.api.base + _copy(url)) > FETCHED_ADDRESS:
            return False
        left = word.get("except")
        left = [site for site in left if isinstance(site, str) and site] if isinstance(left, list) else []
        return bool(host) and not any(host == site or host.endswith("." + site) for site in left)

    def picture(self, url, callback):
        """Another site's picture as this server keeps it. Any error means that there is no copy."""
        return self.api.request("GET", _copy(url), callback, raw=True, media=True)

    @property
    def searches_gifs(self):
        """Whether the server is asked for the GIF search: it asks Giphy, so that this computer need not.

        Also while it has not said yet. Its answer to the search tells it then.
        """
        return self._gif_search is not False and not self._preview and bool(self.api.token)

    def forget_gifs(self):
        """It does not (any more), until it says so."""
        self._gif_search = False

    def gifs(self, kind, params, callback):
        """A page of a GIF search, or a preview of what it found, by way of the server."""
        return self.api.request(
            "GET", BASE + _query("/gifs/" + kind, **params), callback, raw=True, media=True
        )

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
            self._player.clip(str(row.get("title") or "Clip"), _query("/clips/video", id=ident), row)

    @Slot(str, result="QVariantMap")
    def audience(self, handle):
        """Who is watching the stream with this handle, for what stands beside it."""
        row = next((s for s in self.streams if handle and s.get("handle") == handle), {})
        return audience(row, self.api.my_id)

    @property
    def downloading(self):
        return bool(self._downloads)

    @Property("QVariantMap", notify=downloadsChanged)
    def clipDownloads(self):
        return {key: task.percent for key, task in self._downloads.items()}

    @Property("QVariantMap", notify=downloadsChanged)
    def downloadResults(self):
        return dict(self._download_results)

    def _trim_downloads(self):
        owner = self._account() if self._account else None
        if owner and not owner.closed and not owner.active and not self.downloading:
            owner.client._schedule_trim()

    def _download_result(self, ident, message):
        self._download_results[ident] = message
        self.downloadsChanged.emit()
        owner = self._account() if self._account else None
        if not self._account or (owner and owner.active and not owner.closed):
            self.notice.emit(message)
        elif owner and not owner.closed:
            # The parked panel may be trimmed as soon as the last transfer
            # ends. Restore only its own results after reloading allowed clips.
            self._parked_results[ident] = message
            self._trim_downloads()

    def _next_ticket(self):
        # The server retains one unspent ticket per user. Serialize that
        # exchange only, so already authorized transfers can run concurrently.
        if any(task.stage in ("ticket", "redeem") for task in self._downloads.values()):
            return
        for task in self._downloads.values():
            if task.stage == "queued":
                task.start()
                return

    @Slot(str)
    def cancelDownload(self, ident):
        task = self._downloads.get(ident)
        # A complete file is on its way to its place and says so in a moment.
        if task and task.stage != "saving":
            task.finish("Download cancelled.")

    def _downloadable(self, ident):
        owner = self._account() if self._account else None
        if (
            self._preview
            or not self.enabled
            or self.access != "linked"
            or not SHARE_ID.fullmatch(ident)
            or ident in self._downloads
            or (self._account and (not owner or owner.closed or not owner.active))
        ):
            return False
        row = next((c for c in self._clips if c.get("id") == ident), None)
        if self._player.active and self._player.clipInfo.get("id") == ident:
            row = self._player.clipInfo
        return bool(row) and row.get("canDownload") is True

    @Slot(str, bool)
    def saveClip(self, ident, automatic):
        """One remote action on TV, into Downloads. Otherwise the person chooses a place."""
        if not self._downloadable(ident):
            return
        name = f"clip-{ident}.mp4"
        if automatic:
            try:
                return self._download(ident, desktop_files.keep(name), "Clip saved to Downloads.")
            except ValueError:
                pass  # Not a TV session, or no usable Downloads folder.

        def chosen(saving, error):
            if error:
                self._download_result(ident, error)
            if saving is None:
                return
            if not self._downloadable(ident):
                saving.cancel()
            elif not saving.name.lower().endswith(".mp4"):
                saving.cancel()
                self._download_result(ident, "Choose a filename that ends in .mp4.")
            else:
                self._download(ident, saving, "Clip saved.")

        desktop_files.save("clip", name, chosen)

    def _download(self, ident, saving, message):
        self._downloads[ident] = _ClipDownload(self, ident, saving, message)
        self._download_results.pop(ident, None)
        self._parked_results.pop(ident, None)
        self.downloadsChanged.emit()
        self._next_ticket()

    def _picture(self, path, profile=False, look=False):
        allowed = self.bannersAvailable if profile else self.enabled
        if not path or not allowed or self._preview:
            return ""
        key = path
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        if key not in self._pending:
            self._pending.add(key)
            options, limits = {}, (KINDS,)
            if look:
                limits = ("webp", "gif", "jpeg"), 640
            elif path.startswith(AVIF_ROUTES) and self.avifTest and avif_ready():
                options = {"headers": {"Accept": "image/avif,image/webp,image/*"}}
                limits = ((*KINDS, "avif"),)

            def loaded(data, error, *_):
                self._pending.discard(key)
                self._cache[key] = "" if error else _image(data, *limits)
                while len(self._cache) > 60 or sum(len(s) for s in self._cache.values()) > 32 * 1024**2:
                    old = self._cache.popitem(last=False)[0]
                    self._forget_picture(old)
                if profile:
                    self._notify()
                else:
                    self.imagesChanged.emit()

            self._request("GET", path, loaded, raw=True, media=True, **options)
        return ""

    def show_pictures(self, provider):
        """Interface pictures come from here once another process has decoded them."""
        self._gallery = provider
        provider.ready.connect(self._decoded)
        provider.missing.connect(self._undecoded)
        self._emblem.show_pictures(provider)

    def _picture_key(self, path=""):
        # Servers share the provider, and two of them can use the same path.
        return f"panel:{self._share_owner}:{path}"

    def _forget_picture(self, path):
        if self._gallery:
            self._gallery.drop(self._picture_key(path))

    def _decoded(self, key, _):
        if key.startswith(self._picture_key()):
            self._notify()
            self.imagesChanged.emit()

    def _undecoded(self, key):
        """What arrived is no picture: as good as one that didn't."""
        path = key.removeprefix(self._picture_key())
        if path != key and path in self._cache:
            self._cache[path] = ""
            self.imagesChanged.emit()

    @Slot()
    def retryPictures(self):
        self._retry_pictures()

    def _retry_pictures(self):
        """Ask again for pictures that failed. Only when somebody opens a page, or it would never stop."""
        failed = [path for path, src in self._cache.items() if not src]
        for path in failed:
            del self._cache[path]
        if failed:
            self.imagesChanged.emit()

    def _shown(self, path, still=False, box=PANEL_BOX, **kind):
        src = self._picture(path, **kind)
        if not src or not self._gallery:
            return ""
        return self._gallery.register(self._picture_key(path), src, box, "panel", still)

    @Slot(str, str, result=str)
    def titlePicture(self, ref, size):
        """A picture of a movie, show or game that somebody looked up for a plan: its backdrop or its cover."""
        if not IDENT.fullmatch(ref) or size not in TITLE_BOXES:
            return ""
        return self._shown(_query("/media/image", ref=ref, size=size), still=True, box=TITLE_BOXES[size])

    @Slot(str, str, result=str)
    def preview(self, kind, key):
        if kind == "clip":
            row = next((c for c in self._clips if c.get("id") == key), {})
            return self.clip_picture(key, row.get("thumb"))
        elif kind == "stream":
            row = next((s for s in self.streams if s.get("handle") == key), {})
            for prop, route in (
                ("previewVersion", "/twitch/preview"),
                ("stillVersion", "/stills"),
                ("thumbnailVersion", "/channel/thumbnail"),
                ("pictureVersion", "/channel/picture"),
            ):
                if row.get(prop):
                    return self._shown(_query(route, handle=key, v=row[prop]), still=True)
        elif kind == "live":
            return self._shown(self._live_picture(key), still=True)
        return ""

    @Slot(str, result=str)
    def livePicture(self, handle):
        """What to expect of preview("live", handle): "due" or there, "failed", or nothing at all."""
        path = self._live_picture(handle) if self.enabled and not self._preview else ""
        return "" if not path else "failed" if self._cache.get(path) == "" else "due"

    def _live_picture(self, handle):
        """Where a stream's own picture is, taken while it runs. A channel that never ends has a fixed one."""
        row = next((s for s in self.streams if handle and s.get("handle") == handle), {})
        prop, route = (
            ("thumbnailVersion", "/channel/thumbnail")
            if row.get("alwaysOn")
            else ("previewVersion", "/twitch/preview")
            if row.get("source") == "twitch"
            else ("stillVersion", "/stills")
        )
        return _query(route, handle=handle, v=row[prop]) if row.get(prop) else ""

    def _banner_row(self):
        row = _map(_map(self._banners.get("people")).get(self._profile))
        return row if re.fullmatch("[0-9a-f]{16}", str(row.get("v", ""))) else {}

    def _banner_path(self):
        row = self._banner_row()
        return _query("/banner", user=self._profile, v=row["v"]) if row else ""

    def _banner(self):
        return self._picture(self._banner_path(), profile=True)

    @Slot(str)
    def profile(self, uid):
        if not uid or not (self._preview or self.bannersAvailable):
            return
        if uid != self._profile:
            self._banner_editor.cancel()
            self._row_editor.cancel()
            self._rank = {}
            self._look_error = ""
            self.lookChanged.emit()
        self._profile = uid
        self._seen = {}
        self._retry_pictures()
        self._read_rank()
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
        self._rank = {}
        self._refresh_profile_awards()

    def _profile_fan(self, uid):
        if uid == self._profile and self.enabled and self._boards.get("fansOn") is True:
            return next((f for f in _rows(self._boards.get("fans")) if f.get("streamerId") == uid), {})
        return {}

    def _refresh_profile_awards(self):
        # A presence change must not rebuild delegates under the remote's focus.
        awards = []
        uid = self._profile
        if uid and self.enabled:
            board = _map(_map(self._boards.get("people")).get(uid))
            record = _map(_map(self._snapshot.get("people")).get(uid))
            awards = profile_awards(board.get("rows"), record.get("awards"), self._profile_fan(uid))
        if self._profile_awards != awards:
            self._profile_awards = awards
            self.profileAwardsChanged.emit()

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

    @Property(bool, notify=changed)
    def accountsOffered(self):
        """Whether this server has any service that people connect an account of."""
        return (
            self.enabled
            and not self._preview
            and any(_map(self._accounts.get(name)).get("on") is True for name in SERVICES)
        )

    def steam_of(self, uid):
        """What Steam says of somebody right now, while the server has it on and hears from it."""
        return self._connected(_map(_map(self._accounts.get("people")).get(uid)), "steam")

    def _connected(self, account, service):
        """What is known of somebody's account at a service, while the server has that one on."""
        return _map(account.get(service)) if _map(self._accounts.get(service)).get("on") is True else {}

    def _links(self, account):
        """The services somebody connected. A Matty Plugin before 4.14.0 doesn't say who connected Twitch."""
        links = []
        steam = self._connected(account, "steam")
        name, url = str(steam.get("name") or "").strip(), str(steam.get("url") or "")
        if not re.fullmatch(r"https://steamcommunity\.com/profiles/[0-9]{17}", url):
            url = ""
        if name or url:
            # Offline, private and not known read the same, so nothing is said of them.
            state = "game" if steam.get("inGame") is True else steam.get("state")
            links.append(
                dict(
                    service="steam",
                    name=name,
                    state=state if state in ("game", "online", "busy", "away") else "",
                    url=url,
                )
            )
        twitch = self._connected(account, "twitch")
        login = str(twitch.get("login") or "")
        if re.fullmatch("[a-z0-9_]{1,25}", login):
            name = str(twitch.get("name") or "").strip() or login
            links.append(dict(service="twitch", name=name, state="", url="https://www.twitch.tv/" + login))
        name = str(self._connected(account, "hytale").get("name") or "").strip()
        if name:
            links.append(dict(service="hytale", name=name, state="", url=""))
        return links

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
        steam = self._connected(account, "steam")
        in_game = steam.get("inGame") is True
        fan = self._profile_fan(uid)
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
            "steamGame": (str(steam.get("game") or "").strip() or "In a game") if in_game else "",
            "links": self._links(account),
            "awards": [str(x["label"]) for x in _rows(record.get("awards")) if x.get("label")],
            "badges": beside(record.get("awards")) if self.enabled else [],
            "rows": _rows(_map(_map(self._boards.get("people")).get(uid)).get("rows")),
            "fan": str(fan.get("fan") or ""),
            "fanHours": fan.get("hours", 0),
            "banner": self._shown(self._banner_path(), profile=True) if banner else "",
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
            path = _query("/banner", user=self._profile, v=row["v"])
            self._cache.pop(path, None)
            self._forget_picture(path)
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
