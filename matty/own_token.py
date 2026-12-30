"""The bearer token that the server made for the reader's own stream. From Matty Plugin 4.15.

It is a password: whoever has it streams as the reader. The server is asked for
it only when the reader presses something that says so. It is here while the
open page shows it, or until it is copied, and nowhere else. It is never
logged, saved or put into an error, a notice or an address.
"""

import atexit
import re

from PySide6.QtCore import Property, QMimeData, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication
from shiboken6 import isValid

PATH = "/me/publish-key"
SHOW, NEW = PATH + "/show", PATH + "/new"
LONGEST = 60  # Seconds a token stays on screen at the most.
LOOK_MS = 500  # How often to see whether it still is on screen.
TOKEN = re.compile(r"[!-~]{1,2048}")
MARK = "x-kde-passwordManagerHint"
NEWS = "new"
UNREADABLE = "The server sent no bearer token this version can read."


def _map(value):
    return value if isinstance(value, dict) else {}


def offer(access):
    """What the server offers this reader: "make" a token, "show" the one it made, or nothing.

    Whatever an odd answer says, a token is made only for somebody without a
    stream and shown only to somebody with one.
    """
    word = _map(access.get("publishKey"))
    linked = access.get("access") == "linked"
    if word.get("made" if linked else "canMake") is not True:
        return ""
    return "show" if linked else "make"


def after_unlink(me):
    """What the reader will be without their stream, or nothing while that is not known."""
    if me.get("alsoMember") is True:
        return "member"
    let_in = me.get("alsoLetIn")
    return ("letIn" if let_in else "locked") if isinstance(let_in, bool) else ""


def secret(token):
    """For the clipboard. Plasma keeps nothing in its history that has this mark."""
    data = QMimeData()
    data.setText(token)
    data.setData(MARK, b"secret")
    return data


def copy(token):
    data = secret(token)
    QGuiApplication.clipboard().setMimeData(data)
    atexit.unregister(_let_go)
    atexit.register(_let_go, data)


def _let_go(data):
    """Take the token along. Qt would free it only after Python is gone, which crashes on some platforms."""
    if isValid(data) and QGuiApplication.instance():  # Not once something else was copied.
        QGuiApplication.clipboard().clear()


