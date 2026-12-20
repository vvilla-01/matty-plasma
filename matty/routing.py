"""One join path for the plugin's voice panel and the workspace channel list."""

from typing import NamedTuple

from PySide6.QtCore import Property, QObject, Signal, Slot

from .config import address, fingerprint


class _Profile(NamedTuple):
    site: str
    serial: str
    uid: str
    host: str
    pin: str

    def same_login(self, other):
        return (self.site, self.serial, self.uid) == (other.site, other.serial, other.uid)


class PanelVoice(QObject):
    """Keep the original call's controls and access checks separate from the visible panel."""

    changed = Signal()
    prompt = Signal(str, str)
    dismiss = Signal()

    def __init__(self, client, mumble):
        super().__init__()
        self.client = client
        self.bridge = client.voice
        self.mumble = mumble
        self._override = False
        self._profile = None
        self._owner = self._owner_bridge = None
        self._observed = set()
        self._attempt = None
        self._retry = None
        self._password_needed = False
        self._username = ""
        self._from_panel = False
        self._panel_target = None
        mumble.changed.connect(self._sync)
        mumble.credentialsNeeded.connect(self._credentials)
        client.userData.connect(self._sync)
        client.prefs.connect(self._sync)
        client.sessionEnded.connect(self._reset)
        if hasattr(client, "panelChanged"):
            client.panelChanged.connect(self._sync)
        if hasattr(client, "accountEnded"):
            client.accountEnded.connect(self._signed_out)
        self._sync()

    @Property(QObject, notify=changed)
    def call(self):
        if self._owner_bridge and self._owner_bridge.active:
            return self._owner_bridge
        return self.mumble

    @Property(str, notify=changed)
    def callSite(self):
        return self._owner.site if self._owner else ""

    @Property(str, notify=changed)
    def callName(self):
        if self._owner and hasattr(self.client, "accountName"):
            return self.client.accountName(self.callSite)
        return self.callSite

    host = Property(str, lambda s: s._profile.host if s._profile else "", notify=changed)
    direct = Property(
        bool, lambda s: bool(s.host and not s._override and not s.bridge.active), notify=changed
    )
    canJoin = Property(bool, lambda s: s._can_join(), notify=changed)

    @Property(bool, notify=changed)
    def mismatch(self):
        # The exact same Murmur endpoint and room can be advertised on two
        # different servers. Neither the host nor the room proves ownership.
        if self._owner and not self._owner.same_login(self._profile):
            return True
        return self.mumble.active and not self._matches(self._profile)

    def _matches(self, profile):
        return bool(
            profile.host and self.mumble.endpoint == (*address(profile.host), fingerprint(profile.pin))
        )

    def _can_join(self):
        api = self.client.api
        if (
            not self.client.signedIn
            or self.client.template
            or self.client.isDemo
            or api.offline
            or api.demo
        ):
            return False
        if not api.my_id or not api.token or api.base != self.client.site or self.mismatch:
            return False
        if self.direct:
            return self.bridge.panelAllowed and not self.mumble.busy
        return self.bridge.canJoin and not self.mumble.active and not self.bridge.busy

    def _reset(self):
        # Closing the workspace must dismiss its sign-in form, without
        # releasing the existing audio devices or changing any call state.
        self._override = False
        self._username = ""
        self._password_needed = False
        self.cancel()
        self.changed.emit()

    def _signed_out(self, serial):
        if self._owner and self._owner.serial == serial:
            self.call.leave()
        if self._profile.serial == serial:
            self._reset()

    def _endpoint(self, site):
        cfg = next((v for v in self.client.servers if v["url"] == site), {})
        return cfg.get("mumble", ""), cfg.get("sha256", "")

    def _observe(self):
        # Keep the originating plugin roster live while a different panel
        # is displayed. Once the call ends only the current panel is needed.
        watched = {self.bridge}
        if self._owner_bridge:
            watched.add(self._owner_bridge)
        for voice in self._observed - watched:
            voice.changed.disconnect(self._sync)
            voice.rosterChanged.disconnect(self._sync)
            voice.set_join_blocked(True)
        for voice in watched - self._observed:
            voice.changed.connect(self._sync)
            voice.rosterChanged.connect(self._sync)
        self._observed = watched
        self.mumble.bind_bridge(self._owner_bridge or self.bridge)

    def _sync(self):
        self.bridge = self.client.voice
        site = self.client.site
        active = getattr(self.client, "_active", None)
        profile = _Profile(site, active.serial if active else "", self.client.myId, *self._endpoint(site))
        if self._profile != profile:
            self._profile = profile
            self._reset()

        if self._owner_bridge and not (self.mumble.active or self._owner_bridge.active):
            self._owner = self._owner_bridge = None
            self._from_panel = False
            self._panel_target = None
        if not self._owner and (self.mumble.active or self.bridge.active):
            self._owner, self._owner_bridge = profile, self.bridge
        self._observe()
        if self.mumble.active:
            self._override = False
        # A manual tree move has its own destination. Only panel-selected
        # targets are bound to the plugin's filtered, live room list.
        # A reconnect reconstructs the room from the direct roster (including
        # hidden parents). Keep checking the original plugin target throughout.
        if (
            self._panel_target
            and not self.mumble.reconnecting
            and (
                not self.mumble.active
                or (self.mumble.destination and self._panel_target is not self.mumble.destination)
                or (not self.mumble.destination and self.mumble.channel != self._panel_target["number"])
            )
        ):
            self._panel_target = None
        if self.mumble.active and not self._direct_allowed():
            self.mumble.leave()
            self.client.feedback.emit(
                "Voice access, server or selected channel changed. Direct call ended."
            )
            return
        if self._owner_bridge and self._owner_bridge.active and not self.client.settings["allowWebRTC"]:
            self._owner_bridge.leave()
            return
        for voice in self._observed:
            voice.set_join_blocked(self.mumble.active or voice is not self.bridge or self.mismatch)
        if self._retry and (self._room(self._retry["number"]) != self._retry or not self._can_join()):
            self.cancel()
        if not self.client.settings["allowWebRTC"]:
            self._override = False
        self.changed.emit()

    def _direct_allowed(self):
        # A manually entered endpoint can differ from the saved one.
        # Only a call that used the saved address depends on its trust pin.
        if self._from_panel or self._matches(self._owner):
            if self._endpoint(self.callSite) != (self._owner.host, self._owner.pin):
                return False
        if not self._from_panel:
            return True
        if not self._owner_bridge.panelAllowed:
            return False
        target = self._panel_target
        return not target or self._room(target["number"], self._owner_bridge) == target

    @Slot(bool)
    def useBridge(self, value):
        if self.call.active:
            return
        self.cancel()
        self._override = bool(value and self.host and self.client.settings["allowWebRTC"])
        self.changed.emit()

    def _room(self, number, bridge=None):
        rows = [r for r in (bridge or self.bridge).channels if r["number"] == number and number >= 0]
        if len(rows) != 1 or not rows[0]["name"]:
            return None
        return {k: rows[0].get(k) for k in ("number", "name", "parent")}

    @Slot(int)
    def join(self, number):
        room = self._room(number)
        if not room or not self._can_join():
            self.client.feedback.emit("This channel is unavailable. Check the voice panel.")
            return
        if not self.direct:
            if self.bridge.connected:
                self.bridge.move(number)
            elif not self.bridge.active:
                self.bridge.join(number)
            return
        if self.mumble.connected:
            if self.mumble.matches(room) and self.mumble.channel != room["number"]:
                self._from_panel = True
                self._panel_target = room
            self.mumble.move_to(room)
            return
        user = self._username or self.client.me.get("username", "")
        if self._password_needed or not user:
            self._attempt = self._profile
            self._credentials(number, room["name"], user)
            return
        self._connect(room, user, "")

    def _connect(self, room, user, password):
        self._from_panel = True
        self._panel_target = room
        self._username = user
        self._attempt = self._profile
        self.mumble.join(self.host, user, password, self._profile.pin, room)
        if not self.mumble.active:
            self._from_panel = False
            self._panel_target = None

    def _credentials(self, number, name, user):
        # A rejection may arrive after the user switches accounts, even
        # after Mumble has closed the old socket and released its owner.
        if self._attempt and self._attempt != self._profile:
            return
        room = self._room(number)
        if not self.direct or not room or room["name"] != name or not self._can_join():
            return
        self._password_needed = True
        self._retry = room
        self.prompt.emit(name, user)

    @Slot(str, str)
    def authenticate(self, user, password):
        room = self._retry
        self.cancel()
        if room and self.direct and self._can_join() and self._room(room["number"]) == room:
            self._connect(room, user.strip(), password)

    @Slot()
    def cancel(self):
        self._retry = None
        self.dismiss.emit()
