"""Qt application model. Only an explicit sign-in or a saved opt-in starts a session."""

import html
import re
import secrets
import time
import weakref
from functools import partial
from pathlib import Path
from threading import Event
from urllib.parse import quote, unquote, urlsplit

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtNetwork import QHttpMultiPart, QHttpPart

from . import conversations as conv
from . import freetube, opentubex, reactions, server_json, spotify, unreads, vacuumtube
from .accounts import Account, decoded, duplicate
from .categories import CategoryEditor
from .composer import POST_PATH, TAG_NAME
from .config import (
    DEFAULTS,
    NEWER,
    PERSONAL,
    normalize,
    read,
    valid_qube_target,
    validate,
    youtube_app,
)
from .desktop import bigscreen_mode
from .emoji import EMOJI, PICKABLE
from .files import desktop_files
from .formatting import (
    BROADCASTS,
    decorate,
    decorate_people,
    display,
    inline_markdown,
    is_link,
    message_links,
    plain_row,
    words,
)
from .media import filename
from .media_privacy import recording_type
from .network import valid_token
from .outbox import Outbox
from .paste import (
    LIMIT_MESSAGE,
    MAX_FILES,
    WORKER_THRESHOLD,
    Attachment,
    Unnamed,
    prepare,
    reviewed,
)
from .picture_encoding import avif_ready
from .plugin import looks_like_token
from .preload import LoadAhead, merge_changes, watermark
from .qubes import QubeOpener
from .quotes import Quotes, excerpt, said, split
from .reading import ReadingPosition, counts_for, system_notice
from .recent import RecentPages
from .sample import sample
from .session_access import portal_links
from .storage import PAGE, History
from .stream_chat import StreamChat
from .system_wide import Dismissals, colors
from .timeline import TimelineModel
from .upload_limits import LARGE_FILE, MAX_UPLOAD, effective_limit, over_limit, server_limit
from .upload_preparation import prepare_upload
from .upload_previews import UploadPreviews
from .wallet import Wallet

API = "/api/v4"
MAP = "QVariantMap"
LIST = "QVariantList"
# The apps that Matty can open links in, in the order in which it takes them by itself.
PLAYERS = {"VacuumTube": vacuumtube, "OpenTubeX": opentubex, "FreeTube": freetube, "Spotify": spotify}
PRESENCE = ("online", "away", "dnd", "offline")
THREAD_FIELDS = ("id", "root_id", "channel_id", "user_id", "create_at", "update_at", "message")
# What stands above a reply when it is not known what it answers.
NOT_FOUND = {"replyWriter": "", "replyWords": "", "quotedPost": "", "ownWords": None}


def prop(key, t, signal):
    return Property(t, lambda self: getattr(self, "_" + key), notify=signal)


def clock():
    return int(time.time() * 1000)


def postlist(doc):
    posts = doc.get("posts") or {}
    return [posts[k] for k in doc.get("order") or posts if k in posts and not posts[k].get("delete_at")]


def _short(name):
    """One part of a notification's title. Plasma shows three lines of it, and all parts should fit."""
    name = " ".join(str(name).split())
    return name if len(name) <= 40 else name[:39] + "…"


