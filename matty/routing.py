"""One join path for the plugin's voice panel and the workspace channel list."""

from PySide6.QtCore import Property, QObject, Signal, Slot

from .config import address, fingerprint


class PanelVoice(QObject):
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
        self._retry = None
        self._password_needed = False
        self._username = ""
        self._from_panel = False
        self._panel_target = None
        self.bridge.changed.connect(self._sync)
        self.bridge.rosterChanged.connect(self._sync)
        mumble.changed.connect(self._sync)
        mumble.credentialsNeeded.connect(self._credentials)
        client.userData.connect(self._sync)
        client.prefs.connect(self._sync)
        client.sessionEnded.connect(self._reset)
        self._sync()

    host = Property(str, lambda s: s._profile[2] if s._profile else "", notify=changed)
    direct = Property(
        bool, lambda s: bool(s.host and not s._override and not s.bridge.active), notify=changed
    )
    canJoin = Property(bool, lambda s: s._can_join(), notify=changed)
    mismatch = Property(bool, lambda s: s.mumble.active and not s._matches(), notify=changed)

    def _matches(self):
        return bool(
            self.host and self.mumble.endpoint == (*address(self.host), fingerprint(self._profile[3]))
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
        self._override = False
        self._username = ""
        self._password_needed = False
        self._from_panel = False
        self._panel_target = None
        self.cancel()
        self.changed.emit()

    def _sync(self):
        site = self.client.site
        cfg = next((v for v in self.client.servers if v["url"] == site), {})
        profile = (site, self.client.myId, cfg.get("mumble", ""), cfg.get("sha256", ""))
        if self._profile != profile:
            was_panel = self._from_panel
            self._profile = profile
            self._reset()
            if was_panel and self.mumble.active:
                self.mumble.leave()
        if self.mumble.active:
            self._override = False
        else:
            self._from_panel = False
        # A manual tree move has its own destination. Only panel-selected
        # targets are bound to the plugin's filtered, live room list.
        if self._panel_target and (
            not self.mumble.active
            or (self.mumble.destination and self._panel_target is not self.mumble.destination)
            or (not self.mumble.destination and self.mumble.channel != self._panel_target["number"])
        ):
            self._panel_target = None
        if self._from_panel and (
            not self.bridge.panelAllowed
            or (self._panel_target and self._room(self._panel_target["number"]) != self._panel_target)
        ):
            self._from_panel = False
            self.mumble.leave()
            self.client.feedback.emit("Voice access or the selected channel changed. Direct call ended.")
        if self._retry and (self._room(self._retry["number"]) != self._retry or not self._can_join()):
            self.cancel()
        if not self.client.settings["allowWebRTC"]:
            self._override = False
        self.changed.emit()

    @Slot(bool)
    def useBridge(self, value):
        if self.mumble.active or self.bridge.active:
            return
        self.cancel()
        self._override = bool(value and self.host and self.client.settings["allowWebRTC"])
        self.changed.emit()

    def _room(self, number):
        rows = [r for r in self.bridge.channels if r["number"] == number and number >= 0]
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
            self._credentials(number, room["name"], user)
            return
        self._connect(room, user, "")

    def _connect(self, room, user, password):
        self._from_panel = True
        self._panel_target = room
        self._username = user
        self.mumble.join(self.host, user, password, self._profile[3], room)
        if not self.mumble.active:
            self._from_panel = False
            self._panel_target = None

    def _credentials(self, number, name, user):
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