class OwnToken(QObject):
    changed = Signal()
    unlinkAsked = Signal(str)  # What the reader will be after it, from after_unlink.

    def __init__(self, plugin):
        super().__init__(plugin)
        self.plugin = plugin
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self._window, self._drawn = None, True
        self._look = QTimer(self, interval=LOOK_MS)
        self._look.timeout.connect(self._glance)
        self._made = self._replaced = False
        # Counts what the server was asked, and which of it was the last that the reader saw or copied.
        self._ticket = self._seen = 0
        self._new_link()
        self._forget()

    def _new_link(self):
        self._link = object()
        # What to say of a token the reader has not seen, though the server has given it out and says
        # no more of it: the page may be gone by then. One of the words of news.
        self._unseen = ""

    def _forget(self):
        # An answer still to come was for a page that is gone.
        self._ticket += 1
        self._put_away()
        self._asked = ""  # What the server is working on.
        self._copying = False
        self._told = ""
        self._unlinking = None

    def _put_away(self):
        self._timer.stop()
        self._look.stop()
        self._token, self._seconds = "", 0

    @Slot()
    def close(self):
        """The page is gone, or the server."""
        held = self._token or self._asked or self._told
        self._forget()
        if held:
            self.changed.emit()

    made = Property(bool, lambda self: self._made, notify=changed)
    # The token is another one than the reader last saw, or may be.
    replaced = Property(bool, lambda self: self._replaced or bool(self._unseen), notify=changed)
    # What there is to say of that: "new", "made" of one that the reader asked for, "unsure" if no
    # answer came to that, or nothing. The server says it only until it has given out the new one, or
    # in that very answer, and the page with the token for as long as it is open.
    news = Property(
        str, lambda self: self._unseen or (NEWS if self._replaced else self._told), notify=changed
    )
    busy = Property(bool, lambda self: bool(self._asked), notify=changed)
    token = Property(str, lambda self: self._token, notify=changed)

    def follow(self, access):
        """Something was heard about the reader's access."""
        made = offer(access) == "show"
        replaced = made and _map(access.get("publishKey")).get("replaced") is True
        if (made, replaced) == (self._made, self._replaced):
            return
        self._made, self._replaced = made, replaced
        if not made:
            self._new_link()
            self._forget()
        elif replaced:
            # It is the old one now, and so may be one that is on its way.
            if self._token:
                self._put_away()
            if self._asked == SHOW:
                self._asked = ""
                self._ask(SHOW)
        self.changed.emit()

    @Slot(QObject)
    def watch(self, window):
        """The window that shows the token."""
        self._window = window

    def _glance(self):
        """Hide the token once its window was not drawn for a while.

        Of a minimized window, Qt says nothing else on Wayland. A busy computer
        can be late with one picture, so it takes two looks.
        """
        window = self._window
        drawn = window is None or not isValid(window) or window.isExposed()
        if not (drawn or self._drawn):
            self.hide()
        self._drawn = drawn

    @Slot(int)
    def show(self, seconds):
        if self._made:
            self._seconds = min(seconds, LONGEST)
            self._ask(self._asked or SHOW)  # One that is on its way serves as well.

    @Slot(int)
    def renew(self, seconds):
        """The old token stops working, so it goes from the screen, and is not shown if it comes only now."""
        if self._made:
            self._put_away()
            self._seconds = min(seconds, LONGEST)
            self._ask(NEW)

    @Slot()
    def copy(self):
        """Without showing it."""
        if self._token:
            self._copied(self._token)
        elif self._made:
            self._copying = True
            self._ask(self._asked or SHOW)

    @Slot()
    def hide(self):
        # Also one that is on its way. If it is to be copied, it still is.
        self._put_away()
        self.changed.emit()

    def _copied(self, token):
        copy(token)
        self.plugin.notice.emit("Copied")

    def _ask(self, path):
        """Ask for the token. What it is wanted for is read when it comes, so that no press before is lost."""
        if self._asked == path:
            return
        self._asked = path
        self._ticket += 1
        ticket, link, replaced = self._ticket, self._link, self._replaced
        self.changed.emit()

        def answered(data, error, status, *_):
            if link is not self._link:
                return
            here = ticket == self._ticket
            copying, seconds = (self._copying, self._seconds) if here else (False, 0)
            if here:
                self._asked, self._copying, self._seconds = "", False, 0
            data = _map(data)
            token = data.get("token")
            if error or not isinstance(token, str) or not TOKEN.fullmatch(token):
                if not status:
                    # The server sees it through, whether or not its answer arrives.
                    lost = NEWS if replaced else "unsure" if path == NEW else ""
                    self._unseen = self._unseen or lost
                self.changed.emit()
                if here or path == NEW:
                    self.plugin.refused(data, error or UNREADABLE)
                return
            if ticket < self._seen:
                return
            if path == NEW:
                self._unseen = "made"
            elif data.get("replaced") is True:
                self._unseen = NEWS
            if copying or seconds:
                # Of one that the reader had made just now, there is nothing to tell.
                self._told = self.news if path == SHOW else ""
                self._seen, self._unseen = ticket, ""
            if copying:
                self._copied(token)
            if seconds:
                self._token, self._drawn = token, True
                self._timer.start(seconds * 1000)
                self._look.start()
            self.changed.emit()
            if self._replaced:
                # The reader has the new one now, and the server says so.
                self.plugin.refreshAccess()

        self.plugin._request("POST", path, answered)

    @Slot()
    def askUnlink(self):
        """Before the question whether to unlink. Only the reader's own document says what comes after it."""
        if self._unlinking:
            return
        if not self._made:
            self.unlinkAsked.emit("")
            return
        self._unlinking = asked = object()

        def answered(data, error, *_):
            if self._unlinking is asked:
                self._unlinking = None
                self.unlinkAsked.emit("" if error else after_unlink(_map(data)))

        # Without the key. This server is new enough to leave it out.
        self.plugin._request("GET", "/me?key=no", answered)