class Client(QObject):
    changed = Signal()
    prefs = Signal()
    playersChanged = Signal()
    userData = Signal()
    navigation = Signal()
    timeline = Signal()
    roster = Signal()
    emojiChanged = Signal()
    favoriteChanged = Signal()
    resultsChanged = Signal()
    finderFinished = Signal(str)
    feedback = Signal(str)
    choosingChanged = Signal()
    choosing = Property(bool, lambda self: desktop_files.dialogs > 0, notify=choosingChanged)
    attachmentsChosen = Signal()
    settingsImported = Signal()
    focusComposer = Signal(str)
    tvKeyboard = Signal(QObject)
    posted = Signal()
    draftRestored = Signal(str)
    newPost = Signal(bool)
    accountChanged = Signal()
    unreadChanged = Signal()
    unreadArrived = Signal(str, bool)  # Its row, and whether the new message mentions the reader.
    incoming = Signal(bool)  # A new message in any server. True for a mention or a direct message.
    panelChanged = Signal()
    playbackChanged = Signal()
    boardChanged = Signal()  # A soundboard of any signed-in server.
    channelLost = Signal(str, str)
    mediaRemoved = Signal(str, str, str)
    pluginVideoRequested = Signal()
    serverNotification = Signal(str, str, str, str, str, str, str, float)
    accountEnded = Signal(str)
    credentialsCleared = Signal(str)
    twitch = Property(QObject, lambda s: s._twitch, constant=True)
    dismissAlert = Signal(str, str)
    notify = Signal(str, str, str)
    notification = Signal(str, str, str, str, str, str, float)
    linkRequest = Signal(str)
    # The same for a link and the app that was picked for it.
    linkChoice = Signal(str, str)
    searchHashtag = Signal(str)
    showProfile = Signal(dict, bool)  # Somebody, and whether their name stood in the chat of a stream.
    showPanel = Signal(str, str)
    openChat = Signal()
    directAnswered = Signal(bool)  # Whether the conversation that direct() was asked for opens now.
    startupFallback = Signal()
    focusPost = Signal(str)
    sessionEnded = Signal()
    systemWideChanged = Signal()
    fileReady = Signal(str, str)

    @Property(LIST, notify=accountChanged)
    def accounts(self):
        return [account.summary() for account in self._accounts.values() if not account.closed]

    @Property(int, notify=accountChanged)
    def alertCount(self):
        return sum(account.alert_count() for account in self._accounts.values() if not account.active)

    @Property(LIST, notify=unreadChanged)
    def unreadRows(self):
        return self._unread_rows

    @Property(int, notify=unreadChanged)
    def unreadMentions(self):
        return sum(row["mentions"] for row in self._unread_rows)

    def _refresh_unread(self):
        pending, self._pending_unread = self._pending_unread, {}
        rows = unreads.rows(self)
        if rows != self._unread_rows:
            self._unread_rows = rows
            self.unreadChanged.emit()
        arrived = [row["id"] for row in rows if row["id"] in pending]
        if arrived and self._settings["notifications"]:
            # What mentions the reader goes first. The rows also count earlier mentions.
            key = min(arrived, key=lambda key: not pending[key])
            self.unreadArrived.emit(key, pending[key])

    @Slot(str)
    def openUnread(self, key):
        # Resolve against live memberships, not a row number or a route supplied by QML.
        for row, (account, team, channel, root) in unreads.conversations(self):
            if key == row["id"]:
                if account:
                    self._activate(account, (team, channel, root))
                else:
                    self._open(channel)
                return
        self.feedback.emit("This conversation is no longer unread.")

    servers = prop("servers", LIST, prefs)
    settings = prop("settings", MAP, prefs)
    defaultServer = prop("defaultServer", str, prefs)
    bigscreen = prop("bigscreen", bool, prefs)
    template = prop("template", bool, prefs)
    isDemo = prop("demo", bool, changed)
    signedIn = prop("signedIn", bool, changed)
    busy = prop("busy", bool, changed)
    restoring = prop("restoring", bool, changed)
    retrying = prop("retrying", bool, changed)
    composerBusy = prop("sending", bool, changed)

    @Property(bool, notify=changed)
    def sending(self):
        return self._sending or any(
            not item.error for item in self.outbox.rows(self._channelId, self._rootId)
        )

    online = prop("online", bool, changed)
    error = prop("error", str, changed)
    site = prop("site", str, changed)
    me = prop("me", MAP, userData)
    myId = prop("myId", str, userData)
    teams = prop("teams", LIST, navigation)
    teamId = prop("teamId", str, navigation)
    channels = prop("channels", LIST, navigation)
    channelInfo = prop("channelInfo", MAP, navigation)
    channelBusy = prop("channelBusy", bool, navigation)
    categoryEditor = Property(QObject, lambda self: self._categoryEditor, constant=True)

    @Property(LIST, notify=navigation)
    def sidebarRows(self):
        return conv.grouped_channels(
            self._channels, self._categories, self._folds.get(self._teamId, {}), self._channelId
        )

    @Property(LIST, notify=navigation)
    def directRows(self):
        return conv.direct_rows(self._channels, self._categories)

    @Property(int, notify=navigation)
    def directCount(self):
        return sum(
            max(c.get("mentions", 0), int(c["type"] == "D" and bool(c.get("unread"))))
            for c in self._channels
            if conv.is_direct(c) and not c.get("muted")
        )

    @Property(int, notify=navigation)
    def channelMentions(self):
        return sum(conv.number(c.get("mentions")) for c in self._channels if not conv.is_direct(c))

    @Property(bool, notify=navigation)
    def unreadChannels(self):
        return any(c.get("unread") and not c.get("muted") and not conv.is_direct(c) for c in self._channels)

    channelId = prop("channelId", str, navigation)
    channel = prop("channel", MAP, navigation)
    members = prop("members", LIST, roster)
    posts = prop("posts", LIST, timeline)
    historyStart = prop("reached_start", bool, changed)
    timelineModel = Property(QObject, lambda self: self._timelineModel, constant=True)
    streamChat = Property(QObject, lambda self: self._stream_chat, constant=True)
    typing = prop("typing", str, changed)
    rootId = prop("rootId", str, navigation)
    following = prop("following", bool, navigation)
    attachments = prop("attachments", LIST, changed)
    results = prop("results", LIST, resultsChanged)
    searching = prop("searching", bool, resultsChanged)
    searchError = prop("searchError", str, resultsChanged)
    emoji = prop("emoji", LIST, emojiChanged)

    @Slot(result=LIST)
    def emojiRows(self):
        return self._emoji

    @Slot(result=LIST)
    def serverEmojiRows(self):
        return [{"name": name, "id": ident} for name, ident in self._custom.items()]

    @Slot(result=LIST)
    def recentEmoji(self):
        return self._recent_emoji

    @Slot(str)
    def noteEmoji(self, name):
        if name and any(name == entry["name"] for entry in self._emoji):
            self._recent_emoji[:] = [name, *(n for n in self._recent_emoji if n != name)][:24]

    def _reaction_account(self):
        if self._signedIn and self._myId and self._site and not self._template:
            return reactions.account_key(self._site, self._myId)
        return ""

    @Property(MAP, notify=favoriteChanged)
    def favoriteReaction(self):
        # A server can rename an emoji or reuse its name for another image.
        # Only the saved ID in this account can resolve the user's choice.
        ident = (
            self._demo_favorite
            if self._demo
            else self.config.account_favorites.get(self._reaction_account())
        )
        if ident:
            name = next((name for name, value in self._custom.items() if value == ident), "")
            return dict(name=name, image=ident if name else "", symbol="", missing=not name)
        name = self._settings["doubleTapReaction"]
        return dict(name=name, image="", symbol=EMOJI.get(name, ""), missing=False)

    @Slot(str, str)
    def chooseFavorite(self, name, ident):
        if not ident:
            self.setting("doubleTapReaction", name)
            return
        key = self._reaction_account()
        if not key or self._custom.get(name) != ident or not re.fullmatch("[a-zA-Z0-9]{1,128}", ident):
            return
        if self._demo:
            self._demo_favorite = ident
        else:
            self.config.account_favorites[key] = ident
        self._save()

    @Slot(str)
    def quickReact(self, pid):
        if not self._signedIn or pid not in self.raw:
            return
        choice = self.favoriteReaction
        if choice["missing"]:
            self.feedback.emit("Favorite server emoji unavailable. Choose a reaction in Settings → Chat.")
        elif choice["name"]:
            self.react(pid, choice["name"])

    @Slot(result=LIST)
    def quickReactions(self):
        return self.reactionDefaults(True)

    @Slot(bool, result=LIST)
    def reactionDefaults(self, scoped):
        defaults = self._settings["quickReactions"]
        pins = []
        favorite = self._settings["doubleTapReaction"]
        if scoped and (key := self._reaction_account()):
            pins = self._demo_pins if self._demo else self.config.account_reactions.get(key, [])
            favorite = self.favoriteReaction["name"] or favorite
        return reactions.choices(
            defaults if scoped else [],
            pins if scoped else defaults,
            favorite,
            self._recent_emoji if scoped else [],
            self._custom if scoped else {},
        )

    @Slot(bool, int, str)
    def pinReaction(self, scoped, index, name):
        if not 0 <= index < reactions.COUNT:
            return
        if not scoped:
            if not name or name in EMOJI:
                updated = reactions.update_pins(self._settings["quickReactions"], index, name)
                self.setting("quickReactions", updated)
            return
        key = self._reaction_account()
        if not key:
            return
        current = self._demo_pins if self._demo else self.config.account_reactions.get(key, [])
        if name in self._custom:
            name = "@" + self._custom[name]
        elif name and name not in EMOJI:
            return
        updated = reactions.update_pins(current, index, name)
        if not reactions.valid_pins(updated, account=True):
            return
        if self._demo:
            self._demo_pins = updated
        elif updated:
            self.config.account_reactions[key] = updated
        else:
            self.config.account_reactions.pop(key, None)
        if not self._demo:
            try:
                self.config.save()
            except (OSError, ValueError) as exc:
                self.feedback.emit(str(exc))

    @Slot(result=LIST)
    def memberRows(self):
        return self._members

    @Slot(str, str, result=LIST)
    def completions(self, trigger, prefix):
        source = {"@": self._members, "~": self._channels, ":": self._emoji}.get(trigger, [])
        prefix = prefix.casefold()
        items = []
        for item in source:
            if trigger == "~" and conv.is_direct(item):
                continue
            name = item.get("username") if trigger == "@" else item.get("name")
            if name and prefix in name.casefold():
                items.append(dict(name=name, symbol=item.get("symbol", "")))
                if len(items) == 6:
                    break
        return items

    def isName(self, word, more=()):
        """Whether a word after @ is a whole name, perhaps with the end of a sentence behind it.

        It is somebody's user name or stands for everybody. More are user names that nobody here
        knows otherwise. Not everybody is in the list.
        """
        whole = {word.casefold(), word.casefold().rstrip(".-_")} - {""}
        if any("@" + name in BROADCASTS for name in whole):
            return True
        people = (user.get("username") for users in (self._members, self.users.values()) for user in users)
        return bool(whole) and any((name or "").casefold() in whole for name in (*more, *people))

    @Slot(str, str, result=LIST)
    def matches(self, trigger, prefix):
        """Like completions, for the list above the chat bar of the desktop: by both names, the best first.

        Enter takes a row that has "pick". Who wrote a whole name already wants to send.
        """
        prefix = prefix.casefold()
        found = [[], [], []]
        for item in {"@": self._members, "~": self._channels, ":": self._emoji}.get(trigger, []):
            if trigger == "@":
                name, title, more = item.get("username"), display(item), {"user": item}
            elif trigger == "~" and not conv.is_direct(item):
                name, title = item.get("name"), item.get("display_name")
                more = {"locked": item.get("type") == "P"}
            elif trigger == ":":
                name = title = item.get("name")
                more = {"picture": item["id"]} if item.get("id") else {"symbol": item.get("symbol", "")}
            else:
                continue
            if not name:
                continue
            title = title or name
            words = title.casefold()
            if name.casefold().startswith(prefix):
                place = 0
            elif words.startswith(prefix) or " " + prefix in words:
                place = 1
            elif prefix in name.casefold() or prefix in words:
                place = 2
            else:
                continue
            found[place].append({"name": name, "title": title, **more})
        # The whole name of somebody comes before the longer name of somebody else.
        found[0].sort(key=lambda row: row["name"].casefold() != prefix)
        likely = found[0] + found[1]
        if trigger == "@" and likely:
            likely[0]["pick"] = not self.isName(prefix)
        rows = (likely + found[2])[:40]
        for row in rows:
            # With a line break in it a nickname would push the user name out of its row.
            row["title"] = server_json.line(row["title"], 128, " ") or row["name"]
        return rows

    # For the server's AVIF test. See _avif_photos.
    avifReady = Property(bool, lambda self: avif_ready(), constant=True)
    avifResult = prop("avifResult", str, prefs)
    canGif = prop("canGif", bool, prefs)
    imageProxyEnabled = prop("imageProxyEnabled", bool, prefs)
    loading = prop("loading", bool, changed)
    systemWide = prop("systemWide", MAP, systemWideChanged)

    def __init__(self, config, api, plugin, voice, extras, mode=""):
        super().__init__()
        self.config, self.api, self.plugin, self.voice, self.extras = config, api, plugin, voice, extras
        self.mode = mode
        self._template = config.template
        self._player_status = dict.fromkeys(PLAYERS, "")
        self._error = config.warning
        self._avifResult = ""
        self.window = None
        self.sso = None
        self._accounts = {}
        self._unread_rows, self._pending_unread = [], {}
        self._unread_timer = QTimer(self, singleShot=True, interval=0)
        self._unread_timer.timeout.connect(self._refresh_unread)
        self.navigation.connect(self._unread_timer.start)
        self.accountChanged.connect(self._unread_timer.start)
        self.prefs.connect(self._unread_timer.start)
        self._active = None
        self._systemWide = {}
        self._dismissals = Dismissals(config)
        self._idle_plugin, self._idle_voice = plugin, voice
        self.pictures = None
        self._playing = self.routing = None
        self._returning_to_panel = False
        self._trim = QTimer(self, singleShot=True, interval=0)
        self._trim.timeout.connect(self._trim_panels)
        self.navigation.connect(self._panel_context)
        self.prefs.connect(self.favoriteChanged)
        self.userData.connect(self.favoriteChanged)
        self.emojiChanged.connect(self.favoriteChanged)
        self._return_site = self._startup = ""
        self._startup_grace = QTimer(self, singleShot=True, interval=2000)
        self._startup_grace.timeout.connect(self._startup_ready)
        self._closing = set()
        # The channels with a notification in the last second, each with the message that waits for the next.
        self._passing = {}
        self._quitting = False
        self._ahead = LoadAhead(self)
        self._upload_previews = UploadPreviews(self)
        self._names_timer = QTimer(self, singleShot=True, interval=1500)
        self._names_timer.timeout.connect(self._save_names)
        self.sessionEnded.connect(self._names_timer.stop)
        # Adding several people to a channel brings an event for each. One read answers them all.
        self._memberships = QTimer(self, singleShot=True, interval=500)
        self._memberships.timeout.connect(self._read_memberships)
        self.sessionEnded.connect(self._memberships.stop)
        self.sessionEnded.connect(desktop_files.dismiss)
        desktop_files.watcher = weakref.WeakMethod(self._dialogs_changed)
        self._catchup = QTimer(self, singleShot=True)
        self._catchup.timeout.connect(self._retry_catchup)
        self.sessionEnded.connect(self._catchup.stop)
        self.restoreTimer = QTimer(self, singleShot=True)
        self.restoreTimer.timeout.connect(self.retryNow)
        from .twitch import Twitch

        self._timelineModel = TimelineModel(self)
        self._categoryEditor = CategoryEditor(self)
        self._reset()
        self._twitch = Twitch(self)
        self._stream_chat = StreamChat(self)
        self._preferences()
        # The workspace transport is REST-only. Each Account owns its socket.
        api.expired.connect(self._expired)
        if hasattr(api, "appRefused"):
            api.appRefused.connect(self._workspace_refusal)
        extras.postUpdated.connect(self.updatePost)
        extras.pluginInstalling.connect(self._before_plugin_install)
        extras.pluginInstalled.connect(self._plugin_restart)
        self.typingTimer = QTimer(self, singleShot=True, interval=5000)
        self.typingTimer.timeout.connect(self._clear_typing)
        self.refreshTimer = QTimer(self, interval=45000)
        self.refreshTimer.timeout.connect(self._sync)
        self.refreshTimer.timeout.connect(self._presence)

    @Slot(str, result=str)
    def accountName(self, site):
        account = self._accounts.get(site)
        if not account:
            return site
        label = account.name
        if any(other is not account and other.name == label for other in self._accounts.values()):
            return site
        return label

    @Property(QObject, notify=playbackChanged)
    def playback(self):
        return self._playing.plugin.player if self._playing else self.plugin.player

    @Property(str, notify=playbackChanged)
    def playbackSite(self):
        return self._playing.site if self._playing else ""

    @Property(str, notify=playbackChanged)
    def playbackName(self):
        return self.accountName(self.playbackSite)

    def _player_changed(self):
        player = self.sender()
        if player is None:
            return
        if player.active:
            owner = next(
                (a for a in self._accounts.values() if a.plugin and a.plugin.player is player), None
            )
            if not owner or self._playing is owner:
                return
            # Replacing a clip/stream is an explicit user action. A workspace
            # change never enters this branch, even for identical stream IDs.
            previous, self._playing = self._playing, owner
            if previous:
                previous.plugin.player.stop()
        elif self._playing and self._playing.plugin.player is player:
            self._playing = None
        else:
            return
        self.playbackChanged.emit()
        self._schedule_trim()

    def _panel_context(self):
        if self._active:
            self._active.api.team_id = self._teamId
            self._active.api.channel_id = self._channelId

    def _schedule_trim(self):
        if not self._trim.isActive():
            self._trim.start()

    def _trim_panels(self):
        # Defer cleanup until the call/player has finished emitting changes.
        voice_site = self.routing.callSite if self.routing else ""
        for account in list(self._accounts.values()):
            if not account.panel_running:
                continue
            account.plugin.in_call = (
                account.voice.active or account.site == voice_site or self._twitch.owns(account.plugin)
            )
            if (
                not account.active
                and account is not self._playing
                and not account.plugin.in_call
                and not account.plugin.downloading
                # The keys of its sounds work whenever the reader is in voice there, also after a break.
                and not account.plugin.soundboard.awaited
                # Their browser has a sign-in for it, or the server its answer, and what came of it is said here.
                and not account.plugin.linkedAccounts.awaited
            ):
                account.stop_panel()

    def panels(self):
        """Every server's plugin that was opened, and whether it is the one on screen."""
        return [(a.plugin, a.active) for a in self._accounts.values() if a.plugin and not a.closed]

    def show_pictures(self, provider):
        """Every server has a panel of its own. Each one, also a later one, shows pictures from here."""
        self.pictures = provider
        for plugin in (self._idle_plugin, *(a.plugin for a in self._accounts.values() if a.plugin)):
            plugin.show_pictures(provider)

    def _set_panel(self, account):
        if account:
            account.prepare_panel()
            self.plugin, self.voice = account.plugin, account.voice
        else:
            self.plugin, self.voice = self._idle_plugin, self._idle_voice
        self.extras.watch_plugin(account.plugin if account else None)
        self.panelChanged.emit()
        self.playbackChanged.emit()

    @Slot(str)
    def _workspace_refusal(self, code):
        # Admin requests use the workspace transport. Only the matching
        # active account can consume its refusal.
        owner = self._active
        if (
            owner
            and not owner.closed
            and owner.site == self.api.base
            and self.api.token
            and owner.api.token == self.api.token
        ):
            owner.api.appRefused.emit(code)

    def _before_plugin_install(self):
        self.voice.leave()

    @Slot()
    def returnToPlayback(self):
        if self._playing:
            self._return_to_panel(self._playing, 0 if self.playback.live else 1)

    @Slot(str)
    def returnToCall(self, site):
        account = self._accounts.get(site)
        if account and self.routing and self.routing.callSite == site:
            self._return_to_panel(account, 3)

    def _return_to_panel(self, account, section):
        if not account.active:
            self._activate(account)
        if account.active:
            if not self._channelId:
                self._returning_to_panel = True
            self.plugin.selectSection(section)
            self.showPanel.emit("", "")

    def _end_restore(self):
        self.restoreTimer.stop()
        self._restoring = self._retrying = False
        self._restore_uid = ""
        self._restore_delay = 2

    def _reset(self):
        self._server_file_limit = None
        self._paste = None
        self._end_restore()
        self._demo = self._signedIn = self._busy = self._sending = self._online = self._searching = (
            self._loading
        ) = False
        self._site = self._myId = self._teamId = self._channelId = self._rootId = self._typing = ""
        self._following = False
        self._me, self._channel, self.users, self.raw, self.drafts, self._uploads = {}, {}, {}, {}, {}, {}
        self._teams, self._channels, self._members, self._results, self._posts, self._attachments = (
            [],
            [],
            [],
            [],
            [],
            [],
        )
        self._edit_seconds = None
        self._clock_offset = 0
        self._emoji = list(PICKABLE)
        self.outbox = Outbox()
        self._recent_emoji = []
        self._demo_pins = []
        self._demo_favorite = ""
        self.history = None
        self._forget_threads()
        self._cursor = 0
        self._retry_step = 0
        self.flagged = set()
        self._giphy = ""
        self._canGif = self._imageProxyEnabled = self.serverConfigured = False
        self._last_type = 0
        self._memberIds = []
        # Membership stays in this workspace's memory only. Reuse user
        # records so live presence changes are reflected on return.
        self._rosters = {}
        self._last_channel = {}
        self._categories, self._folds = [], {}
        self._categoryEditor.reset()
        self._channelInfo, self._channelBusy = {}, False
        self._team_fetch = self._member_fetch = 0
        self._count_revision = {}
        self._last_seen = {}
        self._unread_since = 0
        self._reading = ReadingPosition()
        self._last_alert = {}
        self._recent_events = {}
        self._destination = self._landing = None
        self._link_lookup = self._direct_wish = None
        self._focus_post = ""
        self._demoPosts = {}
        self._gen = 0
        self._timeline_revision = 0
        self._search = object()
        self._searchError = ""
        self._cached_session = False
        self._synced = False
        self.atEnd = True
        self.visibleChat = False
        self._pat = False
        self._requestedUsers = set()
        self._unnoted = set()  # Whose names are for the chat of a stream only.
        self._html = {}
        self._recent_pages = RecentPages()
        self._fresh_page = False
        self._page_request = None
        self._page_came = False
        self._has_previous = False
        self._custom = {}
        self._reached_start = False
        self._viewed = ""
        self._counts = {}

    def _preferences(self):
        self._servers = self.config.servers
        self._settings = self.config.settings
        self._defaultServer = self.config.default
        mode = self.mode or self._settings["mode"]
        self._bigscreen = bigscreen_mode(mode)
        self.api.allow_webrtc = self._settings["allowWebRTC"]
        self._idle_voice.sounds = self._settings["voiceSounds"]
        self._idle_plugin.player.set_normalization(self._settings["normalizeMedia"])
        # Importing defaults or disabling WebRTC must also affect parked accounts.
        for account in self._accounts.values():
            account.api.allow_webrtc = self.api.allow_webrtc
            if account.voice:
                account.voice.sounds = self._settings["voiceSounds"]
                account.plugin.player.set_normalization(self._settings["normalizeMedia"])
                if not self.api.allow_webrtc and account.voice.active:
                    account.voice.leave()
                if not self.api.allow_webrtc and account.plugin.player.live:
                    account.plugin.player.stop()
        self.voice.changed.emit()
        self.playbackChanged.emit()
        self._canGif = bool(self._giphy and self._settings["remoteGifs"])
        self.prefs.emit()
        self.accountChanged.emit()

    def _save(self):
        if self._demo:
            self._preferences()
            return
        try:
            self.config.save()
        except (ValueError, OSError) as exc:
            self.feedback.emit(str(exc))
        self._preferences()

    @Slot(str, result=bool)
    def validQubeTarget(self, value):
        return valid_qube_target(value)

    @Slot(str, "QVariant")
    def setting(self, key, value):
        private = key in PERSONAL
        if key not in self._settings or (private and self._template):
            return
        if (
            key == "startMinimized"
            and value
            and not (self._settings["remember"] and self._settings["autoConnect"])
        ):
            return
        try:
            validate({"settings": {key: value}}, private=private)
        except ValueError:
            return
        if key in ("remember", "autoConnect") and not value and self._restoring:
            self.cancel()
        if key in ("remember", "autoConnect") and not value:
            self.config.settings["startMinimized"] = False
            self._startup = ""
            for account in list(self._accounts.values()):
                if not account.user:
                    self._drop_account(account)
        if key in ("notifications", "previews") and not value:
            for account in self._accounts.values():
                for pid in list(account.alerts):
                    account.dismiss(pid)
        self.config.settings[key] = value
        if key in ("cache", "remember"):
            self._recent_pages.clear()
            self._fresh_page = False
        if key == "doubleTapReaction":
            if self._demo:
                self._demo_favorite = ""
            elif account_key := self._reaction_account():
                self.config.account_favorites.pop(account_key, None)
        if key == "disposableLinks" and not value:
            self.checkPlayers()
        if key == "youTubeApp":
            self.config.settings["useVacuumTube"] = value != "Browser"
        if key == "remember" and value:
            self.config.settings["autoConnect"] = True
        if key == "mode":
            self.mode = ""
        if key == "keepOutbox" and not value:
            self._disable_outbox()
        if key == "cache" and not value:
            self.config.settings.update(keepOutbox=False, preload=False)
            self._disable_history()
        if key == "remember" and not value:
            self.config.settings.update(autoConnect=False, cache=False, preload=False, keepOutbox=False)
            self._cached_session = False
            self._clear_login()
            self.history = None
            if not self._template and not self._demo:
                for site in self._history_sites():
                    self._forget_credentials(site)
        if key == "showThreadReplies":
            self._thread_layout_changed()
        if key == "showTyping" and not value:
            self.typingTimer.stop()
            self._clear_typing()
        if key == "linkPreviews" and self._channelId:
            self._render()
        self._save()
        if (
            key in ("remember", "autoConnect", "cache")
            and value
            and self._signedIn
            and not self._demo
            and self._settings["remember"]
        ):
            self._remember_session()
        if key == "remember" and not self._demo:
            self._dismissal(self._dismissals.save)
        if key == "remember" and value and not self._demo and not self._template:
            for account in list(self._accounts.values()):
                if not account.active and account.user:
                    self._save_wallet(account)
            self._persist_accounts()
        if key in ("cache", "keepOutbox") and value and not self._template:
            for account in self._accounts.values():
                self._restore_history(account)

    @Slot(str, str, str, result=str)
    @Slot(str, str, str, str, str, result=str)
    def saveServer(self, name, address, old, mumble=None, pin=""):
        try:
            url = normalize(address)
            entry = {"name": name.strip() or urlsplit(url).netloc, "url": url}
            if mumble is None:
                saved = next((s for s in self._servers if s["url"] == url), {})
                mumble, pin = saved.get("mumble", ""), saved.get("sha256", "")
            if mumble or pin:
                entry.update(mumble=mumble.strip(), sha256=pin.strip())
            servers = [s for s in self._servers if s["url"] not in (url, old)] + [entry]
            servers = validate({"servers": servers})["servers"]
            if old and old != url and not self._template:
                self._remove_site(old)
            self.config.servers = servers
            self.config.default = url
            self._save()
            self._fail("")
            return url
        except ValueError as exc:
            self._fail(str(exc))
            return ""

    @Slot(str, str, result=bool)
    def saveMumble(self, server, pin):
        current = next((s for s in self._servers if s["url"] == self._site), None)
        if current:
            try:
                entry = dict(current, mumble=server.strip(), sha256=pin.strip())
                clean = validate({"servers": [entry]})["servers"][0]
                self.config.servers = [clean if s is current else s for s in self._servers]
                self._save()
                return True
            except ValueError as exc:
                self.feedback.emit(str(exc))
        return False

    @Slot(str)
    def setDefault(self, url):
        if any(s["url"] == url for s in self._servers):
            self.config.default = url
            self._save()

    def _remove_site(self, url):
        if url in self._accounts:
            self._drop_account(self._accounts[url])
        prefix = reactions.site_key(url)
        for choices in (self.config.account_reactions, self.config.account_favorites):
            for key in list(choices):
                if key.startswith(prefix):
                    del choices[key]
        self.forget(url)

    @Slot(str)
    def removeServer(self, url):
        if not self._template:
            self._remove_site(url)
        self.config.servers = [s for s in self._servers if s["url"] != url]
        if self.config.default == url:
            self.config.default = next(iter(s["url"] for s in self.config.servers), "")
        self._save()

    @Slot()
    def exportSettings(self):
        def saving(saving, error):
            if saving is None:
                if error:
                    self.feedback.emit(error)
                return
            self._save_file(
                saving, self.config.public(), "Saved public server settings without credentials."
            )

        desktop_files.save("settings", "matty-settings.json", saving)

    def _save_file(self, saving, data, message):
        """Write a complete file to where the person chose to have it."""
        try:
            saving.write(data)
        except OSError:
            pass  # The helper then reports an incomplete file.
        saving.commit(lambda error: self.feedback.emit(error or message))

    @Slot()
    def importSettings(self):
        def chosen(picked, error):
            if error:
                self.feedback.emit(error)
            elif picked:
                self._import(picked[0])
                self.settingsImported.emit()

        desktop_files.choose("settings", chosen)

    def _import(self, file):
        try:
            data = read(file)
            # Imported profiles are defaults only. Keep live origins visible
            # and never use the imported list to initiate a connection.
            urls = {entry["url"] for entry in data["servers"]}
            data["servers"].extend(
                s for s in self._servers if s["url"] in self._accounts and s["url"] not in urls
            )
            previous_layout = self._collapsed_threads
            settings = data["settings"]
            if "useVacuumTube" in settings and len(settings) > len(DEFAULTS) / 2:
                # An export has all but a few, and leaves these out where they say nothing special.
                app = youtube_app(DEFAULTS, settings["useVacuumTube"])
                data["settings"] = {**{key: DEFAULTS[key] for key in NEWER}, "youTubeApp": app, **settings}
            self.config.load(data)
            self.config.settings["startMinimized"] = False
            if not self._template and not self._demo:
                if not (self.config.settings["remember"] and self.config.settings["autoConnect"]):
                    self._startup = ""
                    for account in list(self._accounts.values()):
                        if not account.user:
                            self._drop_account(account)
                if not self.config.settings["remember"]:
                    self.config.settings.update(
                        autoConnect=False, cache=False, preload=False, keepOutbox=False
                    )
                    for site in self._history_sites():
                        self._forget_credentials(site)
                self._dismissal(self._dismissals.save)
            if not (self.config.settings["remember"] and self.config.settings["cache"]):
                # The old server list is still available until _save refreshes it.
                self._disable_history()
            elif not self.config.settings["keepOutbox"]:
                self._disable_outbox()
            self._clear_login()
            if previous_layout != self._collapsed_threads:
                self._thread_layout_changed()
            self._save()
            if self._accounts:
                self._persist_accounts()
            self.feedback.emit("Settings imported.")
        except (OSError, ValueError) as e:
            self.feedback.emit(str(e))

    def _history_sites(self):
        return ({s["url"] for s in self._servers} | {self._site}) - {""}

    def _disable_outbox(self):
        for account in self._accounts.values():
            account.outbox.attach(None, None)
            for item in account.outbox.items.values():
                if item.waiting:
                    item.waiting = False
                    item.error = "Offline queue turned off. Retry manually."
        if self._active:
            self._render()
            self.changed.emit()
        if not self._template and not self._demo:
            for site in self._history_sites():
                try:
                    History.clear_outboxes(site)
                except OSError:
                    self.feedback.emit("Could not remove a saved outbox.")

    def _disable_history(self):
        self._disable_outbox()
        self.history = None
        for account in self._accounts.values():
            account.history = None
        if not self._template and not self._demo:
            for site in self._history_sites():
                self._wipe(site)

    def _wipe(self, site):
        if site == self._site:
            # Local logout precedes the server reply. Late media or post callbacks
            # must not recreate this directory while logout is still in flight.
            self.history = None
        try:
            History.wipe(site)
        except OSError:
            self.feedback.emit("Could not clear the encrypted history.")

    def _clear_login(self, site=None):
        if self._demo or self._template:
            return
        try:
            self.config.clear_login(site)
        except (OSError, UnicodeError):
            self.feedback.emit("Could not clear the startup account. Check your settings directory.")

    @Slot(str)
    def forget(self, site):
        if self._template or self._demo or not site:
            return
        if site == self._site and self._restoring:
            self.cancel()
        account = self._accounts.get(site)
        if account and not account.user:
            self._drop_account(account)
        self._forget_credentials(site)
        self._dismissal(self._dismissals.forget, site)
        self._show_system_wide()

    def _forget_credentials(self, site):
        self.credentialsCleared.emit(site)
        account = self._accounts.get(site)
        if account:
            if account.active:
                self._cached_session = False
            account.outbox.attach(None, None)
            account.cached = False
            account.key = account.history = None
        self._clear_login(site)
        self._wipe(site)
        try:
            Wallet().forget(site)
        except Exception:
            self.feedback.emit("Could not confirm removal of the session in the wallet.")

    def _fail(self, message):
        self._end_restore()
        self._error = message
        self._busy = False
        self.changed.emit()

    @Slot()
    def cancel(self):
        if self.sso:
            from shiboken6 import isValid

            if isValid(self.sso):
                self.sso.close()
            self.sso = None
        if not self._signedIn:
            self.api.reset()
        self._fail("")

    def restore(self):
        if self._demo or self._template or self._signedIn or self._busy or self.api.offline:
            return
        sites = self.config.resume_sites
        if not sites or self._accounts:
            self.startupFallback.emit()
            return
        if len(sites) == 1:
            self.login(sites[0], "wallet", "", "", "")
            return
        # Validate each site independently. Never try every public template URL.
        self._startup = sites[0]
        self._startup_grace.start()
        for site in sites:
            try:
                saved = Wallet().get(site)
                token = saved.get("token")
                if not valid_token(token):
                    self._clear_login(site)
                    continue
            except Exception:
                self.feedback.emit("Could not open a saved account in the desktop wallet.")
                continue
            account = Account(self, site, token, bool(saved.get("personal")))
            account.cached = True
            account.key = saved.get("key")
            account.api.my_id = saved.get("uid") or ""
            self._accounts[site] = account
            account.authenticate()
        self.accountChanged.emit()
        self._startup_ready()

    def _startup_ready(self):
        if not self._startup or self._busy:
            return
        preferred = self._accounts.get(self._startup)
        if self._signedIn:
            # An explicit retry should only switch after authentication succeeds.
            if preferred and preferred.user:
                self._activate(preferred)
            return
        if preferred and preferred.checking and self._startup_grace.isActive():
            return
        account = (
            preferred
            if preferred and preferred.user
            else next((a for a in self._accounts.values() if a.user), None)
        )
        if account:
            self._activate(account)
        elif not self._accounts:
            self._startup = ""
            self.startupFallback.emit()
        elif not any(a.checking for a in self._accounts.values()):
            self.startupFallback.emit()

    def _restore_failed(self, account, expired):
        name = account.name
        self._drop_account(account)
        if expired:
            self._forget_credentials(account.site)
            self._dismissal(self._dismissals.forget, account.site)
        self.feedback.emit(f"Could not restore {name}. Sign in again.")
        self._startup_ready()

    @Slot(str, str, str, str, str)
    def login(self, site, method, login, secret, mfa):
        if self._demo or self._template or self._busy or self.api.offline:
            return
        try:
            site = normalize(site)
        except ValueError as exc:
            self._fail(str(exc))
            return
        if site in self._accounts:
            self.activateServer(site)
            return
        self._startup = ""
        if self._signedIn and not self._park():
            return
        self.api.reset()
        self.api.base = site
        self._site = self.api.base
        self._busy = True
        self._error = ""
        self._pat = method == "token"
        self._restoring = method == "wallet" and not self.api.offline
        self.changed.emit()
        if method == "password":
            body = {"login_id": login.strip(), "password": secret}
            if mfa.strip():
                body["token"] = mfa.strip()
            self.req("POST", "/users/login", self._accept, body)
        elif method == "gitlab":
            try:
                if Path(__file__).parent == Path("/usr/share/matty-plasma/matty"):
                    from .sso_process import SignIn
                else:
                    from .sso import SignIn

                epoch = self.api.epoch

                def complete(callback, value):
                    if self.sso is flow and epoch == self.api.epoch:
                        self.sso = None
                        callback(value)

                flow = SignIn(
                    self._site,
                    lambda token: complete(self._token, token),
                    lambda error: complete(self._fail, error),
                )
                self.sessionEnded.connect(flow.close)
                self.sso = flow
                flow.show()
            except ValueError:
                self._fail("GitLab sign-in needs a valid HTTPS server address.")
            except Exception:
                self._fail("GitLab sign-in requires Qt WebEngine.")
        elif method == "wallet":
            try:
                session = Wallet().get(self._site)
                self._pat = session.get("personal", False)
                self._restore_uid = session.get("uid") or ""
                if not session.get("token"):
                    self._clear_login(self._site)
                self._token(session.get("token", ""))
            except Exception:
                self._fail("Could not open the desktop wallet.")
        else:
            self._token(secret.strip())

    def _token(self, token):
        if not valid_token(token):
            self._fail("No valid token was found. Sign in again.")
            return
        self.api.token = token
        self.req("GET", "/users/me", self._accept)

    @Slot()
    def retryNow(self):
        if not self._restoring or not self._retrying:
            return
        if (
            self._template
            or self.api.offline
            or self.api.demo
            or self.api.base != self._site
            or not self.api.token
            or self.signedIn
        ):
            self.cancel()
            return
        self.restoreTimer.stop()
        self._retrying = False
        self._error = ""
        self.changed.emit()
        self.req("GET", "/users/me", self._accept)

    def _accept(self, user, error, status, headers):
        self.sso = None
        if (
            error
            and self._restoring
            and self.api.token
            and self.api.base == self._site
            and not (self._template or self.api.offline or self.api.demo)
            and (getattr(headers, "transient", False) or status in (408, 502, 503, 504))
        ):
            self._retrying = True
            self._error = str(error)
            self.restoreTimer.start(self._restore_delay * 1000)
            self._restore_delay = min(self._restore_delay * 2, 60)
            self.changed.emit()
            return
        if self._restoring and status in (401, 403):
            self.credentialsCleared.emit(self._site)
            self._clear_login(self._site)
            self._wipe(self._site)
            self._dismissal(self._dismissals.forget, self._site)
        expected_uid = self._restore_uid
        self._end_restore()
        if error or not isinstance(user, dict) or not user.get("id"):
            self.api.token = ""
            self._fail(error or "Invalid account response.")
            return
        if expected_uid and expected_uid != user["id"]:
            self.api.reset()
            self._clear_login(self._site)
            self._fail("The saved account does not match the server response. Sign in again.")
            return
        # A token verification response must never replace the credential being verified.
        token = self.api.token or headers.get("token")
        if not valid_token(token):
            self.api.token = ""
            self._fail("No valid session token returned by the server.")
            return
        self.api.token = token
        if not conv.valid_id(user.get("id")):
            self.api.reset()
            self._fail("Invalid account identifier.")
            return
        if not any(server["url"] == self._site for server in self.config.servers):
            entry = {"url": self._site, "name": urlsplit(self._site).hostname[:80]}
            self.config.servers = validate({"servers": [*self.config.servers, entry]})["servers"]
            self.config.default = self.config.default or self._site
            self._preferences()
        account = Account(self, self._site, self.api.token, self._pat)
        self._accounts[self._site] = account
        account.start(user)
        self._mount(account, fresh=True)

    def _mount(self, account, fresh=False, destination=None):
        """Attach a window to an already authenticated connection."""
        account.refresh.stop()
        account.revision += 1
        self._active = account
        self._return_site = self._site = self.api.base = account.site
        self.api.token = account.api.token
        self._pat = account.personal
        self.api.my_id = self._myId = account.api.my_id
        self.users[self._myId] = self._me = account.user
        self._online = self._synced = account.online
        self._cached_session = account.cached
        self._recent_events, self._last_alert = account.recent, account.latest
        self.drafts, self._uploads = account.drafts, account.uploads
        self.outbox, self._recent_emoji = account.outbox, account.recent_emoji
        self._last_channel, self._folds = account.last_channel, account.folds
        self._landing = destination or (account.team, account.channel, account.thread)
        self._error = ""
        self._busy = False
        self._signedIn = True
        self._set_panel(account)
        self._show_system_wide()
        self.changed.emit()
        self.userData.emit()
        self.accountChanged.emit()
        if fresh and self._settings["remember"]:
            self._remember_session()
        else:
            self._restore_history(account)
            self.history = account.history
            self._persist_accounts()
        self.req("GET", "/users/me/teams", self._got_teams)
        self.req("GET", "/users/me/preferences", self._got_preferences)
        self._read_config()
        self.req("GET", "/emoji?per_page=200&sort=name", self._got_emoji)
        account.start_panel()
        self.extras.start()
        self.refreshTimer.start()

    def _persist_accounts(self):
        if self._demo or self._template or not self._settings["remember"]:
            return
        sites = [a.site for a in self._accounts.values() if a.cached]
        if self._return_site in sites:
            sites.remove(self._return_site)
            sites.insert(0, self._return_site)
        try:
            self.config.set_logins(sites)
        except OSError:
            self.feedback.emit("Could not update the list of startup accounts.")

    def _save_wallet(self, account):
        if self._template or self._demo or not self._settings["remember"]:
            return
        site = account.site
        try:
            self.config.save()
            wallet = Wallet()
            existing = wallet.get(site)
            uid = account.api.my_id
            if existing.get("token") and existing["token"] != account.api.token:
                self.credentialsCleared.emit(site)
            key = existing.get("key") if existing.get("uid") == uid else None
            key = key or secrets.token_hex(32)
            wallet.save(
                site, {"token": account.api.token, "personal": account.personal, "uid": uid, "key": key}
            )
            if existing.get("uid") and existing["uid"] != uid:
                self._wipe(site)
            account.cached = True
            account.key = key
            self._restore_history(account)
        except Exception:
            self.feedback.emit(
                "Signed in for now. Could not save a session in the desktop wallet or settings directory."
            )

    def _restore_history(self, account):
        if (
            self._settings["remember"]
            and self._settings["cache"]
            and account.cached
            and account.key
            and account.user
            and account.history is None
        ):
            try:
                account.history = History(account.site, account.api.my_id, account.key)
            except Exception:
                self.feedback.emit("Session saved. Encrypted message history is unavailable.")

        if account.history and self._settings["keepOutbox"]:
            new = account.outbox.history is None
            account.outbox.attach(account.history, self.feedback.emit)
            if new and account.outbox.items:
                self.feedback.emit(f"{account.name} · Check unsent messages in Sessions and storage.")
                self.changed.emit()

    def _remember_session(self):
        if (
            self._demo
            or self._template
            or not self._signedIn
            or not self.api.token
            or self.api.base != self._site
        ):
            return
        # Also support a live session created by an embedded host.
        if not self._active:
            self._active = Account(self, self._site, self.api.token, self._pat)
            self._active.api.my_id = self._myId
            self._active.user = self._me or {"id": self._myId}
            self._accounts[self._site] = self._active
        self._save_wallet(self._active)
        self._cached_session = self._active.cached
        self._persist_accounts()
        self.history = self._active.history
        if self.history and self._channelId and not self._rootId and self.raw:
            self._cache(self._channelId, self.raw.values())

    def _read_config(self):
        account = self._active
        request = account.system_wide.ask() if account else 0

        def ready(data, error, *args):
            self._got_config(data, error, *args)
            if account and not error and account.system_wide.hear(data, request):
                self.system_wide_heard(account)

        self.req("GET", "/config/client?format=old", ready)

    def _got_config(self, data, error, status=0, headers=None):
        if not error and isinstance(data, dict):
            self._server_file_limit = server_limit(data.get("MaxFileSize"))
            try:
                limit = int(data.get("PostEditTimeLimit", -1))
                self._edit_seconds = limit if limit >= 0 else None
            except (TypeError, ValueError):
                self._edit_seconds = None
            if (headers or {}).get("date"):
                from email.utils import parsedate_to_datetime

                try:
                    self._clock_offset = (
                        round(parsedate_to_datetime(headers["date"]).timestamp() * 1000) - clock()
                    )
                except (ValueError, TypeError, OverflowError, OSError):
                    self._clock_offset = 0
            self._imageProxyEnabled = (
                str(data.get("HasImageProxy", data.get("ImageProxyEnabled", "false"))).lower() == "true"
            )
            self.serverConfigured = True
            self._giphy = (
                data.get("GiphySdkKey", "")
                if str(data.get("EnableGifPicker", "true")).lower() == "true"
                else ""
            )
            self._preferences()

    def _got_preferences(self, data, error, *_):
        if not error and isinstance(data, list):
            self.flagged = {
                p["name"] for p in data if p.get("category") == "flagged_post" and p.get("value") == "true"
            }
            self._render()

    def _got_emoji(self, data, error, *_, page=0):
        if error or not isinstance(data, list):
            return
        fresh = []
        for item in data:
            if not isinstance(item, dict):
                continue
            name, ident = item.get("name", ""), item.get("id", "")
            if not (
                isinstance(name, str)
                and isinstance(ident, str)
                and re.fullmatch(r"[a-zA-Z0-9_+-]{1,128}", name)
                and re.fullmatch("[a-zA-Z0-9]+", ident)
            ):
                continue
            if name not in self._custom:
                self._custom[name] = ident
                fresh.append({"name": name, "id": ident, "symbol": ":" + name + ":"})
        if fresh:
            self._emoji.extend(fresh)
            self._html.clear()
            self._recent_pages.clear()
            self._render()
            self.emojiChanged.emit()
        if fresh and len(data) == 200 and page < 99:
            self.req(
                "GET",
                f"/emoji?page={page + 1}&per_page=200&sort=name",
                lambda *args: self._got_emoji(*args, page=page + 1),
            )

    @Slot(str, result=str)
    def editReason(self, pid):
        post = self.raw.get(pid)
        if not post or post.get("user_id") != self._myId:
            return "Only your own messages can be edited."
        limit = self._edit_seconds
        if limit is not None and clock() + self._clock_offset > post.get("create_at", 0) + 1000 * limit:
            if not limit:
                return "Editing is disabled on this server."
            amount, unit = next(
                (limit // size, name)
                for size, name in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second"))
                if limit % size == 0
            )
            return f"Editing is limited to {amount} {unit}{'s' if amount != 1 else ''} after posting."
        return ""

    @Slot(str, result=str)
    def channelDescription(self, text):
        from .formatting import markdown

        return markdown(text) if text else ""

    @Slot(str, result=MAP)
    def channelSections(self, cid):
        """Render the active channel's details with the same link rules as a post."""
        if not self._signedIn or not cid or cid != self._channelId:
            return {}
        sections = {}
        for field in ("purpose", "header"):
            text = self._channel.get(field)
            if isinstance(text, str) and text.strip():
                sections[field] = self.channelDescription(text)
        links, _ = message_links([{"html": body} for body in sections.values()])
        return dict(sections, links=links)

    def system_wide_heard(self, account):
        """A server said what its system-wide notification is now."""
        if account in self._closing:
            # Signing out forgot what was dismissed. It must not come back until the server answers.
            return
        self._dismissal(
            self._dismissals.heard, account.site, account.api.my_id, account.system_wide.notice.mark
        )
        if account.active:
            self._show_system_wide()

    def _show_system_wide(self):
        """Only the server on screen has its bar above the page."""
        account, row = self._active, {}
        if account and self._signedIn:
            known = account.system_wide
            notice = known.notice
            # An administrator can stop people from dismissing what they dismissed before.
            if notice.text and not (
                notice.dismissable and self._dismissals.holds(account.site, account.api.my_id, notice.mark)
            ):
                row = dict(
                    line=notice.line,
                    color=notice.color,
                    ink=notice.ink,
                    canDismiss=notice.dismissable,
                    mark=notice.mark,  # Two long texts can begin in the same way.
                )
            else:
                known.spoken = False
        if row != self._systemWide:
            self._systemWide = row
            self.systemWideChanged.emit()

    def _dismissal(self, change, *args):
        try:
            change(*args)
        except OSError:
            self.feedback.emit(
                "Could not save which notification you dismissed. Check your settings directory."
            )

    @Slot()
    def dismissSystemWide(self):
        if self._systemWide.get("canDismiss"):
            account = self._active
            self._dismissal(self._dismissals.put, account.site, account.api.my_id, self._systemWide["mark"])
            self._show_system_wide()
            if account in self._closing:
                self._dismissal(self._dismissals.forget, account.site)

    @Slot(result=str)
    def unspokenSystemWide(self):
        """The text of the bar for a screen reader, once for each time that it appears or changes."""
        if not self._systemWide or self._active.system_wide.spoken:
            return ""
        self._active.system_wide.spoken = True
        return self._systemWide["line"]

    @Slot(result=MAP)
    def systemWideText(self):
        """The whole text, with the same link rules as a post."""
        if not self._systemWide:
            return {}
        body = inline_markdown(self._active.system_wide.notice.text, self._custom)
        links, _ = message_links([{"html": body}])
        custom = dict.fromkeys(re.findall('<a href="matty-emoji:([a-zA-Z0-9]+)">', body))
        return dict(html=body, words=words(body), links=links, custom=[{"id": ident} for ident in custom])

    @Slot(str, str, QColor, result=MAP)
    def systemWideColors(self, color, ink, page):
        back, text = colors(color, ink, page)
        return dict(back=back.name(), text=text.name())

    @Slot(str, str)
    def copyChannelDestination(self, cid, target):
        if target in self.channelSections(cid).get("links", []):
            self._copy_destination(target)

    @Slot(str)
    def copyCode(self, text):
        QGuiApplication.clipboard().setText(text)
        self.feedback.emit("Code copied.")

    @Slot(str)
    def copyName(self, name):
        QGuiApplication.clipboard().setText(name)
        self.feedback.emit("Copied to clipboard")

    @Slot(str, str)
    def copyDestination(self, post, target):
        row = next((p for p in self._posts if p.get("id") == post), None)
        if not self._signedIn or not row or target not in row.get("links", []):
            return
        self._copy_destination(target)

    @Slot(str)
    def copyLink(self, target):
        """A link that the person pointed at in a message."""
        if self._signedIn and is_link(target):
            self._copy_destination(target)

    def _copy_destination(self, target):
        if target.startswith("matty:"):
            target = target[6:]
        elif target.startswith("/") and not self._demo:
            target = self._site.rstrip("/") + target
        QGuiApplication.clipboard().setText(target)
        self.feedback.emit("Copied to clipboard")

    def _plugin_restart(self):
        self.voice.reset()
        self.plugin.reset()
        self.plugin.start()

    @Slot()
    def refreshMe(self):
        if self._demo:
            return

        def update(user, error, *_):
            if not error:
                self._me = self.users[self._myId] = user
                self.userData.emit()
                self._people()

        self.req("GET", "/users/me", update)

    def _expired(self):
        if self._active:
            self._session_expired(self._active)

    def _session_expired(self, account):
        if self._accounts.get(account.site) is not account:
            return
        foreground = account.active
        label = account.name
        self._drop_account(account)
        if account.cached:
            self._forget_credentials(account.site)
        self._dismissal(self._dismissals.forget, account.site)
        if foreground:
            self._fail("Session expired. Sign in again.")
        else:
            self.feedback.emit(f"Session expired on {label}. Sign in again.")

    def _drop_account(self, account):
        self._accounts.pop(account.site, None)
        self._closing.discard(account)
        if account.active:
            self._clear_workspace()
        account.close()
        self.accountChanged.emit()

    @Slot()
    def logout(self):
        if self._demo:
            self.disconnectServer()
        elif self._active:
            self.signOutServer(self._active.site)

    @Slot(str)
    def signOutServer(self, site):
        account = self._accounts.get(site)
        if not account or account in self._closing:
            return
        self._clear_login(site)
        if account.cached:
            self._forget_credentials(site)
        self._dismissal(self._dismissals.forget, site)
        if account.personal or not account.user:
            self._drop_account(account)
            return
        # The request belongs to this account, even if the user switches while
        # the server is completing the logout.
        self._closing.add(account)
        self.accountEnded.emit(account.serial)
        account.stop_panel()
        if account.active:
            self._busy = True
            self.changed.emit()

        def done(_, err, *args):
            self._closing.discard(account)
            if self._accounts.get(site) is account:
                self._drop_account(account)
                if err:
                    self.feedback.emit("Signed out locally. The server could not confirm logout.")

        if account.active:
            self.req("POST", "/users/logout", done)
        else:
            account.request("POST", "/users/logout", done)

    def _park(self):
        if not self._active:
            return not self._demo
        if (
            self._active in self._closing
            or self._sending
            or self._channelBusy
            or any(not f.get("id") for items in self._uploads.values() for f in items)
        ):
            self.feedback.emit("Wait for the current upload or change to finish before switching servers.")
            return False
        account = self._active
        account.park()
        self._clear_workspace()
        self._trim_panels()
        account.refresh.start()
        self.accountChanged.emit()
        return True

    @Slot()
    def chooseServers(self):
        if self._active and not self._busy:
            self._park()

    @Slot()
    def returnToServer(self):
        account = self._accounts.get(self._return_site)
        if not account or not account.user:
            account = next((a for a in self._accounts.values() if a.user), None)
        if account:
            self._activate(account)

    @Slot(str)
    def activateServer(self, site):
        account = self._accounts.get(site)
        if not account or account in self._closing:
            return
        if account.user:
            self._activate(account)
        else:
            self._startup = site
            account.authenticate()

    def _activate(self, account, destination=None):
        if (
            self._template
            or self._demo
            or account.closed
            or account in self._closing
            or self.api.offline
            or not account.user
        ):
            return
        self._startup = ""
        if account.active:
            if destination:
                self._open_destination(*destination)
            return
        if self._active:
            if not self._park():
                return
        else:
            self.cancel()
            self._clear_workspace()
        self._mount(account, destination=destination)

    def begin_shutdown(self):
        # Stop accepting new sends immediately. Already submitted messages
        # can still be settled by a real server response until disconnect.
        if not self._quitting:
            self._quitting = True
            self.playback.protectOutput()

    def shutdown(self):
        # The window is leaving permanently. Avoid rebinding the chat,
        # but explicitly drain work normally cancelled by sessionEnded.
        self.begin_shutdown()
        self.window = None
        self.blockSignals(True)
        # The player may belong to a parked server. Release its audio device
        # and Qt sink before waiting for upload and media picker workers.
        if self.playback.active:
            self.playback.stop()
        self._ahead.reset()
        self._upload_previews.shutdown()
        self._names_timer.stop()
        self._memberships.stop()
        self._catchup.stop()
        self.disconnectServer()
        self._trim.stop()

    @Slot()
    def disconnectServer(self):
        # Application exit keeps the startup markers, unlike explicit logout.
        self._startup = self._return_site = ""
        self._startup_grace.stop()
        self._closing.clear()
        if self.sso:
            self.cancel()
        self._clear_workspace()
        for account in self._accounts.values():
            account.close()
        self._accounts.clear()
        self.accountChanged.emit()

    def _clear_workspace(self):
        previous = self._active
        self._active = None
        self._returning_to_panel = False
        if self._demo:
            self.config.settings = self._beforeDemo
            self._preferences()
        self.refreshTimer.stop()
        self.typingTimer.stop()
        if not previous:
            self.voice.reset()
            self.plugin.reset()
        self.extras.reset()
        self.api.reset()
        self._reset()
        self._show_system_wide()
        self._error = ""
        self.sessionEnded.emit()
        if previous:
            self._set_panel(None)
        for signal in (
            self.changed,
            self.userData,
            self.navigation,
            self.timeline,
            self.roster,
            self.emojiChanged,
            self.resultsChanged,
            self.prefs,
        ):
            signal.emit()

    @Slot()
    def demo(self):
        if self._template or self._signedIn or self._accounts:
            return
        self.cancel()
        self._beforeDemo = self.config.settings.copy()
        self._demo = self.api.demo = True
        sample(self)
        self._myId = self.api.my_id = "leo"
        self._me = self.users["leo"]
        self._site = "Local demo"
        self._signedIn = True
        self.userData.emit()
        self.changed.emit()
        self.plugin.demo()
        self.selectTeam("north")

    def req(self, method, path, cb, body=None, **kw):
        return self.api.request(method, API + path, cb, body, **kw)

    def _connection(self, online, *, recovering=False):
        if not online:
            self._recent_pages.clear()
            self._fresh_page = False
        if not online or recovering:
            self._lose_touch()
        self._online = online
        self.changed.emit()
        if online and (recovering or self._synced):
            self._ahead.reset()
            self._rosters.clear()
            # Nobody repeats what an administrator changed in the meantime.
            self._read_config()
            if self._channelId:
                self._loadMembers(self._channelId)
            self._presence(c.get("peer") for c in self._channels)
            self._sync(True)
        elif online and self.raw:
            # The page came before the socket. Nobody told what was written in between.
            self._lose_touch()
            self._complete_replies()
        if online:
            self._synced = True
            self._stream_chat.again()

    def _sync(self, force=False):
        if not self._signedIn or self._demo:
            return
        if self._teamId:
            self._channelsForTeam(self._teamId, False)
            self._unreads()
            if self._channelId and (force or not self._online):
                self.load()
        else:
            self.req("GET", "/users/me/teams", self._got_teams)

    def _read_memberships(self):
        self._sync()
        if self._signedIn and self._channelId:
            self._loadMembers(self._channelId)

    @Slot()
    def refresh(self):
        self._sync(True)
        if self._active:
            self._active.api.listen()

    def _got_teams(self, data, error, *_):
        if error or not isinstance(data, list) or not data:
            self.startupFallback.emit()
        if error:
            self.feedback.emit(error)
        elif isinstance(data, list):
            self._teams = data
            if self._active and all(isinstance(t, dict) and conv.valid_id(t.get("id")) for t in data):
                self._active.prune_unreads({t["id"] for t in data}, set(self._active.unreads))
            self.navigation.emit()
            if data:
                team, channel, root = self._landing or ("", "", "")
                self._landing = None
                if team not in {t["id"] for t in data}:
                    team = data[0]["id"]
                self._select_team(team, (channel, root) if channel else None)
                self._unreads()

    def _unreads(self):
        def counts(data, err, *_):
            if err:
                return
            by_id = {m["team_id"]: m for m in data or []}
            for team in self._teams:
                entry = by_id.get(team["id"], {})
                suffix = "_root" if self._collapsed_threads else ""
                for key, field in (("msg_count", "unread"), ("mention_count", "mentions")):
                    team[field] = conv.number(entry.get(key + suffix, entry.get(key)))
                team["threadCount"] = conv.number(entry.get("thread_count"))
                team["threadMentions"] = conv.number(entry.get("thread_mention_count"))
            self.navigation.emit()

        self.req("GET", "/users/me/teams/unread", counts)

    @Slot(str)
    def selectTeam(self, tid):
        self._select_team(tid)

    def _select_team(self, tid, destination=None):
        if not self._signedIn or not conv.valid_id(tid):
            return
        if self._active and self._teamId:
            self._active.remember_channels(self._channels)
        self._gen += 1
        self._member_fetch += 1
        self._recent_pages.clear()
        self._fresh_page = False
        self._categories = []
        self._categoryEditor.reset()
        self._channelInfo, self._channelBusy = {}, False
        self._destination = destination
        self.raw = {}
        self._forget_threads()
        self._html = {}
        self._loading = False
        self._search = object()
        self._searchError = ""
        self._results, self._searching = [], False
        self.resultsChanged.emit()
        self.api.team_id = self._teamId = tid
        self._rootId = self.api.channel_id = self._channelId = ""
        self._channel = {}
        self._channels = []
        self._counts = {}
        self._members = []
        self._memberIds = []
        self._posts = []
        self._reading = ReadingPosition()
        self.navigation.emit()
        self.timeline.emit()
        self.roster.emit()
        if self._demo:
            self._channels = [
                {
                    "id": x,
                    "name": x,
                    "display_name": x,
                    "type": "O",
                    "header": "Game nights, plans and everything in between" if x == "lounge" else "",
                    "unread": x in ("gaming", "music"),
                    "mentions": 2 if x == "gaming" else 0,
                }
                for x in self._demoChannels[tid]
            ]
            self._channels.extend(
                {"id": "dm" + u, "type": "D", "peer": u, "display_name": display(self.users[u]), "name": u}
                for u in ("mara", "finn", "sofia")
            )
            if tid == "lab":
                self._categories = [
                    {
                        "id": "general",
                        "display_name": "Community",
                        "channel_ids": ["studio-chat", "design"],
                    },
                    {
                        "id": "social",
                        "display_name": "Review",
                        "channel_ids": ["feedback"],
                    },
                ]
            self._categoryEditor.demo()
            self._open(self._last_channel.get(tid, self._channels[0]["id"]))
        else:
            self._channelsForTeam(tid, True)

    def _channelsForTeam(self, tid, select):
        self._team_fetch += 1
        request, revision = self._team_fetch, self._count_revision.copy()
        pending = set(self._active.unreads) if self._active else set()
        loaded = set()

        def loaded_part(part):
            loaded.add(part)
            if len(loaded) == 2 and self.history and self._settings["preload"]:
                self._preload()

        def current():
            return tid == self._teamId and request == self._team_fetch

        def memberCounts(data, error, *_):
            if current() and not error and isinstance(data, list):
                # Merge by channel. A late server page cannot undo a live mention,
                # local mute or read action that happened after the request.
                for member in data:
                    cid = member.get("channel_id") if isinstance(member, dict) else None
                    if not conv.valid_id(cid):
                        continue
                    # A first page may already have been displayed and acknowledged
                    # while the original unread snapshot was still in flight.
                    if (
                        select
                        and cid == self._channelId
                        and not self._rootId
                        and not self._unread_since
                        and conv.unread(self._channel, member, self._collapsed_threads)["unread"]
                    ):
                        self._unread_since = conv.number(member.get("last_viewed_at"))
                        if self._unread_since:
                            self._render()
                    if revision.get(cid) != self._count_revision.get(cid):
                        continue
                    self._counts[cid] = member
                    self._last_seen[cid] = conv.number(member.get("last_viewed_at"))
                if self._active and pending:
                    self._active.reconcile_reads(self._counts, pending)
                self._label_channels()
                if (
                    not self._unread_since
                    and not self._viewed
                    and not self._rootId
                    and self._channel.get("unread")
                ):
                    self._unread_since = self._last_seen.get(self._channelId, 0)
                    if self._unread_since:
                        self._render()
                loaded_part("members")

        def channels(data, error, *_):
            if not current():
                return
            if error:
                self.startupFallback.emit()
                self.feedback.emit(error)
                return
            if not isinstance(data, list) or not all(
                isinstance(c, dict) and conv.valid_id(c.get("id")) and c.get("type") in ("D", "G", "O", "P")
                for c in data
            ):
                self.startupFallback.emit()
                return
            previous = {c["id"]: c for c in self._channels}
            self._channels = [
                c
                for c in data
                if isinstance(c, dict) and conv.valid_id(c.get("id")) and not c.get("delete_at")
            ]
            if not self._channels:
                self.startupFallback.emit()
            present = {c["id"] for c in self._channels}
            if self._active:
                self._active.prune_unreads({tid}, pending, present)
            lost = previous.keys() - present
            for removed in lost:
                self._forget_conversation(removed)
            if self._channelId in lost:
                self._close_lost_channel()
            for c in self._channels:
                old = previous.get(c["id"], {})
                for key in ("muted", "mentions", "unread", "unreadCount"):
                    if key in old:
                        c[key] = old[key]
            peers = []
            for c in self._channels:
                if c.get("type") == "D":
                    c["peer"] = next((i for i in c["name"].split("__") if i != self._myId), self._myId)
                    peers.append(c["peer"])
            self._label_channels()
            self._fetchUsers(peers)
            if select:
                self._presence(peers)
            if self._destination:
                destination = self._destination
                self._destination = None
                if any(c["id"] == destination[0] for c in self._channels):
                    self._open(*destination)
                    loaded_part("channels")
                    return
                self.feedback.emit("You no longer have access to that conversation.")
            if not self._channelId and self._channels:
                self._open(self._landing_channel())
            loaded_part("channels")

        self.req("GET", f"/users/me/teams/{tid}/channels?include_deleted=false", channels)
        self.req("GET", f"/users/me/teams/{tid}/channels/members", memberCounts)
        self._categoryEditor.refresh()

    def _landing_channel(self):
        """The channel last read in this team, or its Town Square."""
        chosen = self._last_channel.get(self._teamId)
        if any(c["id"] == chosen for c in self._channels):
            return chosen
        return next(
            (c["id"] for c in self._channels if c.get("name") == "town-square"), self._channels[0]["id"]
        )

    @Slot()
    def leaveDirect(self):
        """Go back from a direct or group message to the team it was opened over."""
        if self._channels and conv.is_direct(self._channel):
            self._open(self._landing_channel())

    def _label_channels(self):
        for c in self._channels:
            if c["id"] == self._channelId:
                self._channel = c
            if c.get("peer"):
                peer = self.users.get(c["peer"], {})
                c["display_name"] = display(peer) if peer else "Direct message"
                c["person"] = peer
            m = self._counts.get(c["id"])
            if m:
                c.update(conv.unread(c, m, self._collapsed_threads))
        if not self._demo:
            self._channels.sort(
                key=lambda c: (
                    c["type"] in ("D", "G"),
                    -c.get("last_post_at", 0) if c["type"] in ("D", "G") else 0,
                    c["display_name"].lower(),
                )
            )
        self.navigation.emit()

    def _sort_members(self):
        people = [self.users[i] for i in self._memberIds if i in self.users]
        self._members = sorted(
            people,
            key=lambda u: (
                {"online": 0, "away": 1, "dnd": 2}.get(u.get("status"), 3),
                display(u).casefold(),
            ),
        )

    def _people(self, *, status_user=None):
        if status_user is None or status_user in self._memberIds:
            self._sort_members()
            self.roster.emit()
        if status_user is None:
            self._label_channels()
        elif any(c.get("peer") == status_user for c in self._channels):
            # DM rows already reference the live user dictionary. Presence
            # cannot change a label, unread count or channel sort order.
            self.navigation.emit()
        # Presence and directory updates cannot change ordering, unread
        # boundaries, markup or media. Keep the Qt snapshot intact and copy
        # only rows with an author change or additional people to resolve.
        posts = None
        for i, row in enumerate(self._posts):
            if (
                not row["reacts"]
                and "replyTo" not in row
                and not row.get("faces")
                and row["author"] == self.users.get(row.get("user_id"))
            ):
                continue
            updated = row.copy()
            decorate_people(updated, self.users)
            if not row.get("localOnly"):
                self._name_thread(updated)
            if updated != row:
                if posts is None:
                    posts = self._posts.copy()
                posts[i] = updated
        if posts is not None:
            self._posts = posts
            self.timeline.emit()
        self._stream_chat.people()

    def _note_names(self, users):
        if self.history and self.history.note_people(users) and not self._names_timer.isActive():
            self._names_timer.start()

    def _save_names(self):
        if self.history:
            self.history.keep("people", self.history.names())

    def _fetchUsers(self, ids, *, refresh=False, note=True):
        """note: whether their names may also be kept with the encrypted messages."""
        ids = set(filter(conv.valid_id, ids))
        if note and (late := self._unnoted & ids):
            # Asked for without that, and here or on the way.
            self._unnoted -= late
            self._note_names([self.users[i] for i in late if i in self.users])
        want = [i for i in ids if i not in self._requestedUsers and (refresh or i not in self.users)]
        if not want or self._demo:
            return
        self._requestedUsers.update(want)
        if not note:
            self._unnoted.update(want)
        for start in range(0, len(want), 100):
            batch = want[start : start + 100]

            def accept(data, err, *_, batch=batch):
                self._requestedUsers.difference_update(batch)
                if not err:
                    self._know(data or [])
                    self._note_names([u for u in data or [] if u["id"] not in self._unnoted])
                    self._people()
                    self._presence([u["id"] for u in data or [] if "status" not in self.users[u["id"]]])

            self.req("POST", "/users/ids", accept, batch)

    def _know(self, users):
        """Replace people's records. Presence comes separately, so keep what is known of it."""
        for user in users:
            known = self.users.get(user["id"], {}).get("status")
            self.users[user["id"]] = {**user, "status": known} if known else user

    @Slot()
    def _presence(self, ids=None):
        """Ask who is around.

        Mattermost pushes a person's presence to that person only. Without this, everybody would
        keep the dot they had when the conversation was opened.
        """
        if ids is None:
            peers = [c["peer"] for c in self._channels if c.get("peer")]
            ids = [*peers, *(u["id"] for u in self._members[:1000])]
        ids = [uid for uid in dict.fromkeys(ids) if uid in self.users]
        if not ids or self._demo or not self._signedIn:
            return
        people = self.users

        def loaded(rows, error, *_):
            # Another server, or a new sign-in, has its own people.
            if error or not isinstance(rows, list) or people is not self.users:
                return
            changed = False
            for row in rows:
                uid = row.get("user_id") if isinstance(row, dict) else None
                status = row.get("status") if conv.valid_id(uid) else None
                if status in PRESENCE and uid in people and people[uid].get("status") != status:
                    people[uid]["status"] = status
                    changed = True
            if changed:
                self._people()

        for start in range(0, len(ids), 200):
            self.req("POST", "/users/status/ids", loaded, ids[start : start + 200])

    def _loadMembers(self, cid):
        self._member_fetch += 1
        request = self._member_fetch
        ids = {}

        def current():
            return cid == self._channelId and request == self._member_fetch

        def page(index):
            def accepted(data, error, status=0, *_):
                if not current():
                    return
                if status in (403, 404, 410):
                    self._rosters.pop(cid, None)
                    self._memberIds = []
                    self._people()
                    return
                if error or not isinstance(data, list):
                    return
                fresh = []
                for user in data:
                    if not isinstance(user, dict) or not conv.valid_id(user.get("id")) or user["id"] in ids:
                        continue
                    uid = user["id"]
                    ids[uid] = True
                    fresh.append(uid)
                    self.users[uid] = {**self.users.get(uid, {}), **user}
                self._memberIds = list(ids)
                self._note_names(self.users[uid] for uid in fresh)
                self._people()
                if fresh:
                    self._presence(fresh)
                    if len(data) == 200 and index < 24:
                        page(index + 1)
                        return
                # Cache complete results only. Never replace a full local
                # list with a partial response from an interrupted fetch.
                self._rosters.pop(cid, None)
                self._rosters[cid] = tuple(ids)
                if len(self._rosters) > 12:
                    self._rosters.pop(next(iter(self._rosters)))

            self.req("GET", f"/users?in_channel={cid}&page={index}&per_page=200&sort=status", accepted)

        page(0)

    @Slot(str)
    def foldCategory(self, key):
        group = next((g for g in self._categories if g["id"] == key), None)
        if group or key == conv.OTHER:
            folds = self._folds.setdefault(self._teamId, {})
            folds[key] = not folds.get(key, (group or {}).get("collapsed", False))
            self.navigation.emit()

    @Slot()
    def inspectChannel(self):
        cid, gen, account = self._channelId, self._gen, self._active
        if not conv.valid_id(cid) or not self._signedIn:
            return
        snapshot = self._channelInfo = {}
        if self._demo:
            snapshot["member_count"] = len(self._members)
            snapshot["pinnedpost_count"] = sum(
                bool(p.get("is_pinned")) for p in self._demoPosts.get(cid, [])
            )
        self.navigation.emit()
        if self._demo:
            return

        def got(data, error, *_):
            if account is not self._active or gen != self._gen or snapshot is not self._channelInfo:
                return
            if error or not isinstance(data, dict) or data.get("channel_id", cid) != cid:
                return
            for key in ("member_count", "guest_count", "pinnedpost_count"):
                if type(data.get(key)) is int and data[key] >= 0:
                    snapshot[key] = data[key]
            self.navigation.emit()

        self.req("GET", f"/channels/{cid}/stats", got)

    @Slot(bool)
    def muteChannel(self, muted):
        cid, uid, gen, account = self._channelId, self._myId, self._gen, self._active
        if not self._signedIn or not conv.valid_id(cid) or self._channelBusy:
            return
        self._channelBusy = True
        self.navigation.emit()
        mark = "mention" if muted else "all"

        def done(data, error, *_):
            if self._active is not account or uid != self._myId:
                return
            if self._gen == gen:
                self._channelBusy = False
            if error:
                self.feedback.emit(error)
            else:
                self._count_revision[cid] = object()
                member = self._counts.get(cid)
                if member is not None:
                    member["notify_props"] = {**(member.get("notify_props") or {}), "mark_unread": mark}
                for item in [self._channel, *self._channels]:
                    if item.get("id") == cid:
                        item["muted"] = muted
            self.navigation.emit()

        if self._demo:
            done({}, "")
        else:
            self.req(
                "PUT",
                f"/channels/{cid}/members/{uid}/notify_props",
                done,
                {"channel_id": cid, "user_id": uid, "mark_unread": mark},
            )

    def _close_lost_channel(self):
        self._gen += 1
        self._member_fetch += 1
        self._channelId = self._rootId = self.api.channel_id = ""
        self._channel, self._channelInfo = {}, {}
        self._channelBusy = self._loading = False
        self._members, self._memberIds, self._posts, self.raw = [], [], [], {}
        self._forget_threads()
        self._html = {}
        self._reading = ReadingPosition()
        self.timeline.emit()
        self.roster.emit()
        self.navigation.emit()
        self.changed.emit()

    def _forget_conversation(self, cid):
        self._rosters.pop(cid, None)
        self.outbox.forget(cid)
        if self._active:
            self.channelLost.emit(self._active.serial, cid)
            self._active.forget_unreads(cid)
            for pid, row in list(self._active.alerts.items()):
                if row[0] == cid:
                    self._active.dismiss(pid)
        self._drop_history(cid)
        self._counts.pop(cid, None)
        self._last_alert.pop(cid, None)
        self._last_seen.pop(cid, None)
        self._count_revision[cid] = object()
        for mapping in (self.drafts, self._uploads):
            for key in list(mapping):
                if key[0] == cid:
                    mapping.pop(key)
        if self._channelId == cid:
            self._attachments = []
            self.changed.emit()

    @Slot(str)
    def leaveChannel(self, cid):
        if (
            not self._signedIn
            or self._channelBusy
            or cid != self._channelId
            or not conv.valid_id(cid)
            or self._channel.get("type") not in ("O", "P", "G")
            or self._channel.get("name") == "town-square"
        ):
            return
        tid, gen, account = self._teamId, self._gen, self._active
        self._channelBusy = True
        self.navigation.emit()

        def done(data, error, *_):
            if self._active is not account:
                return
            if gen == self._gen:
                self._channelBusy = False
            if error:
                self.navigation.emit()
                self.feedback.emit(error)
                return
            self._channel_removed(tid, cid)

        if self._demo:
            done({}, "")
        else:
            self.req("DELETE", f"/channels/{cid}/members/{self._myId}", done)

    def _channel_removed(self, tid, cid):
        """Forget the local conversation after leaving or archiving it."""
        self._forget_conversation(cid)
        if self._last_channel.get(tid) == cid:
            self._last_channel.pop(tid, None)
        if self._demo:
            self._demoChannels[tid] = [i for i in self._demoChannels[tid] if i != cid]
        if tid != self._teamId and self._channelId != cid:
            return
        self._team_fetch += 1
        self._channels = [c for c in self._channels if c["id"] != cid]
        if self._channelId == cid:
            if self._channels:
                self._open(self._channels[0]["id"])
            else:
                self._select_team(self._teamId)
        self.navigation.emit()

    @Slot(str)
    def selectChannel(self, cid):
        self._open(cid)

    @Slot(str)
    @Slot(str, str)
    def thread(self, root, post=""):
        self._open(self._channelId, root, post)

    def _open(self, cid, root="", focus=""):
        if not cid:
            return
        # No additional persistence or requests. A previously authorized
        # page is only a placeholder until the normal full refresh returns.
        warm = self._signedIn and self._online and not (self.history or self._demo or self.api.offline)
        if warm and self._fresh_page and self._channelId and not self._rootId:
            # Not every row is kept. But of the threads, all are.
            beside = {pid: {key: p.get(key) for key in THREAD_FIELDS} for pid, p in self.raw.items()}
            threads = {**self._context, **beside}, [*self._whole_threads, *beside]
            self._recent_pages.remember(self._channelId, self._posts, self.raw, threads)
        self._fresh_page = False
        self._gen += 1
        gen = self._gen
        self._channel = next(
            (c for c in self._channels if c["id"] == cid), {"id": cid, "display_name": "Conversation"}
        )
        self._destination = None
        self._channelInfo, self._channelBusy = {}, False
        self._unread_since = self._last_seen.get(cid, 0) if not root and self._channel.get("unread") else 0
        self._reading = ReadingPosition()
        # A direct message belongs to no team. Returning to a team shows the team.
        if not conv.is_direct(self._channel):
            self._last_channel[self._teamId] = cid
        different = cid != self._channelId
        self._channelId = self.api.channel_id = cid
        self._rootId = root
        self._focus_post = focus
        self._cursor = 0
        self._catchup.stop()
        self._retry_step = 0
        self._following = False
        self._attachments = self._uploads.setdefault((cid, root), [])
        self._typing = ""
        self._posts = []
        self.raw = {}
        self._page_came = False
        self._forget_threads()
        self._html = {}
        self._reached_start = False
        self._has_previous = False
        self._viewed = ""
        self.atEnd = True
        if different:
            self._memberIds = list(self._rosters.get(cid, ()))
            self._sort_members()
            self.roster.emit()
        self.timeline.emit()
        self.navigation.emit()
        self.changed.emit()
        self.openChat.emit()
        if self.outbox.rows(cid, root):
            self._render()
        if self._returning_to_panel:
            # Populate the restored draft even though the panel has focus.
            self._returning_to_panel = False
            self.showPanel.emit("", "")
        if self._demo:
            self._channel.update(unread=False, mentions=0, unreadCount=0)
            peer = self._channel.get("peer")
            self._memberIds = self._channel.get("participants") or (
                list(dict.fromkeys([self._myId, peer])) if peer else list(self.users)
            )
            self._people()
            self.navigation.emit()
        else:
            if self.history and not root:
                self.history.changed(cid)  # Supersede an earlier preload, even if we leave again.
                snapshot = self.history.get(cid, collapsed=self._collapsed_threads)
                self._cursor = snapshot.get("watermark", 0)
                self.raw = {p["id"]: p for p in snapshot.get("posts", [])}
                self._gap = snapshot.get("gap")
                self._lose_touch()
                missing = snapshot.get("people", {}).keys() - self.users.keys()
                for uid, user in snapshot.get("people", {}).items():
                    self.users.setdefault(uid, user)
                self._render()
                self._fetchUsers(missing, refresh=True)
            elif warm and not root and any(row["id"] == cid for row in self._channels):
                recent = self._recent_pages.get(cid)
                if recent:
                    self.raw, self._html, threads = recent
                    if threads:
                        self._context, self._whole_threads = threads[0], set(threads[1])
                    self._lose_touch()
                    self._render()
            if different or not self._members:
                self._loadMembers(cid)
            if root:

                def following(data, error, *_):
                    if gen == self._gen and not error:
                        self._following = data.get("is_following", False)
                        self.navigation.emit()

                self.req("GET", self._thread_path(), following)
        self.load()

    def _thread_path(self):
        return f"/users/{self._myId}/teams/{self._teamId}/threads/{self._rootId}"

    @Slot()
    def follow(self):
        desired = not self._following
        gen = self._gen

        def done(data, error, *_):
            if error:
                self.feedback.emit(error)
            elif gen == self._gen:
                self._following = desired
                self.navigation.emit()

        if self._demo:
            done({}, "")
        else:
            self.req("PUT" if desired else "DELETE", self._thread_path() + "/following", done)

    def _thread_layout_changed(self):
        self._recent_pages.clear()
        self._fresh_page = False
        self._ahead.reset()
        if self._signedIn:
            self._label_channels()
            if self._channelId and not self._rootId:
                self._open(self._channelId)

    @property
    def _collapsed_threads(self):
        return not self._settings["showThreadReplies"]

    def _postpath(self, cid, since=0):
        query = f"since={since}" if since else f"per_page={PAGE}"
        return (
            f"/channels/{cid}/posts?{query}&skipFetchThreads=false&collapsedThreads="
            + str(self._collapsed_threads).lower()
        )

    def _preload(self):
        self._ahead.start()

    def _retry_catchup(self):
        if not (
            self.history
            and self._cursor
            and self._channelId
            and not self._rootId
            and self._signedIn
            and not self.api.offline
            and self.api.token
        ):
            return
        if self._loading or not self.window or not self.window.isActive() or not self.window.isVisible():
            self._catchup.start(30000)
        else:
            self.load()

    def _drop_history(self, cid, deleted=None):
        self._recent_pages.drop(cid)
        if self._channelId == cid:
            self._fresh_page = False
        if self.history and cid:
            try:
                self.history.remove(cid, deleted)
            except OSError:
                self.history = None
                self.feedback.emit("Could not clear the encrypted history.")

    def _cache(self, cid, posts, mark=None):
        if self.history and cid:
            try:
                return self.history.put(
                    cid,
                    posts,
                    self.users,
                    collapsed=self._collapsed_threads,
                    watermark=self._cursor if mark is None else mark,
                    gap=self._gap if mark is None else None,
                    custom=self._custom,
                )
            except OSError:
                self.history = None
                self.feedback.emit("Cache unavailable. Continuing in memory.")

    @Slot()
    def nearStart(self):
        # A deletion or collapsed reply can shorten a previously full page.
        if (self._has_previous or len(self._posts) >= PAGE) and not self._reached_start and not self.atEnd:
            self.older()

    @Slot()
    def older(self):
        if (
            self._posts
            and not self._posts[0].get("localOnly")
            and not self._loading
            and not self._demo
            and not self._rootId
        ):
            if self._reached_start:
                self.feedback.emit("Beginning of conversation")
                return
            self.load(self._posts[0]["id"])

    def load(self, before="", *, ahead=False):
        gen = self._gen
        revision = self._timeline_revision
        cid, root = self._channelId, self._rootId
        if not cid:
            return
        # A reconnect can start another refresh of the same conversation.
        # An earlier reply must not replace the newer page or clear its busy state.
        # Track only IDs, never a second copy of media or post bodies. New
        # inline replies and top-level posts can join a slow page without
        # starting the same request over for every post in a busy channel.
        arrivals = self._page_request = {}
        history = self.history
        current = history and history.watch(cid)
        since = self._cursor if history and self.raw and not before and not root else 0
        if not before:
            self._catchup.stop()

        def got(data, error, status=0, *_):
            if gen != self._gen or arrivals is not self._page_request:
                return
            self._page_request = None
            self._loading = False
            self.changed.emit()
            if error:
                if status in (403, 404, 410):
                    if not root:
                        self._rosters.pop(cid, None)
                        self._member_fetch += 1
                        self._members, self._memberIds = [], []
                        self.roster.emit()
                    self.outbox.forget(cid, root or None)
                    self.changed.emit()
                    self._drop_history(cid)
                    self._cursor = 0
                    self.raw.clear()
                    self._forget_threads()
                    self._render()
                elif since and status in (400, 422):
                    self._cursor = 0
                    self.load()
                    return
                elif since and self.history is history and (status in (0, 408, 429) or 500 <= status < 600):
                    if not self._retry_step:
                        self.feedback.emit("Showing saved messages. Matty will check again shortly.")
                    self._catchup.start((3000, 10000, 30000, 60000)[self._retry_step])
                    self._retry_step = min(self._retry_step + 1, 3)
                    self._complete_replies()
                    return
                if not ahead:
                    self.feedback.emit(error)
                self._complete_replies()
                return
            if ahead and (self.history is not history or not self._ahead.allowed()):
                self._complete_replies()
                return
            # Edits, deletions, grouped replies and changes to a sync cursor
            # require a fresh authoritative page. Never revive deleted rows.
            only_arrivals = not (since or root) and revision + len(arrivals) == self._timeline_revision
            if (not before and revision != self._timeline_revision and not only_arrivals) or (
                self.history and (self.history is not history or not current())
            ):
                # The cache changed or an edit or deletion arrived during the request.
                self.load(before, ahead=ahead)
                return
            records = data.get("posts") or {}
            # Changed while this answer was on its way.
            for pid, p in arrivals.items():
                held = records.get(pid)
                if (
                    p
                    and isinstance(held, dict)
                    and conv.number(p.get("update_at")) > conv.number(held.get("update_at"))
                ):
                    records[pid] = {**held, **{key: value for key, value in p.items() if value is not None}}
            if since:
                posts = merge_changes(self.raw.values(), records, cid, self._collapsed_threads)
                if posts is None:
                    self._cursor = 0
                    self.load()
                    return
            else:
                posts = postlist(data)
            if before and not any(p["id"] not in self.raw for p in posts):
                self._reached_start = True
                self.changed.emit()
                if not ahead:
                    self.feedback.emit("Beginning of conversation")
                self._complete_replies()
                return
            if before:
                # Deleted while this answer was on its way.
                posts = [p for p in posts if not {p["id"], p.get("root_id")} & self._deleted]
            if root and (data.get("posts") or {}).get(root):
                posts.append(data["posts"][root])
            fresh = {p["id"]: p for p in posts}
            if arrivals and not before:
                for pid in arrivals:
                    if pid in self.raw and pid not in records:
                        fresh[pid] = self.raw[pid]
                        parent = fresh[pid].get("root_id")
                        # A parent arriving on the socket already counts its
                        # replies. Only update a stale REST copy of a parent.
                        if parent in fresh and parent in records:
                            fresh[parent] = self._with_reply(fresh[parent], fresh[pid])
            for post in posts:
                self.outbox.acknowledge(post)
            self._page_came = True
            if not root:
                if not (before or since):
                    self._context, self._whole_threads = {}, set()
                if not before:
                    # Nothing is missing any more, up to now.
                    self._gap = None
                    self._asked_threads.intersection_update(self._awaited_threads)
                self._keep_threads(records)
                if not since:
                    # Mattermost sends the whole thread with a reply.
                    self._whole_threads.update(p["root_id"] for p in posts if p.get("root_id"))
            if before:
                # Overlapping rows retain their current socket data. Only
                # decorate new rows and replies whose parent just appeared.
                changed = fresh.keys() - self.raw.keys()
                self.raw = {**fresh, **self.raw}
            else:
                changed = {pid for pid, row in fresh.items() if self.raw.get(pid) != row}
                changed.update(self.raw.keys() - fresh.keys())
                if self._reached_start:
                    self._reached_start = False
                    self.changed.emit()
                self._has_previous = bool(data.get("prev_post_id")) or len(posts) >= PAGE
                self.raw = fresh
                if not root:
                    self._recent_pages.drop(cid)
                self._fresh_page = not (root or history or self._demo) and (
                    self._online or not self._synced
                )
                self._retry_step = 0
                if history and not root:
                    self._cursor = max(since, watermark(records.values()))
            self._render(changed=changed)
            if self._focus_post and not before:
                focus, self._focus_post = self._focus_post, ""
                if focus in self.raw:
                    self.focusPost.emit(focus)
                else:
                    self.feedback.emit("The linked message isn't in the loaded part of this thread.")
            if not self._demo:
                self._fetchUsers(
                    [p["user_id"] for p in posts]
                    + [
                        r["user_id"]
                        for p in posts
                        for r in (p.get("metadata") or {}).get("reactions") or []
                    ]
                )
                if not root:
                    self._cache(cid, self.raw.values())
                    self._complete_replies()
                if not ahead:
                    self.markViewed()
                if (
                    not root
                    and not before
                    and not since
                    and len(posts) >= PAGE
                    and self._posts
                    and self._ahead.allowed()
                ):
                    self.load(self._posts[0]["id"], ahead=True)

        if self._demo:
            posts = self._demoPosts.get(cid, [])
            if root:
                posts = [p for p in posts if p["id"] == root or p.get("root_id") == root]
            got({"posts": {p["id"]: p for p in posts}}, "")
        else:
            self._loading = True
            self.changed.emit()
            path = (
                f"/posts/{root}/thread?skipFetchThreads=false&collapsedThreads=true&direction=down&perPage=200"
                if root
                else self._postpath(cid, since) + ("&before=" + quote(before, safe="") if before else "")
            )
            self.req("GET", path, got)

    def _forget_threads(self):
        # Posts outside the loaded window of a conversation whose replies are in it. Never rows.
        self._context = {}
        self._whole_threads, self._mended_threads = set(), set()
        self._asked_threads, self._awaited_threads, self._failed_threads = set(), {}, set()
        self._gap = None
        self._deleted = set()
        self._quotes = Quotes()

    def _lose_touch(self):
        """What came after the newest post here may be missing, until a page or a thread arrives."""
        if self._gap is None:
            self._gap = max((conv.number(p.get("create_at")) for p in self.raw.values()), default=0)
        self._mended_threads = set()
        # An answer that is on its way may be too old.
        self._asked_threads, self._awaited_threads = set(), {}

    def _keep_threads(self, records):
        """Keep what replies can stand under, from posts that came along with them."""
        gone = {pid for pid, p in records.items() if isinstance(p, dict) and p.get("delete_at")}
        self._deleted |= gone
        for pid in gone:
            self._context.pop(pid, None)
        for pid, p in records.items():
            # An answer sent before a deletion or a change can come after it.
            if isinstance(p, dict) and pid not in self._deleted and p.get("id") == pid:
                held = self._context.get(pid, {})
                if conv.number(held.get("update_at")) <= conv.number(p.get("update_at")):
                    self._context[pid] = {key: p.get(key) for key in THREAD_FIELDS}

    def _has_whole(self, root, at):
        """Whether all of a thread is here that was written before this time."""
        if self._gap is not None and at > self._gap:
            return root in self._mended_threads
        # The rows are one stretch up to the newest post: a thread that begins in it is all there.
        return root in self._whole_threads or root in self.raw

    def _complete_replies(self, again=True):
        """Ask for what the lines above the replies lack: threads that did not come along, and names."""
        if self._rootId or self._demo or self._page_request is not None:
            return
        gen = self._gen
        if again:
            self._asked_threads -= self._failed_threads
            self._failed_threads = set()
        rows = [row for row in reversed(self._posts) if "replyWords" in row]
        self._fetchUsers([row["replyWriter"] for row in rows])
        # Somebody in the part that isn't here may have written the same words.
        missing = dict.fromkeys(
            row["root_id"]
            for row in rows
            if (not row["replyTo"] or row["quotedPost"])
            and not self._has_whole(row["root_id"], conv.number(row["create_at"]))
        )
        room = 20 - len(self._awaited_threads)
        for root in [root for root in missing if root not in self._asked_threads][: max(0, room)]:
            self._asked_threads.add(root)
            token = self._awaited_threads[root] = object()

            def got(data, error, status=0, *_, root=root, token=token):
                if gen != self._gen or self._awaited_threads.get(root) is not token:
                    return
                del self._awaited_threads[root]
                if not error:
                    self._whole_threads.add(root)
                    self._mended_threads.add(root)
                    self._keep_threads(data.get("posts") or {})
                    self._render()
                    self._fetchUsers([row["replyWriter"] for row in self._posts if "replyWords" in row])
                elif status in (0, 408, 429) or status >= 500:
                    # Asked for again with the next page or reply, not at once.
                    self._failed_threads.add(root)
                # One can fail by itself. A server that has enough to do is left alone.
                if not self._awaited_threads and len(self._failed_threads) < 3:
                    self._complete_replies(again=False)

            self.req("GET", f"/posts/{root}/thread", got)

    def _answered(self, post):
        """What a reply in the main chat stands under: the words it quotes, or else the first post."""
        root = post.get("root_id")
        if not root or self._rootId or not conv.valid_id(root):
            return {}
        if split(said(post)):
            quoted, certain, words, below = self._quotes.source(post)
            certain = certain and self._has_whole(root, conv.number(post.get("create_at")))
        else:
            quoted, certain, words, below = self.raw.get(root) or self._context.get(root), True, "", None
        if not quoted or quoted.get("delete_at") or quoted.get("channel_id") != self._channelId:
            # The words of a quote stay in the message if nobody here wrote them.
            return NOT_FOUND
        writer = quoted.get("user_id")
        return {
            "replyWriter": writer if certain and isinstance(writer, str) else "",
            "replyWords": excerpt(words or said(quoted)),
            "quotedPost": quoted["id"] if words else "",
            "ownWords": below,
        }

    def _drawn(self, post, body=None, **options):
        """A post as a row, and whether that is all of it. One strange post must not hide the others."""
        try:
            return decorate(post, self.users, self.flagged, body, self._custom, **options), True
        except Exception:
            return plain_row(post, self.users, self.flagged), False

    def _name_thread(self, row):
        """Add the current names and faces of the people in the thread of a row."""
        if "replyWords" in row:
            writer = row["replyWriter"] and display(self.users.get(row["replyWriter"], {}))
            row["replyTo"] = " · ".join(filter(None, (writer, row["replyWords"])))
        if row.get("reply_count") and not self._rootId:
            # Status updates can mutate the directory in place. Keep the
            # previous model's faces independent until dataChanged is sent.
            row["faces"] = [
                dict(self.users.get(person["id"], person))
                for person in (row.get("participants") or [])[:4]
                if isinstance(person, dict) and conv.valid_id(person.get("id"))
            ]

    def _render(self, arrival="", *, changed=None):
        # Page merges and socket events have a known dependency set. Reuse
        # Markdown, card and media work for unchanged rows. A full render
        # still runs for an emoji, flag or settings change.
        prior = {r["id"]: r for r in self._posts if not r.get("localOnly")} if changed is not None else {}
        previews = self._settings["linkPreviews"]
        items = sorted(self.raw.values(), key=lambda p: p.get("create_at", 0))
        if self._collapsed_threads and not self._rootId:
            items = [p for p in items if not p.get("root_id")]
        out = []
        rendered = {}
        self._quotes.read({**self._context, **self.raw}.values())
        divider = False
        for p in items:
            text = said(p)
            try:
                answered = self._answered(p)
            except Exception:
                # The words above a reply come from another post, and must not hide this one.
                answered = NOT_FOUND
            cached = prior.get(p["id"])
            if (
                cached is not None
                and p["id"] not in changed
                and p.get("root_id") not in changed
                and cached.get("ownWords") == answered.get("ownWords")
            ):
                # A shallow copy keeps the previous Qt model snapshot intact
                # while the divider and author grouping are recomputed below.
                row = cached.copy()
                if answered:
                    row.update(answered)
                    self._name_thread(row)
            else:
                row, whole = self._drawn(
                    p, self._html.get(text), link_previews=previews, own_words=answered.get("ownWords")
                )
                if not whole:
                    text = ""
                row["localOnly"] = False
                if row.get("clip") or row.get("plan"):
                    row["shareOwner"] = self.plugin.shareOwner
                row.update(answered)
                self._name_thread(row)
            if text:
                rendered[text] = row["body"]
            row["newDivider"] = bool(
                self._unread_since
                and p.get("create_at", 0) > self._unread_since
                and counts_for(p, self._myId)
                and not divider
            )
            divider = divider or row["newDivider"]
            row["grouped"] = bool(
                not row["newDivider"]
                and out
                and out[-1]["user_id"] == p["user_id"]
                and p["create_at"] - out[-1]["create_at"] < 300000
            )
            out.append(row)
        self._html = rendered
        # Local rows are presentation only. They never enter raw, the cache,
        # pagination cursors, or read receipts.
        for item in self.outbox.rows(self._channelId, self._rootId):
            row, _ = self._drawn(item.post(), link_previews=False)
            row.update(localOnly=True, sendError=item.error, inlineGifs=[], grouped=False, newDivider=False)
            out.append(row)
        if self._posts != out:
            self._posts = out
            if self.atEnd:
                self._reading.follow(out)
            else:
                self._reading.refresh(out, self._myId, self._rootId, arrival)
            self.timeline.emit()

    @Slot(int, str, result=int)
    def unreadBelow(self, index, key):
        return self._reading.below(self._posts, index, key)

    @Slot(bool, bool)
    def visibleState(self, chat, end):
        if end and not self.atEnd:
            self._reading.follow(self._posts)
        self.visibleChat, self.atEnd = chat, end
        self.markViewed()

    @Slot()
    def markViewed(self):
        if (
            self._demo
            or not self._signedIn
            or not self._channelId
            or not self.window
            or not self.window.isActive()
            or not self.atEnd
            or not self.visibleChat
            or not self._posts
            or self._loading
            # The rows can be the saved ones, while what came since is still missing.
            or not self._page_came
            or self._catchup.isActive()
        ):
            return
        newest = self._last_delivered()
        if not newest:
            return
        latest = newest["id"]
        stamp = conv.number(newest.get("create_at"))
        if latest == self._viewed or (self._rootId and not stamp):
            return
        self._viewed = latest
        cid = self._channelId
        account = self._active
        root = self._rootId
        if self._rootId:
            # Never mark replies newer than the visible snapshot as read.
            generation = self._gen

            def read_thread(data, error, status=0, *_):
                # It is 404 for a thread that the reader does not follow. Only Matty knows it as unread.
                if error and status != 404:
                    if self._active is account and self._gen == generation and self._viewed == latest:
                        self._viewed = ""
                elif account:
                    account.seen(cid, root, stamp)

            self.req("PUT", self._thread_path() + "/read/" + str(stamp), read_thread)
        else:
            inline = not self._collapsed_threads

            def done(data, err, *_):
                if err:
                    if account is self._active and cid == self._channelId and self._viewed == latest:
                        self._viewed = ""
                    return
                if (
                    account is self._active
                    and cid == self._channelId
                    and self._viewed == latest
                    and not self._rootId
                    and self._posts
                    and self._last_delivered().get("id") == latest
                ):
                    if account:
                        account.seen(cid, "", stamp, inline=inline, delivered=True)
                    self._last_seen[cid] = stamp

            self.req(
                "POST",
                "/channels/members/me/view",
                done,
                {"channel_id": cid, "collapsed_threads_supported": True},
            )

    def _last_delivered(self):
        return next((p for p in reversed(self._posts) if not p.get("localOnly")), {})

    def receive(self, event, data):
        if event.startswith("custom_ceo.villa.matty_"):
            self.plugin.event(event, data)
        self.extras.event(event, data)

        if event in ("posted", "post_edited", "post_deleted", "ephemeral_message"):
            p = decoded(data.get("post"))
            if not conv.valid_id(p.get("id")) or not conv.valid_id(p.get("channel_id")):
                return
            if event == "post_deleted":
                p["delete_at"] = clock()
            elif event == "ephemeral_message":
                p["type"] = "system_ephemeral"
            if event == "posted":
                # A WebSocket reconnect may replay the last event.
                if duplicate(self._recent_events, p["id"]):
                    return
                self._latest(p)
            self.updatePost(p, fresh=event == "posted")
            if event == "posted" and p.get("user_id") != self._myId:
                self._alert(p, data)
        elif event in ("reaction_added", "reaction_removed"):
            reaction = decoded(data.get("reaction"))
            self._reaction(reaction, event == "reaction_added")
        elif event == "status_change" and data.get("user_id") in self.users:
            person = self.users[data["user_id"]]
            if person.get("status") != data.get("status"):
                person["status"] = data.get("status")
                self._people(status_user=data["user_id"])
        elif (
            event == "typing"
            and self._settings["showTyping"]
            and data.get("channel_id") == self._channelId
            and data.get("user_id") != self._myId
        ):
            self._typing = display(self.users.get(data.get("user_id"), {})) + " is typing…"
            self.changed.emit()
            self.typingTimer.start()
        elif event in (
            "sidebar_category_created",
            "sidebar_category_deleted",
            "sidebar_category_updated",
            "sidebar_category_order_updated",
        ):
            self._categoryEditor.refresh()
        elif event in (
            "channel_updated",
            "channel_member_updated",
            "channel_created",
            "channel_deleted",
            "direct_added",
            "group_added",
            "user_added",
            "user_removed",
        ):
            if event in ("user_added", "user_removed"):
                cid = data.get("channel_id")
                if conv.valid_id(cid):
                    self._rosters.pop(cid, None)
                else:
                    self._rosters.clear()
                if (
                    event == "user_removed"
                    and cid == self._channelId
                    and data.get("user_id") in self._memberIds
                ):
                    self._memberIds.remove(data["user_id"])
                    self._sort_members()
                    self.roster.emit()
            if event == "channel_deleted" or (
                event == "user_removed" and data.get("user_id") == self._myId
            ):
                cid = data.get("channel_id")
                if conv.valid_id(cid):
                    self._forget_conversation(cid)
                    self._channels = [channel for channel in self._channels if channel["id"] != cid]
                    if cid == self._channelId:
                        self._close_lost_channel()
                    else:
                        self.navigation.emit()
            if not self._memberships.isActive():
                self._memberships.start()
        elif event == "license_changed":
            # The settings that people get depend on it, and nothing else tells which.
            self._read_config()
        elif event == "user_updated":
            user = decoded(data.get("user"))
            if user.get("id"):
                self._know([user])
                self._people()

    def _latest(self, post):
        """Direct messages are listed by their last post, whoever wrote it and wherever we are."""
        channel = next((c for c in self._channels if c["id"] == post["channel_id"]), None)
        stamp = conv.number(post.get("create_at"))
        if channel and conv.is_direct(channel) and stamp > conv.number(channel.get("last_post_at")):
            channel["last_post_at"] = stamp
            self.navigation.emit()

    def _alert(self, post, data, account=None):
        account = account or self._active
        if (
            not account
            or account in self._closing
            or post.get("delete_at")
            or str(post.get("type", "")).startswith("system_")
            or post.get("user_id") == account.api.my_id
        ):
            return
        cid, root = post.get("channel_id"), post.get("root_id") or ""
        if (
            not conv.valid_id(cid)
            or not conv.valid_id(post.get("id"))
            or (root and not conv.valid_id(root))
        ):
            return
        collapsed = self._collapsed_threads
        shown = self._rootId == root if self._rootId else not (root and collapsed)
        if (
            account.active
            and shown
            and cid == self._channelId
            and self.visibleChat
            and self.atEnd
            and self.window
            and self.window.isActive()
        ):
            return
        mention = conv.mentioned(data.get("mentions"), account.api.my_id)
        listed = next((c for c in self._channels if c["id"] == cid), None) if account.active else None
        channel = listed or account.channels.get(cid, {})
        team = (
            data.get("team_id")
            or channel.get("team_id")
            or (self._teamId if account.active else account.team)
        )
        if not conv.valid_id(team):
            team = ""
        direct = data.get("channel_type") in ("D", "G") or conv.is_direct(channel)
        muted = channel.get("muted", False)
        personal = mention or (direct and self._settings["notifyAllDms"])
        stamp = conv.number(post.get("create_at"))
        thread = root if collapsed else ""
        if not thread:
            account.latest[cid] = post["id"]
        if mention or not muted:
            account.note_unread(
                post["id"],
                unreads.Event(
                    cid,
                    root,
                    stamp,
                    team,
                    mention,
                    direct,
                    str(data.get("channel_display_name") or "")[:160],
                ),
            )
            if personal:
                self._arrived(account, cid, thread, mention)

        def unmuted():
            # Asking the server first takes a moment. The message can be gone or read by then.
            if personal or post["id"] not in account.unreads or account in self._closing:
                return
            if not direct or self._settings["notifyAll"]:
                self._arrived(account, cid, thread, False)
            if self._tells_all():
                name = data.get("channel_display_name") or channel.get("display_name") or ""
                room = "" if direct else "# " + (_short(name) or "Channel")
                self._pass(account, post, data, team, room)

        # Every direct message mentions its reader, also in a muted conversation.
        account.hear(cid, bool(mention or direct), channel.get("muted", False if listed else None), unmuted)
        if channel and not thread:
            channel["unread"] = True
            channel["unreadCount"] = conv.number(channel.get("unreadCount")) + 1
            channel["mentions"] = conv.number(channel.get("mentions")) + int(mention)
            channel["last_post_at"] = stamp
            if account.active:
                self._count_revision[cid] = object()
                self._counts.pop(cid, None)
            else:
                account.read_revision[cid] = object()
        if account.active:
            if not direct:
                for entry in self._teams:
                    if entry["id"] == team:
                        if thread:
                            entry["threadCount"] = max(1, conv.number(entry.get("threadCount")))
                            entry["threadMentions"] = conv.number(entry.get("threadMentions")) + int(
                                mention
                            )
                        else:
                            entry["unread"] = entry.get("unread") or not muted
                            entry["mentions"] = conv.number(entry.get("mentions")) + int(mention)
            self.navigation.emit()
        if self._settings["notifications"] and personal and (mention or not muted):
            self._tell(account, post, data, team)

    def _arrived(self, account, cid, thread, mention):
        """Show a banner inside Matty once the unread rows are up to date."""
        key = unreads.key(account, cid, thread)
        self._pending_unread[key] = mention or self._pending_unread.get(key, False)
        self._unread_timer.start()

    def _tells_all(self):
        """Whether the desktop also shows a message for nobody in particular.

        In front, Matty has a banner for it, except where a server is chosen.
        """
        banner = self._signedIn and self._settings["activityBanners"]
        return (
            self._settings["notifications"]
            and self._settings["notifyAll"]
            and not (banner and self.window and self.window.isActive())
        )

    def _pass(self, account, post, *rest):
        """Show a message for nobody in particular. A channel gets one a second, with its newest message."""
        key = account.serial, post["channel_id"]
        if key in self._passing:
            self._passing[key] = account, post, *rest
            return
        self._passing[key] = None
        QTimer.singleShot(1000, self, lambda: self._passed(key))
        self._tell(account, post, *rest, passing=True)

    def _passed(self, key):
        waiting = self._passing.pop(key, None)
        if not waiting:
            return
        account, post = waiting[:2]
        # The message can be gone or read by now, and Matty can be in front.
        if (
            post["id"] in account.unreads
            and not account.closed
            and account not in self._closing
            and self._tells_all()
        ):
            self._pass(*waiting)

    def _tell(self, account, post, data, team, room="", passing=False):
        """Hand a message to the desktop's notifications."""
        cid, root, stamp = post["channel_id"], post.get("root_id") or "", conv.number(post.get("create_at"))
        preview = self._settings["previews"]
        title = (_short(data.get("sender_name") or "") or "Mattermost") if preview else "Matty"
        body = str(post.get("message") or "Attachment")[:200] if preview else "New message"
        account.record(cid, root, post["id"], stamp, passing)
        fields = (html.escape(body), cid, root, post["id"], team, float(stamp))
        if account.active:
            self.notify.emit(title, body, cid)
            self.notification.emit(html.escape(title), *fields)
        if preview:
            # The server comes first. It is the only part that the reader chose, and the end is cut off
            # where the desktop has little room.
            title = " · ".join(filter(None, (self.accountName(account.site), room, title)))
        # A title is plain text. Only the body is markup.
        self.serverNotification.emit(account.serial, title, *fields)

    def _open_destination(self, team, channel, thread):
        if not self._teams:
            self._landing = (team, channel, thread)
        elif team and team != self._teamId and any(t["id"] == team for t in self._teams):
            self._select_team(team, (channel, thread))
        elif not self._channels:
            self._destination = (channel, thread)
        else:
            self._open(channel, thread)

    @Slot(str, result=bool)
    def foregroundSession(self, serial):
        return bool(self._active and self._active.serial == serial)

    @Slot(str, str, str, str, str, str, str, float)
    def serverAction(self, serial, action, channel, root, post, text, team, shown_at):
        # The serial is scoped to one sign-in. URLs, usernames and post IDs
        # can all be reused after a sign-out or on an unrelated server.
        account = next((a for a in self._accounts.values() if a.serial == serial), None)
        if account and account.user and account not in self._closing:
            self._act(account, account.request, action, channel, root, post, text, team, shown_at)

    def notificationAction(self, action, channel, root, post, text, team="", shown_at=0):
        if self._active:
            self._act(self._active, self.req, action, channel, root, post, text, team, shown_at)

    def _contains_credential(self, text):
        return (
            looks_like_token(text)
            or (self.api.token and self.api.token in text)
            or any(a.api.token and a.api.token in text for a in self._accounts.values())
        )

    def _act(self, account, request, action, channel, root, post, text, team, shown_at):
        if (
            self._demo
            or self._template
            or self.api.offline
            or not conv.valid_id(channel)
            or not conv.valid_id(post)
            or (root and not conv.valid_id(root))
        ):
            return
        uid = account.api.my_id
        team = team or (self._teamId if account.active else account.team)

        def result(data, error, *_):
            if error:
                self.feedback.emit(
                    error if account.active else "Notification action failed on " + account.name
                )

        if action == "reply":
            if not text.strip() or self._contains_credential(text):
                self.feedback.emit("Empty messages and credentials cannot be posted.")
                return
            request(
                "POST",
                "/posts?set_online=false",
                result,
                {
                    "channel_id": channel,
                    "root_id": root,
                    "message": text,
                    "pending_post_id": conv.reply_id(account.site, uid, channel, root, post, text),
                },
            )
        elif action == "read":
            stamp = int(shown_at) if 0 < shown_at < 2**53 else 0
            alert = account.alerts.get(post)
            # Never broaden a thread-only read after a settings change or
            # when a stale action no longer has a matching notification.
            inline = bool(
                alert
                and alert.channel == channel
                and alert.root == root
                and alert.inline
                and not self._collapsed_threads
            )
            read_root = "" if inline else root

            def marked(data, error, status=0, *_):
                # The server keeps no read state for a thread that the reader does not follow.
                if error and not (read_root and status == 404):
                    result(data, error)
                    return
                account.seen(channel, read_root, stamp, post, inline=inline)
                if account.active and not read_root and account.latest.get(channel) == post:
                    if stamp:
                        self._last_seen[channel] = stamp

            if read_root:
                if not conv.valid_id(team):
                    self.feedback.emit("The notification's team is unavailable.")
                    return
                request(
                    "PUT", f"/users/{uid}/teams/{team}/threads/{read_root}/read/{stamp or clock()}", marked
                )
                return

            def read(data, error, status=0, *_):
                if status == 404:
                    request(
                        "POST",
                        "/channels/members/me/view",
                        marked,
                        {"channel_id": channel, "collapsed_threads_supported": True},
                    )
                else:
                    marked(data, error)

            request("POST", f"/channels/members/{uid}/mark_read", read, [channel])
        elif action == "open":
            self._activate(account, (team, channel, root if self._collapsed_threads else ""))

    def _clear_typing(self):
        self._typing = ""
        self.changed.emit()

    @staticmethod
    def _with_reply(parent, reply):
        people = parent.get("participants") or []
        if not any(isinstance(user, dict) and user.get("id") == reply["user_id"] for user in people):
            people = [{"id": reply["user_id"]}, *people[:3]]
        return dict(parent, reply_count=conv.number(parent.get("reply_count")) + 1, participants=people)

    def updatePost(self, p, *, fresh=False):
        """Take in a post as it is now. A fresh one has only just been written."""
        if not p.get("id"):
            return
        if p.get("delete_at"):
            self.outbox.forget(p.get("channel_id"), p["id"])
        if self.outbox.acknowledge(p):
            self.changed.emit()
        # What is saved stays true when a post is added. Opening the channel asks for all that came since.
        added = fresh and not p.get("delete_at")
        if p.get("channel_id") != self._channelId:
            self._recent_pages.drop(p.get("channel_id"))
            if not added:
                self._drop_history(p.get("channel_id"), p["id"] if p.get("delete_at") else None)
            return
        pid = p["id"]
        changed_at = conv.number(p.get("update_at"))
        if not p.get("delete_at"):
            if conv.number(self.raw.get(pid, {}).get("update_at")) > changed_at:
                # A plugin can change a post before the server tells that it was written.
                if any(row.get("localOnly") for row in self._posts):
                    # This may have been the one that was on its way.
                    self._render(changed=set())
                return
            self._deleted.discard(pid)
        # Pending page refreshes and open threads can leave a recent page
        # in memory. An event supersedes it even if the user switches away.
        self._recent_pages.drop(self._channelId)
        self._timeline_revision += 1
        # The rows are one stretch. A change to a post before the oldest of them does not add that one.
        # While there are none and no page has come, it is not known what else there is.
        written_at = conv.number(p.get("create_at"))
        beside = (
            pid not in self.raw
            and not (self._rootId or p.get("delete_at"))
            and (p.get("edit_at") or changed_at > written_at)
            and (
                written_at < min(conv.number(row.get("create_at")) for row in self.raw.values())
                if self.raw
                else not (fresh or self._page_came)
            )
        )
        new = pid not in self.raw and not beside
        if (
            self._page_request is not None
            and len(self._page_request) < PAGE
            and new
            and (not p.get("root_id") or not self._collapsed_threads)
            and not p.get("delete_at")
            and not p.get("edit_at")
        ):
            self._page_request[pid] = None
        if self.history and (p.get("delete_at") or p.get("edit_at") or not new):
            self.history.changed(self._channelId)
        if p.get("delete_at"):
            self.raw = {
                key: post for key, post in self.raw.items() if key != pid and post.get("root_id") != pid
            }
            self._deleted.add(pid)
            self._context.pop(pid, None)
            if self._demo:
                self._demoPosts[self._channelId] = [
                    v
                    for v in self._demoPosts[self._channelId]
                    if v["id"] != pid and v.get("root_id") != pid
                ]
        elif beside:
            self._keep_threads({pid: p})
            if self._page_request is not None:
                self._page_request[pid] = p
        elif not self._rootId or self._rootId in (pid, p.get("root_id")):
            if new and p.get("root_id") in self.raw:
                parent = p["root_id"]
                self.raw[parent] = self._with_reply(self.raw[parent], p)
            if self._demo and new:
                self._demoPosts.setdefault(self._channelId, []).append(p)
            self.raw[pid] = p
            self._fetchUsers([p["user_id"]])
        # A pending send already triggered its jump when it was queued.
        pending = p.get("pending_post_id")
        replacement = pending and any(row["id"] == pending and row.get("localOnly") for row in self._posts)
        changed = {pid}
        if new and p.get("root_id"):
            changed.add(p["root_id"])
        self._render(pid if new else "", changed=changed)
        if new and p.get("root_id"):
            self._complete_replies()
        if self._rootId and self.history:
            if not added:
                self._drop_history(self._channelId, pid if p.get("delete_at") else None)
        elif self.history:
            self._cache(self._channelId, self.raw.values())
        if (
            new
            and pid in self.raw
            and (self._rootId or not p.get("root_id") or self._settings["showThreadReplies"])
        ):
            if not replacement and not system_notice(p) and self._posts and self._posts[-1]["id"] == pid:
                self.newPost.emit(p.get("user_id") == self._myId)
            self.markViewed()

    @Slot(str)
    def draft(self, text):
        self.drafts[(self._channelId, self._rootId)] = text
        if (
            text
            and self._settings["sendTyping"]
            and not self._demo
            and self._channelId
            and time.monotonic() - self._last_type > 4
        ):
            if self._active:
                self._active.api.send(
                    "user_typing", {"channel_id": self._channelId, "parent_id": self._rootId}
                )
            self._last_type = time.monotonic()

    @Slot(result=str)
    def currentDraft(self):
        return self.drafts.get((self._channelId, self._rootId), "")

    @Slot(str)
    def sendGif(self, url):
        # A GIF is its own post. Never submit the user's draft or selections
        # simply because they picked a GIF.
        from .media import giphy_asset

        if (
            self._canGif
            and self._settings["sendGifsImmediately"]
            and giphy_asset(url)
            and not self._contains_credential(url)
        ):
            self._enqueue(f"![gif]({url})", standalone=True)

    def _enqueue(self, text, standalone=False):
        owner = self._active
        if self._quitting or not owner or owner.closed or owner in self._closing:
            return
        if not self._channelId or self._template:
            return
        if len(self.outbox.items) >= 64:
            self.feedback.emit(
                "Too many pending posts on this server. Retry or discard failed posts first."
            )
            return
        item = self.outbox.add(
            self._channelId,
            self._rootId,
            self._myId,
            text,
            [] if standalone else self._attachments,
            clock(),
            self._teamId,
        )
        if not standalone:
            self.drafts.pop(item.destination, None)
            self._attachments.clear()
        self._render()
        if standalone:
            self.newPost.emit(True)
        else:
            self.posted.emit()
        self.changed.emit()
        if not owner.online and owner.outbox.history:
            item.waiting = True
            item.error = "Queued until this server reconnects."
            self._render()
            self.changed.emit()
        else:
            self._deliver(owner, item, restore=not standalone)

    @Property(int, notify=changed)
    def unsentCount(self):
        return sum(bool(p.error) for p in self.outbox.items.values())

    @Slot()
    def reviewUnsent(self):
        if self._active:
            item = next((p for p in self.outbox.items.values() if p.error), None)
            if item:
                self._open_destination(item.team, item.channel, item.root)

    def _drain(self, owner):
        box = owner.outbox
        if (
            self._quitting
            or owner.closed
            or owner in self._closing
            or not owner.online
            or not box.history
            or box.inflight
            or self._accounts.get(owner.site) is not owner
        ):
            return
        item = next((p for p in box.items.values() if p.waiting), None)
        if item and item.author == owner.api.my_id:
            item.waiting = False
            item.error = ""
            box.inflight = item.key
            if owner.active:
                self._render()
                self.changed.emit()
            self._deliver(owner, item)

    def _deliver(self, owner, item, restore=False):
        def result(post, error, status=0, *_):
            box = owner.outbox
            if box.inflight == item.key:
                box.inflight = ""
                if not owner.closed:
                    QTimer.singleShot(0, owner, lambda: self._drain(owner))
            # A socket echo, refresh, channel removal or sign-out may have
            # already settled this post while the HTTP response was in flight.
            if owner.closed or owner in self._closing or box.items.get(item.key) is not item:
                return
            current = owner.active and item.destination == (self._channelId, self._rootId)
            if (
                not error
                and isinstance(post, dict)
                and conv.valid_id(post.get("id"))
                and item.matches(post)
            ):
                box.discard(item.key)
                if owner.active:
                    self.updatePost(post, fresh=True)
            else:
                item.error = error or "No delivery confirmation from the server."
                # Preserve the existing correction workflow on a definite
                # refusal. A newer draft or attachment always takes priority.
                if (
                    restore
                    and current
                    and status in (400, 403, 413, 422)
                    and not self.currentDraft()
                    and not self._attachments
                    and not self._sending
                ):
                    box.discard(item.key)
                    self.drafts[item.destination] = item.message
                    self._attachments.extend(item.uploads)
                    self.draftRestored.emit(item.message)
                    self.feedback.emit(item.error)
                if current:
                    self._render()
                elif not owner.active:
                    self.feedback.emit(f"{owner.name} · A message could not be sent.")
            if owner.active:
                self.changed.emit()

        owner.request("POST", "/posts", result, item.payload())

    @Slot(str, bool)
    def resolvePost(self, key, retry):
        if self._quitting:
            return
        item = self.outbox.items.get(key)
        if not (
            item
            and item.error
            and self._active
            and not self._active.closed
            and self._active not in self._closing
            and item.destination == (self._channelId, self._rootId)
        ):
            return
        if retry:
            if self._contains_credential(item.message):
                self.feedback.emit(
                    "This looks like a token. Discard the message and use the sign-in field."
                )
                return
            item.waiting = False
            item.error = ""
            self._deliver(self._active, item)
        else:
            self.outbox.discard(key)
        self._render()
        self.changed.emit()

    @Slot(str, str)
    def send(self, message, edit):
        if self._quitting or self._sending or not self._channelId:
            return
        if not (message.strip() or self._attachments):
            return
        if edit and (reason := self.editReason(edit)):
            self.feedback.emit(reason)
            return
        if self._contains_credential(message):
            self.feedback.emit("This looks like a token. Use the plugin unlock or sign-in field.")
            return
        if any(not f.get("id") for f in self._attachments):
            self.feedback.emit("Wait for uploads to finish.")
            return
        if not self._demo and not edit and not message.startswith("/"):
            self._enqueue(message)
            return
        cid, root = self._channelId, self._rootId
        self._sending = True
        self.changed.emit()

        def sent(post, error, *_):
            self._sending = False
            if error:
                self.feedback.emit(error)
            else:
                if not edit:
                    self.drafts.pop((cid, root), None)
                    self._uploads.setdefault((cid, root), []).clear()
                if post:
                    self.updatePost(post)
                if (cid, root) == (self._channelId, self._rootId):
                    self.posted.emit()
            self.changed.emit()

        if edit:
            if self._demo:
                self.raw[edit].update(message=message, edit_at=clock())
                sent(self.raw[edit], "")
            else:
                self.req("PUT", f"/posts/{edit}/patch", sent, {"message": message})
        elif message.startswith("/"):
            if self._demo:
                sent(None, "Slash commands need a server.")
            else:
                self.extras.execute(message, root, lambda err: sent(None, err))
        else:
            payload = {
                "message": message,
                "channel_id": cid,
                "root_id": root,
                "file_ids": [f["id"] for f in self._attachments],
            }
            payload["pending_post_id"] = self._myId + ":" + str(clock())
            sent(dict(payload, id=secrets.token_hex(8), create_at=clock(), user_id=self._myId), "")

    @Slot(str, str)
    def postAction(self, pid, action):
        p = self.raw.get(pid)
        if not p:
            return

        def done(data, error, *_):
            if error:
                self.feedback.emit(error)
                return
            if action == "delete":
                self.updatePost(dict(p, delete_at=clock()))
            elif action == "pin":
                p["is_pinned"] = not p.get("is_pinned")
            elif action == "save":
                self.flagged.symmetric_difference_update({pid})
            elif action == "unread":
                cid = p["channel_id"]
                self._count_revision[cid] = object()
                self._counts.pop(cid, None)
                self._last_seen[cid] = max(0, conv.number(p.get("create_at")) - 1)
                for channel in self._channels:
                    if channel["id"] == cid:
                        channel["unread"] = True
                self.navigation.emit()
            self._render()

        if action in ("copy", "link"):
            team = next((t["name"] for t in self._teams if t["id"] == self._teamId), "")
            QGuiApplication.clipboard().setText(
                p["message"] if action == "copy" else f"{self._site}/{team}/pl/{pid}"
            )
            self.feedback.emit("Copied to clipboard")
        elif self._demo:
            done({}, "")
        elif action == "delete":
            self.req("DELETE", f"/posts/{pid}", done)
        elif action == "pin":
            self.req("POST", f"/posts/{pid}/" + ("unpin" if p.get("is_pinned") else "pin"), done)
        elif action == "save":
            delete = pid in self.flagged
            self.req(
                "POST" if delete else "PUT",
                f"/users/{self._myId}/preferences" + ("/delete" if delete else ""),
                done,
                [{"user_id": self._myId, "category": "flagged_post", "name": pid, "value": "true"}],
            )
        elif action == "unread":
            self.req(
                "POST",
                f"/users/{self._myId}/posts/{pid}/set_unread",
                done,
                {"collapsed_threads_supported": True},
            )

    def _reaction(self, r, add):
        self._recent_pages.reaction(r.get("post_id"))
        p = self.raw.get(r.get("post_id"))
        if not p:
            return
        meta = p.get("metadata") or {}
        entries = [
            v
            for v in meta.get("reactions") or []
            if (v["user_id"], v["emoji_name"]) != (r["user_id"], r["emoji_name"])
        ]
        if add:
            entries.append(r)
        p["metadata"] = dict(meta, reactions=entries)
        # An older REST response must not erase a reaction received during
        # the request. Older-page overlaps already retain current rows.
        self._timeline_revision += 1
        self._render(changed={p["id"]})

    @Slot(str, str)
    def react(self, pid, name):
        if pid not in self.raw:
            return
        r = {"emoji_name": name, "post_id": pid, "user_id": self._myId}
        add = not any(
            v["user_id"] == self._myId and v["emoji_name"] == name
            for v in (self.raw[pid].get("metadata") or {}).get("reactions") or []
        )

        def done(data, error, *_):
            if error:
                self.feedback.emit(error)
            else:
                if add:
                    self.noteEmoji(name)
                self._reaction(r, add)

        if self._demo:
            done({}, "")
        elif add:
            self.req("POST", "/reactions", done, r)
        else:
            self.req("DELETE", f"/users/{self._myId}/posts/{pid}/reactions/" + quote(name, safe=""), done)

    @Slot(str, result=str)
    def resultAuthor(self, uid):
        return display(self.users[uid]) if uid in self.users else ""

    @Slot(str, str, result="QVariantMap")
    def face(self, uid, name):
        """Somebody whom only the plugin names, as an avatar needs them. roster says when more is known."""
        known = self.users.get(uid, {})
        return {"id": uid, "nickname": name, "last_picture_update": known.get("last_picture_update", 0)}

    @Slot(str, result="QVariantMap")
    def known(self, uid):
        """What there is of somebody already, in this channel or not."""
        return self.users.get(uid, {})

    @Slot(str, result=str)
    def resultPresence(self, uid):
        return self.users.get(uid, {}).get("status") or ""

    def _directory_presence(self, gen):
        people = {u["id"]: u for u in self._results[:60]}
        if self._demo or not people:
            return
        for uid, user in people.items():
            self.users.setdefault(uid, {}).update(user)

        def loaded(rows, error, *_):
            if gen is not self._search or error or not isinstance(rows, list):
                return
            for entry in rows:
                uid = entry.get("user_id") if isinstance(entry, dict) else None
                if not conv.valid_id(uid) or uid not in people or uid not in self.users:
                    continue
                if entry.get("status") in PRESENCE:
                    self.users[uid]["status"] = entry["status"]
            # Keep the focused recipient in place when presence arrives.
            self._sort_members()
            self.roster.emit()

        self.req("POST", "/users/status/ids", loaded, list(people))

    @Slot(str, str)
    def search(self, mode, query):
        # A new workspace must never reuse the previous one's search token.
        gen = self._search = object()
        scope = self._channelId if mode == "channelSearch" else ""
        generation = self._gen
        self._searchError = ""
        self._results = []
        self._searching = True
        self.resultsChanged.emit()

        def got(data, error, *_):
            if gen is not self._search:
                return
            self._searching = False
            if scope and (scope != self._channelId or generation != self._gen):
                self.resultsChanged.emit()
                return
            if error:
                self._searchError = error
                self.feedback.emit(error)
            elif mode == "channels":
                # The public directory omits private channels we already belong to.
                rooms = {c["id"]: c for c in self._channels if c.get("type") == "P"}
                for room in data or []:
                    if isinstance(room, dict) and conv.valid_id(room.get("id")):
                        rooms[room["id"]] = room
                term = query.strip().casefold()
                for room in rooms.values():
                    if room.get("delete_at") or room.get("type") not in ("P", "O"):
                        continue
                    if room.get("team_id", self._teamId) != self._teamId:
                        continue
                    if not isinstance(room.get("display_name"), str):
                        continue
                    labels = (str(room.get(k) or "") for k in ("display_name", "name", "purpose"))
                    if term in " ".join(labels).casefold():
                        self._results.append(room)
                self._results.sort(key=lambda c: str(c.get("display_name") or c.get("name")).casefold())
            elif mode in ("people", "teams", "direct"):
                term = query.strip().casefold()
                for p in data or []:
                    if not isinstance(p, dict) or not conv.valid_id(p.get("id")) or p.get("delete_at"):
                        continue
                    fields = ("display_name", "username", "first_name", "last_name", "nickname", "status")
                    if any(not isinstance(p.get(k, ""), str) for k in fields):
                        continue
                    if mode == "people" and not p.get("username"):
                        continue
                    labels = (p.get("display_name", ""), p.get("username", ""), display(p))
                    if term in " ".join(labels).casefold():
                        self._results.append(p)
                if mode == "people":
                    self._directory_presence(gen)
            elif mode in ("threads", "unreadThreads"):
                self._results = [
                    dict(
                        t["post"],
                        unreadReplies=conv.number(t.get("unread_replies")),
                        unreadMentions=conv.number(t.get("unread_mentions")),
                        reply_count=conv.number(t.get("reply_count", t["post"].get("reply_count"))),
                        participants=[u for u in (t.get("participants") or []) if isinstance(u, dict)][:4],
                        last_reply_at=conv.number(t.get("last_reply_at")),
                    )
                    for t in data.get("threads") or []
                    if isinstance(t, dict)
                    and isinstance(t.get("post"), dict)
                    and (mode != "unreadThreads" or t.get("unread_replies"))
                ]
            else:
                self._results = postlist(data)
                if mode in ("mentions", "saved", "pinned"):
                    self._results.sort(key=lambda p: conv.number(p.get("create_at")), reverse=True)
            if mode in (
                "mentions",
                "threads",
                "unreadThreads",
                "saved",
                "pinned",
                "search",
                "channelSearch",
            ):
                self._results = [
                    p
                    for p in self._results
                    if conv.valid_id(p.get("id"))
                    and conv.valid_id(p.get("channel_id"))
                    and (not scope or p["channel_id"] == scope)
                    and (not p.get("root_id") or conv.valid_id(p["root_id"]))
                    and not p.get("delete_at")
                ]
                # The pinned endpoint can return more than one normal page.
                # Keep every result, but bound the additional name lookup.
                self._fetchUsers(
                    p["user_id"] for p in self._results[:60] if conv.valid_id(p.get("user_id"))
                )
            self.resultsChanged.emit()

        if mode == "mentions":
            # Match Android's current-team search. A draft or previous search term
            # must never become part of this generated query.
            name = self._me.get("username")
            if not (
                self._signedIn
                and conv.valid_id(self._teamId)
                and isinstance(name, str)
                and re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", name)
            ):
                got({}, "Select a team to see your mentions.")
                return
            query = "@" + name
        elif mode == "channelSearch":
            # Keep raw DM and group slugs out of the editable text, and never
            # let an extra search operator broaden the displayed conversation.
            name = self._channel.get("name")
            if not (
                self._signedIn
                and conv.valid_id(scope)
                and conv.valid_id(self._teamId)
                and conv.valid_id(name)
            ):
                got({}, "Select a conversation to search.")
                return
            query = query.strip()
            if not query:
                got({}, "")
                return
            if not self._demo:
                query = f"in:{name} {query}"

        if mode == "direct":
            got([c for c in self._channels if conv.is_direct(c)], "")
        elif self._demo:
            if mode in ("channels", "people", "teams"):
                got(
                    {"channels": self._channels, "people": list(self.users.values()), "teams": self._teams}[
                        mode
                    ],
                    "",
                )
            else:
                items = [
                    p for v in self._demoPosts.values() for p in v if query.lower() in p["message"].lower()
                ]
                if mode in ("mentions", "threads", "unreadThreads", "search"):
                    channels = {c["id"] for c in self._channels}
                    items = [p for p in items if p["channel_id"] in channels]
                if mode == "saved":
                    items = [p for p in items if p["id"] in self.flagged]
                if mode == "pinned":
                    items = [p for p in items if p.get("is_pinned") and p["channel_id"] == self._channelId]
                got(
                    {
                        "posts": {p["id"]: p for p in items},
                        "threads": [{"post": p} for p in items if p.get("reply_count")],
                    },
                    "",
                )
        elif mode == "people":
            self.req(
                "POST", "/users/search", got, {"term": query, "team_id": self._teamId, "limit": 60}
            ) if query else self.req("GET", "/users?per_page=60", got)
        elif mode == "channels":
            self.req("GET", f"/teams/{self._teamId}/channels?page=0&per_page=200", got)
        elif mode == "teams":
            self.req("GET", "/teams?page=0&per_page=100", got)
        elif mode in ("threads", "unreadThreads"):
            unread_only = str(mode == "unreadThreads").lower()
            self.req(
                "GET",
                f"/users/{self._myId}/teams/{self._teamId}/threads?extended=true&deleted=false&per_page=60&unread={unread_only}",
                got,
            )
        elif mode == "saved":
            self.req("GET", f"/users/{self._myId}/posts/flagged?per_page=60", got)
        elif mode == "pinned":
            self.req("GET", f"/channels/{self._channelId}/pinned", got)
        elif query.strip():
            self.req(
                "POST",
                f"/teams/{self._teamId}/posts/search",
                got,
                {"terms": query, "is_or_search": False, "page": 0, "per_page": 60},
            )
        else:
            got({}, "")

    @Slot(str, str)
    def result(self, kind, key):
        row = next((r for r in self._results if r["id"] == key), None)
        if not row:
            return
        if kind == "direct":
            self._open(key)
        elif kind == "people":
            self.users.setdefault(key, {}).update(row)
            self.showProfile.emit(self.users[key], False)
        elif kind == "channels":
            if any(c["id"] == key for c in self._channels):
                self.finderFinished.emit("")
                self._open(key)
            else:
                done = self._finder_callback()
                self.req(
                    "POST",
                    f"/channels/{key}/members",
                    lambda d, e, *_: done(row, e),
                    {"user_id": self._myId},
                )
        elif kind == "teams":
            if any(t["id"] == key for t in self._teams):
                self.selectTeam(key)
            else:

                def joined(data, error, *_):
                    if error:
                        self.feedback.emit(error)
                    else:
                        self._teams.append(row)
                        self.selectTeam(key)

                self.req("POST", f"/teams/{key}/members", joined, {"team_id": key, "user_id": self._myId})
        else:
            self._open(row["channel_id"], row.get("root_id") or key, key)

    def _addChannel(self, data, error, *_):
        if error:
            self.feedback.emit(error)
        else:
            if not any(c["id"] == data["id"] for c in self._channels):
                self._channels.append(data)
            self._open(data["id"])
            self._sync()

    @Slot()
    def cancelFinder(self):
        # A submitted POST may still succeed, but it must not navigate away
        # from a newer search, channel, account or team.
        self._search = object()
        self._searching = False

    def _finder_callback(self):
        search, generation = self._search, self._gen

        def done(data, error, *_):
            if search is not self._search:
                return
            if generation != self._gen:
                self.finderFinished.emit("Your conversation changed. Reopen this list to refresh it.")
            elif (
                error
                or not isinstance(data, dict)
                or not conv.valid_id(data.get("id"))
                or data.get("type") not in ("D", "G", "O", "P")
                or not isinstance(data.get("display_name"), str)
                or data.get("team_id") not in ("", None, self._teamId)
                or data.get("delete_at")
            ):
                self.finderFinished.emit(error or "Invalid conversation returned by the server.")
            else:
                self.finderFinished.emit("")
                self._addChannel(data, "")

        return done

    @Slot(str, bool)
    @Slot(str, bool, str)
    def createChannel(self, title, private, purpose=""):
        title, purpose = title.strip(), purpose.strip()
        if not self._signedIn or not conv.valid_id(self._teamId):
            return self.finderFinished.emit("Select a team to create a channel.")
        if not title or len(title) > 64 or len(purpose) > 250:
            return self.finderFinished.emit("Enter a name of 1–64 characters and a purpose of up to 250.")
        name = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].rstrip("-")
        # Keep the display name intact for scripts without an ASCII slug.
        if len(name) < 2:
            name = "channel-" + secrets.token_hex(5)
        payload = {
            "team_id": self._teamId,
            "name": name,
            "display_name": title,
            "purpose": purpose,
            "type": "P" if private else "O",
        }
        done = self._finder_callback()
        if self._demo:
            if any(c["id"] == name for c in self._channels):
                return self.finderFinished.emit("That channel name is already in use.")
            done(dict(payload, id=name), "")
        else:
            self.req("POST", "/channels", done, payload)

    @Slot(str)
    def direct(self, uid):
        """Open the conversation with somebody. The server makes a new one first, and directAnswered tells when."""
        self._direct_wish = None
        existing = next((c["id"] for c in self._channels if c.get("peer") == uid), None)
        if existing:
            self.directAnswered.emit(True)
            self._open(existing)
        elif self._demo:
            self.directAnswered.emit(True)
            self._addChannel(
                dict(id="dm" + uid, name=uid, display_name=display(self.users[uid]), type="D", peer=uid), ""
            )
        else:
            wish, generation = object(), self._gen
            self._direct_wish = wish

            def made(data, error, *_):
                # Whoever went elsewhere in the meantime stays there. It is in the list all the same.
                if wish is not self._direct_wish:
                    return
                self._direct_wish = None
                opens = not error and generation == self._gen
                self.directAnswered.emit(opens)
                if opens or error:
                    self._addChannel(data, error)

            self.req("POST", "/channels/direct", made, [self._myId, uid])

    @Slot()
    def stayHere(self):
        """Whatever was asked for before no longer comes in front: a conversation, or what a link leads to."""
        self._direct_wish = self._link_lookup = None

    @Slot(LIST)
    def group(self, uids):
        uids = list(dict.fromkeys(uid for uid in uids if conv.valid_id(uid) and uid != self._myId))
        if not self._signedIn or not uids or (self._demo and any(uid not in self.users for uid in uids)):
            return self.finderFinished.emit("Choose a recipient.")
        done = self._finder_callback()
        if len(uids) == 1:
            uid = uids[0]
            if self._demo or any(c.get("peer") == uid for c in self._channels):
                self.finderFinished.emit("")
                self.direct(uid)
            else:
                self.req("POST", "/channels/direct", done, [self._myId, uid])
        elif self._demo:
            names = ", ".join(self.resultAuthor(uid) for uid in uids)
            done(
                dict(
                    id=secrets.token_hex(8),
                    name="group",
                    display_name=names,
                    type="G",
                    participants=[self._myId, *uids],
                ),
                "",
            )
        else:
            self.req("POST", "/channels/group", done, [self._myId, *uids])

    @Slot(str)
    def mention(self, name):
        self.focusComposer.emit("@" + name + " ")

    def _local_path(self, text):
        """Resolve only this server's routes, including installations under a subpath."""
        if not self._site or text.startswith("//") or re.search(r"[\x00-\x20\\\x7f]", text):
            return ""
        try:
            link = urlsplit(text)
            if text.startswith("/"):
                return link.path
            if not link.netloc or not link.scheme:
                return ""
            origin = normalize(f"{link.scheme}://{link.netloc}")
            absolute = origin + link.path
            return absolute[len(self._site) :] if absolute.startswith(self._site + "/") else ""
        except ValueError:
            return ""

    def _permalink(self, team, pid):
        # Never pass the linked URL to the authenticated transport. Only the
        # validated ID is used, and a delayed response cannot move another chat.
        account, generation = self._active, self._gen
        lookup = self._link_lookup = object()

        def received(post, error, *_):
            if self._link_lookup is not lookup or self._active is not account or self._gen != generation:
                return
            self._link_lookup = None
            if error or not isinstance(post, dict) or post.get("id") != pid or post.get("delete_at"):
                self.feedback.emit(error or "This message is no longer available.")
                return
            cid, root = post.get("channel_id"), post.get("root_id") or pid
            if not conv.valid_id(cid) or not conv.valid_id(root):
                self.feedback.emit("Invalid message destination.")
                return
            if any(c["id"] == cid for c in self._channels):
                self._open(cid, root, pid)
                return
            tid = next((t["id"] for t in self._teams if t.get("name") == team), "")
            if tid and tid != self._teamId:
                self._select_team(tid, (cid, root, pid))
                return
            self.feedback.emit("You don't have access to the linked conversation.")

        self.req("GET", f"/posts/{pid}", received)

    @Slot(str)
    @Slot(str, bool)
    def openPostLink(self, text, aside=False):
        """A user activated a displayed destination in a post. Aside is the chat of a stream."""
        self.openLink(text, direct_player=True, aside=aside)

    @Slot(str)
    def openLink(self, text, *, direct_player=False, aside=False):
        if self._template:
            return
        self._link_lookup = None
        if text.startswith("matty:#"):
            # A post can supply its own Markdown link. Only accept one tag,
            # never an arbitrary search expression, URL or server identifier.
            tag = unquote(text[7:])
            if self._signedIn and re.fullmatch(TAG_NAME, tag):
                self.searchHashtag.emit("#" + tag)
            return
        if text.startswith("matty:@"):
            if text[6:].lower() in BROADCASTS:
                return
            name = text[7:].lower()
            found = next(
                (u for u in self.users.values() if (u.get("username") or "").lower() == name), None
            )
            if found:
                self.showProfile.emit(found, aside)
            elif not self._demo:
                lookup = self._link_lookup = object()

                def known(user, error, *_):
                    if self._link_lookup is not lookup:
                        return
                    self._link_lookup = None
                    self.feedback.emit(error) if error else self.showProfile.emit(user, aside)

                self.req("GET", "/users/username/" + quote(name, safe=""), known)
            return
        if text.startswith("matty:~"):
            found = next((c for c in self._channels if c["name"] == text[7:]), None)
            if found:
                self._open(found["id"])
            return
        if self._signedIn and not self._demo:
            path = self._local_path(text)
            if re.fullmatch(POST_PATH, path):
                _, team, _, pid = path.split("/")
                self._permalink(team, pid)
                return
            target = re.fullmatch(r"/([A-Za-z0-9_-]{1,64})/(channels/[\w-]+|messages/@[\w.-]+)", path)
            if target:
                kind, name = target[2].split("/")
                if kind == "messages":
                    self.openLink("matty:" + name, aside=aside)
                    return
                if any(t["id"] == self._teamId and t.get("name") == target[1] for t in self._teams):
                    channel = next((c for c in self._channels if c.get("name") == name), None)
                    if channel:
                        self._open(channel["id"])
                        return
            match = re.fullmatch(r"/plug/ceo\.villa\.(?:matty|villanet)/(clip|plan)/([\w-]+)", path)
            if match:
                self.showPanel.emit(*match.groups())
                return
        if players := self._link_players(text):
            # Defer the first prompt until it can name the actual destination.
            # Closing the workspace or clicking a newer link cancels the old one.
            lookup = self._link_lookup = object()
            waiting = set(players)

            def checked(name):
                self._player_checked(name)
                waiting.discard(name)
                if self._link_lookup is not lookup:
                    return
                # Those that come first decide. A later one doesn't keep the link waiting.
                found = next((n for n in players if n in waiting or self._installed(n)), "")
                if found in waiting:
                    return
                self._link_lookup = None
                # The fixed players accept only canonical addresses of sites that they
                # name. Browser and disposable-qube requests keep their confirmation.
                if direct_player and found and self.linkApp(text) == found and self._fixed(found, text):
                    self.launch(text)
                else:
                    self._external_link(text)

            for name in players:
                PLAYERS[name].available(partial(checked, name))
                if not PLAYERS[name].checking():
                    checked(name)
            return
        self._external_link(text)

    def _external_link(self, text):
        if self._settings["confirmLinks"]:
            self.linkRequest.emit(text)
        else:
            self.launch(text)

    @Property(MAP, notify=playersChanged)
    def playerStatus(self):
        """Whether each app is installed or missing. Empty while nobody has looked."""
        return dict(self._player_status)

    def _installed(self, name):
        return self._player_status[name] == "installed"

    def _player_checked(self, name):
        status = "installed" if PLAYERS[name].available() else "missing"
        if self._player_status[name] != status:
            self._player_status[name] = status
            self.playersChanged.emit()

    def _local_players(self):
        return not (self._template or self._demo or self._settings["disposableLinks"])

    @Slot()
    def checkPlayers(self):
        if self._local_players():
            for name, player in PLAYERS.items():
                player.available(partial(self._player_checked, name), refresh=True)

    def _taken_by(self, text):
        """Every app that could open a link, installed or not."""
        if not self._local_players():
            return []
        url = QUrl(text, QUrl.ParsingMode.StrictMode)
        return [name for name, player in PLAYERS.items() if player.destination(url)]

    def _link_players(self, text):
        """The apps that a link opens in by itself. The first that is installed gets it."""
        able = self._taken_by(text)
        if "Spotify" in able:
            return ["Spotify"] if self._settings["useSpotify"] else []
        chosen = self._settings["youTubeApp"]
        if video := opentubex.site(QUrl(text, QUrl.ParsingMode.StrictMode)):
            return able if video.media and self._settings["useOpenTubeX"] else []
        return [name for name in able if chosen in ("Automatic", name)]

    @staticmethod
    def _fixed(name, text):
        """Whether an app takes this link to a site that Matty knows, not to somebody's server."""
        video = opentubex.site(QUrl(text, QUrl.ParsingMode.StrictMode)) if name == "OpenTubeX" else None
        return not video or video.known

    @Slot(str, result=str)
    def linkApp(self, text):
        """The app that opens a link by itself. Empty for the browser."""
        return next((name for name in self._link_players(text) if self._installed(name)), "")

    @Slot(str)
    def checkLinkApps(self, text):
        """Look again for the apps that a menu can offer for this link."""
        for name in self._taken_by(text):
            PLAYERS[name].available(partial(self._player_checked, name))

    @Slot(LIST, result=str)
    def appLink(self, links):
        """The one link of a message that an app can open. Empty when there are more."""
        able = [link for link in dict.fromkeys(links) if self._taken_by(link)]
        return able[0] if len(able) == 1 else ""

    @Slot(str, result=LIST)
    def linkApps(self, text):
        """The other ways to open a link, for its menu. Browser stands for the browser."""
        usual = self.linkApp(text)
        others = [name for name in self._taken_by(text) if name != usual and self._installed(name)]
        return others + ["Browser"] if usual else others

    @Slot(str, str)
    def openLinkIn(self, text, app):
        """Somebody picked one of linkApps for a link, or a button that names the site itself."""
        self._link_lookup = None
        if app != "Browser" and app not in self.linkApps(text):
            return
        if self._settings["confirmLinks"] and (app == "Browser" or not self._fixed(app, text)):
            self.linkChoice.emit(text, app)
        else:
            self.launch(text, app)

    def _player_result(self, name, ok):
        if not ok:
            self._player_checked(name)
            self.feedback.emit(f"{name} could not open this link. Check Voice and video in Settings.")

    @Property(QObject, constant=True)
    def qubes(self):
        if not hasattr(self, "_qubes"):
            self._qubes = QubeOpener(self)
        return self._qubes

    @Slot(str)
    @Slot(str, str)
    def launch(self, text, app=""):
        url = QUrl(text, QUrl.ParsingMode.StrictMode)
        if (
            self._template
            or self._demo
            or not url.isValid()
            or url.scheme() not in ("https", "http")
            or not url.host()
            or url.userInfo()
        ):
            self.feedback.emit("Only web links can be opened in an online session.")
            return
        if self._settings["disposableLinks"]:
            self.qubes.open_url(url)
        elif (app := app or self.linkApp(text)) in PLAYERS:
            if not PLAYERS[app].launch(url, lambda ok: self._player_result(app, ok)):
                self._player_result(app, False)
        else:
            with portal_links():
                opened = QDesktopServices.openUrl(url)
            if not opened:
                self.feedback.emit("No web browser found.")

    def _paste_context(self):
        return self.api.epoch, self._gen, self._site, self._myId, self._channelId, self._rootId

    def _can_upload(self):
        return (
            not self._quitting
            and self._signedIn
            and self._active not in self._closing
            and not (self._demo or self._template or self.api.demo or self.api.offline)
            and bool(self._channelId)
        )

    @Slot(result=MAP)
    def previewPaste(self):
        self._paste = None
        context = self._paste_context()
        try:
            prepared = prepare(
                QGuiApplication.clipboard().mimeData(), len(self._attachments), desktop_files.received
            )
        except Unnamed as exc:
            self._choose_named(exc.args[0])
            return {"handled": True}
        except (ValueError, OSError) as exc:
            self.feedback.emit(str(exc))
            return {"handled": True}
        if prepared is None:
            return {}
        if not self._can_upload() or self._sending or context != self._paste_context():
            self.feedback.emit("File sharing requires an active server conversation.")
            return {"handled": True}
        files, preview = prepared
        self._paste = context, files
        return dict(
            handled=True,
            names=[item.name for item in files],
            preview=preview,
            destination=self._channel.get("display_name") or self._channelId,
            thread=bool(self._rootId),
            site=self._site,
        )

    @Slot()
    def cancelPaste(self):
        self._paste = None

    @Slot()
    def confirmPaste(self):
        pending, self._paste = self._paste, None
        if not pending or not self._can_upload() or self._sending:
            return
        context, files = pending
        if context != self._paste_context():
            return
        if len(files) + len(self._attachments) > MAX_FILES:
            self.feedback.emit(LIMIT_MESSAGE)
            return
        for item in files:
            if context != self._paste_context():
                return
            try:
                self._upload_bytes(item.name, item.source())
            except (ValueError, OSError) as exc:
                self.feedback.emit(str(exc))

    def _dialogs_changed(self):
        self.choosingChanged.emit()

    def _can_attach(self):
        if not self._can_upload():
            self.feedback.emit("File sharing requires an active server conversation.")
        elif len(self._attachments) >= MAX_FILES:
            self.feedback.emit(LIMIT_MESSAGE)
        else:
            return True
        return False

    def _attach(self, files, error, context):
        """Add what the person picked to the conversation that was open then."""
        if files and (context != self._paste_context() or not self._can_upload() or self._sending):
            return self.feedback.emit("Conversation changed. Attach your files again.")
        if len(files) + len(self._attachments) > MAX_FILES:
            return self.feedback.emit(LIMIT_MESSAGE)
        for file in files:
            try:
                item = reviewed(file)
                self._upload_bytes(item.name, item.source())
            except (ValueError, OSError) as exc:
                self.feedback.emit(str(exc))
        if error:
            self.feedback.emit(error)

    @Slot()
    def chooseAttachments(self, folder=""):
        if not self._can_attach():
            return
        context = self._paste_context()

        def chosen(files, error):
            self._attach(files, error, context)
            self.attachmentsChosen.emit()

        desktop_files.choose("attachments", chosen, folder)

    def _choose_named(self, path):
        """The other program told only the names. The person has to confirm them in the desktop's dialog."""
        self.feedback.emit("Choose the files again to attach them.")
        self.chooseAttachments(str(Path(path).parent))

    @Slot(MAP)
    def pickMedia(self, style):
        """The picker for a remote control. It is a program of its own, so give it Matty's colors."""
        if not self._can_attach():
            return
        context = self._paste_context()

        def chosen(files, other, error):
            self._attach(files, error, context)
            if other and not error:
                self.chooseAttachments()
            else:
                self.attachmentsChosen.emit()

        desktop_files.pick(style, len(self._attachments), chosen)

    @Slot(str, LIST)
    def dropFiles(self, key, urls):
        """A drag carries a one-time key for its files. Matty never opens them by name."""
        key = key.rstrip("\0")
        if not self._can_attach():
            return
        names = [url.toLocalFile() for url in urls if url.isLocalFile() and not url.host()]
        if not key:
            if names:
                self._choose_named(names[0])
            else:
                self.feedback.emit("Drop local files only.")
            return
        try:
            files, error = desktop_files.received(key, dropped=True)
        except ValueError as exc:
            files, error = [], str(exc)
        self._attach(files, error, self._paste_context())

    def _avif_photos(self):
        """The person's switch counts only while this server tests AVIF and this computer can write it."""
        return self._settings["avifPhotos"] and self.plugin.avifPhotos and avif_ready()

    def _avif_sent(self, webp, avif, seconds):
        change = abs(round(100 * (1 - avif / webp)))
        if avif < webp:
            difference = f"{change}% smaller" if change else "hardly smaller"
        else:
            difference = (f"{change}% larger" if change else "no smaller") + ", so the WebP was sent"
        self._avifResult = (
            f"Last photo made both ways: {webp / 1024:.0f} KiB as WebP, {avif / 1024:.0f} KiB as AVIF ({difference}), "
            f"{abs(seconds):.1f} s {'less' if seconds < 0 else 'longer'} to make."
        )
        self.prefs.emit()

    def _upload_bytes(self, name, file):
        items = self._attachments
        disk = isinstance(file, Attachment)
        size = file.expected[2] if disk else len(file)
        if not disk and size > MAX_UPLOAD:
            raise ValueError(over_limit(MAX_UPLOAD))
        if len(items) >= MAX_FILES:
            raise ValueError(LIMIT_MESSAGE)
        item = {"name": name, "pending": secrets.token_hex(16), "size": size, "progress": -1}
        limit = effective_limit(getattr(self, "_server_file_limit", None))
        previews = hasattr(self, "_upload_previews")
        webp = previews and self.plugin.takes("image/webp", "photos")
        avif = previews and self._avif_photos()
        if disk or size >= WORKER_THRESHOLD or avif or (recording_type(file[:16]) and previews):
            item["preparing"] = True
            items.append(item)
            self._upload_previews.prepare(items, item, file, limit, webp, avif)
            self.changed.emit()
            return
        name, mime, file = prepare_upload(name, file, Event(), limit, webp=webp)
        items.append(item)
        Client._post_upload(self, self._channelId, items, item, name, mime, file)

    def _post_upload(self, channel, items, item, name, mime, file):
        boundary = item["pending"]
        if item["size"] and len(file) * 8 <= item["size"] * 7:
            item["saved"] = min(99, round(100 * (1 - len(file) / item["size"])))
        item.update(name=name, size=len(file), preparing=False)
        if len(file) >= LARGE_FILE:
            # Let Qt stream multipart framing instead of concatenating several full-sized copies.
            body = QHttpMultiPart(QHttpMultiPart.FormDataType)
            body.setBoundary(boundary.encode())
            target = QHttpPart()
            target.setRawHeader(b"Content-Disposition", b'form-data; name="channel_id"')
            target.setBody(channel.encode())
            body.append(target)
            part = QHttpPart()
            part.setRawHeader(
                b"Content-Disposition", f'form-data; name="files"; filename="{name}"'.encode()
            )
            part.setRawHeader(b"Content-Type", mime.encode())
            part.setBody(file)
            body.append(part)
        else:
            body = b"".join(
                (
                    (
                        f'--{boundary}\r\nContent-Disposition: form-data; name="channel_id"\r\n\r\n{channel}\r\n'
                        f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: {mime}\r\n\r\n'
                    ).encode(),
                    file,
                    f"\r\n--{boundary}--\r\n".encode(),
                )
            )
        previews = getattr(self, "_upload_previews", None)
        if previews:
            previews.add(items, item, mime, file)

        def done(data, err, status=0, *_):
            if item not in items or (previews and boundary not in previews.jobs):
                return
            infos = data.get("file_infos") if isinstance(data, dict) else None
            info = infos[0] if isinstance(infos, list) and infos else None
            if err or not isinstance(info, dict) or not conv.valid_id(info.get("id")):
                items.remove(item)
                if previews:
                    previews.cancel(boundary)
                self.feedback.emit(
                    "The server or its proxy rejected this file as too large (HTTP 413)."
                    if status == 413
                    else err or "Upload failed."
                )
            else:
                item.update(id=info["id"], progress=100)
                if sizes := item.pop("avif", None):
                    self._avif_sent(*sizes)
                if previews:
                    previews.completed(boundary)
            self.changed.emit()

        reply = self.req(
            "POST",
            "/files",
            done,
            body,
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary},
        )
        if previews:
            previews.track(boundary, reply)
        self.changed.emit()

    @Slot(int)
    def removeUpload(self, index):
        if 0 <= index < len(self._attachments):
            item = self._attachments.pop(index)
            self._upload_previews.cancel(item.get("pending"))
            self.changed.emit()

    @Slot(str, str)
    def download(self, key, name):
        """Ask where to save an attachment, then load it."""
        if not re.fullmatch(r"[a-zA-Z0-9]+", key):
            return
        owner = self.api.epoch, self._site, self._myId

        def chosen(saving, error):
            if error:
                self.feedback.emit(error)
            if saving is None:
                return
            if owner != (self.api.epoch, self._site, self._myId):
                saving.cancel()
                self.feedback.emit("Account changed. Save the attachment again.")
                return

            def done(data, error, *_):
                if error:
                    saving.cancel()
                    self.feedback.emit(error)
                else:
                    self._save_file(saving, data, "Attachment saved.")

            self.req("GET", "/files/" + key, done, raw=True, media=True)

        desktop_files.save("attachment", filename(name), chosen)

    @Property(QObject, constant=True)
    def channelAdmin(self):
        if not hasattr(self, "_channel_admin"):
            from .channel_admin import ChannelAdmin

            self._channel_admin = ChannelAdmin(self)
        return self._channel_admin
