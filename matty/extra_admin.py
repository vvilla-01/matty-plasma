"""Server administration through the active Mattermost session only."""

import re
import secrets
import string
from datetime import datetime
from urllib.parse import quote

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from . import plugin_bundle, policy
from .plugin_settings import PluginSettings
from .stream_people import StreamPeople
from .streaming_blocks import StreamingBlocks

MM = "/api/v4"
MAT = "/plugins/ceo.villa.matty/api/v1"
_VERSION = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}")


# What a made password is drawn from, as in Matty Android's Admin.kt: plain letters, numbers and
# symbols, and the extended ASCII characters (Latin-1, above 127) that can be seen and stay the same
# wherever a password is pasted. Left out are the space and the hyphen nobody sees, the ones that
# Unicode's compatibility forms turn into others (¨ª¯²³´µ¸¹º¼½¾), and © and ®, which chats draw as emoji.
PASSWORD_CLASSES = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "!#%+-.:=?@_")
PASSWORD_EXTENDED = "¡¢£¤¥¦§«¬°±¶·»¿ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ"
# 43 of these 152 characters are 311 bits of entropy, and never under the promised 300 once the
# server's rules have had their say. tests/test_made_passwords.py counts them.
PASSWORD_LENGTH = 43
# The most of a password Mattermost takes, in UTF-8 bytes. An extended character is two.
PASSWORD_MAX_BYTES = 72


def make_password(least=0):
    """Draw every character from all of them alike, and the whole anew until the server would take it.

    So every password it takes is as likely as the next. The server counts bytes, asks for at least
    `least` of them, and only plain ASCII passes for its letters, numbers and symbols.
    """
    characters = "".join(PASSWORD_CLASSES) + PASSWORD_EXTENDED
    while True:
        made = "".join(secrets.choice(characters) for _ in range(PASSWORD_LENGTH))
        fits = min(least, PASSWORD_MAX_BYTES) <= len(made.encode()) <= PASSWORD_MAX_BYTES
        if fits and all(set(made) & set(group) for group in PASSWORD_CLASSES):
            return made


def key(value):
    """One path segment. Reject traversal and separators, even for IDs from the server."""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        return ""
    return quote(value, safe="")


def multipart(field, filename, content_type, data, force=False):
    boundary = secrets.token_hex(24)
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; '
        f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'
    )
    tail = (
        f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="force"\r\n\r\ntrue' if force else ""
    ) + f"\r\n--{boundary}--\r\n"
    return head.encode() + data + tail.encode(), {
        "Content-Type": f"multipart/form-data; boundary={boundary}"
    }


def roles_for(roles, promote):
    words = list(dict.fromkeys(r for r in roles.split() if r != "system_admin"))
    if "system_user" not in words and (promote or "system_guest" not in words):
        words.append("system_user")
    if promote:
        words.append("system_admin")
    return " ".join(words)


def short_date(ms):
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%x %H:%M") if ms else ""
    except (ValueError, TypeError, OSError, OverflowError):
        return ""


def made_by_matty(os, browser):
    """Whether Matty signed in, from what Mattermost noted. The same rule as Matty Android's."""
    if browser == "Desktop App/Matty":  # AGENT_MARK
        return True
    # Sessions outlive the version that made them. Mattermost noted Matty
    # Android up to 0.1.45 as a desktop app, which nothing else on Android is,
    # and Matty Plasma up to 0.43.0 as a browser without a name or version.
    # GitLab sign-ins of those versions cannot be told from Chrome.
    return (os == "Android" and browser.partition("/")[0].strip() == "Desktop App") or (
        os == "Linux" and browser == "Unknown/0.0"
    )


def sign_in_words(service):
    """How somebody signs in, in the words of Matty Android's signInWords."""
    names = {
        "": "Email and password",
        "email": "Email and password",
        "gitlab": "GitLab",
        "google": "Google",
        "office365": "Entra ID",
        "openid": "OpenID Connect",
        "saml": "SAML",
        "ldap": "AD/LDAP",
        "magic_link": "Magic link",
    }
    return names.get(service or "", service)


def session_row(s):
    """Never pass tokens, device IDs or unrelated session metadata to the view."""
    props = s.get("props")
    if not isinstance(props, dict):
        props = {}
    os = props.get("os")
    browser = props.get("browser")
    os = os.strip() if isinstance(os, str) else ""
    browser = browser.strip() if isinstance(browser, str) else ""
    pat = props.get("type") == "UserAccessToken"
    if pat:
        device = "Personal access token"
    else:
        program = "Matty" if made_by_matty(os, browser) else browser.partition("/")[0].strip()
        device = " · ".join(v for v in (os, program) if v and v != "Unknown") or "Unknown device"
    at = s.get("last_activity_at") or s.get("create_at")
    return {
        "id": s.get("id"),
        "device": device,
        "pat": pat,
        "phone": not pat and os in ("Android", "iOS", "Windows Phone", "BlackBerry"),
        "at": at,
        "used": short_date(at),
    }


def team_row(t):
    return {"id": t["id"], "name": t.get("display_name") or t.get("name")}


def update_info(data):
    version = str(data.get("latest", ""))
    running = str(data.get("running", ""))
    link = f"https://github.com/vvilla-01/matty-plugin/releases/tag/v{version}"
    newer = bool(
        data.get("enabled")
        and data.get("newer")
        and _VERSION.fullmatch(version)
        and _VERSION.fullmatch(running)
        and tuple(map(int, version.split("."))) > tuple(map(int, running.split(".")))
    )
    install = data.get("install") or {}
    reasons = {
        "unsigned": "The running plugin is unsigned.",
        "asset": "No bundle for this platform.",
        "uploads": "This server blocks plugin uploads.",
    }
    return dict(
        data,
        newer=newer,
        link=link if newer and data.get("url") == link else "",
        when=short_date(data.get("lookedAt")),
        ready=bool(newer and install.get("ready") is True),
        missing=" ".join(reasons.get(x, "") for x in install.get("missing") or []),
    )


_DONE = {
    "activate": "Account reactivated.",
    "deactivate": "Account deactivated.",
    "promote": "System admin added.",
    "demote": "System admin removed.",
    "mfa": "Two-factor turned off.",
    "reset": "Reset email sent.",
    "password": "Password set.",
    "revoke": "Device signed out.",
    "revokeAll": "All devices signed out.",
    "remove": "Removed from the team.",
}


class Admin(QObject):
    notice = Signal(str)
    adminChanged = Signal()
    pluginInstalled = Signal()
    pluginInstalling = Signal()
    adminReady = Signal(str)
    actionDone = Signal(str)
    adminInfo = Property("QVariantMap", lambda self: self._admin, notify=adminChanged)
    pluginSettings = Property(QObject, lambda self: self._plugin_settings, constant=True)
    streamingBlocks = Property(QObject, lambda self: self._streaming_blocks, constant=True)
    streamPeople = Property(QObject, lambda self: self._stream_people, constant=True)

    def __init__(self, api):
        super().__init__()
        self.api = api
        self._epoch = self._update_epoch = 0
        self._watched_plugin = None
        self._plugin_settings = PluginSettings(self)
        self._streaming_blocks = StreamingBlocks(self)
        self._stream_people = StreamPeople(self._streaming_blocks)
        self._reset_admin()

    def watch_plugin(self, plugin):
        if self._watched_plugin:
            self._watched_plugin.changed.disconnect(self._update_blocked)
        self._watched_plugin = plugin
        self._update_epoch += 1
        if plugin:
            plugin.changed.connect(self._update_blocked)
            self._update_blocked()

    def _update_blocked(self):
        panel = self._watched_plugin
        if not panel or not panel.appBlocked:
            return False
        self._plugin_settings.refuse(panel.error)
        self._streaming_blocks.reset()
        # Invalidate even a successful bundle reply issued before a refusal.
        if self._admin.get("update") or self._admin.get("looking") or self._admin.get("installing"):
            self._update_epoch += 1
            self._change(update={}, looking=False, installing="", updateError=panel.error)
        return True

    def _reset_admin(self):
        self._epoch += 1
        self._admin = {"people": [], "user": {}, "sessions": None, "teams": None, "update": {}}
        self._term = ""
        self._is_admin = False
        self._target = ""
        self._min_length = 0
        self._read = 0
        self._plugin_settings.reset()
        self._streaming_blocks.reset()
        self.adminChanged.emit()

    def _request(self, method, path, done, body=None, **options):
        # Even if the transport doesn't abort an old response, do not continue a
        # multi-step operation on a different server, user or login.
        def current():
            return (self._epoch, self.api.base, self.api.my_id, self.api.token)

        stamp = current()
        if not stamp[2] or not stamp[3] or getattr(self.api, "demo", False):
            done(None, "This action needs a signed-in server.", 0, {})
            return

        update = self._update_epoch if path.startswith(MAT + "/admin/update") else None

        def checked(data, error, *meta):
            if update is not None and (update != self._update_epoch or self._update_blocked()):
                return
            if current() == stamp:
                if error and path.startswith(MAT + "/") and isinstance(data, dict):
                    refusal = policy.message(data.get("code"))
                    if refusal:
                        self._change(update={})
                        error = refusal
                done(data, error, *meta)

        self.api.request(method, path, checked, body, **options)

    def _change(self, **fields):
        self._admin.update(fields)
        self.adminChanged.emit()

    @Slot(str)
    def openAdmin(self, user_id=""):
        # Whoever was asked for last, also while it is still being checked.
        self._wanted = user_id
        if self._admin.get("checking"):
            return

        def checked(user, err, *_):
            user_id = self._wanted
            self._is_admin = (
                not err
                and user
                and user.get("id") == self.api.my_id
                and "system_admin" in (user.get("roles") or "").split()
            )
            self._change(checking=False)
            if not self._is_admin:
                self.notice.emit(err or "Server administration requires a system admin account.")
                return
            # First of all nothing of whoever was open before.
            if user_id:
                self.manage(user_id)
            else:
                self.loadUpdate(False)
                if not self._update_blocked():
                    self._streaming_blocks.load()
            self.adminReady.emit(user_id)
            self._request("GET", MM + "/config/client?format=old", config)

        def config(data, *_):
            try:
                self._min_length = int((data or {}).get("PasswordMinimumLength", 0))
            except (TypeError, ValueError):
                self._min_length = 0

        self._change(checking=True)
        self._request("GET", MM + "/users/me", checked)

    @Slot(str)
    def findPeople(self, term):
        if not self._is_admin:
            return
        self._term = term.strip()
        self._change(people=[], result="Searching…" if self._term else "")
        if self._term:
            self._find()

    def _find(self):
        term = self._term

        def found(data, error, *_):
            if term == self._term:
                matches = (
                    []
                    if error
                    else [
                        {
                            k: row.get(k)
                            for k in ("id", "username", "nickname", "first_name", "last_name", "delete_at")
                        }
                        for row in (data or [])
                        if not row.get("is_bot") and key(row.get("id"))
                    ]
                )
                self._change(people=matches, result=error or ("" if matches else "No accounts found."))

        self._request(
            "POST", MM + "/users/search", found, {"allow_inactive": True, "limit": 50, "term": term}
        )

    @Slot(str)
    def manage(self, uid):
        if self._is_admin and not self._admin.get("saving"):
            self._read_account(uid)

    @Slot()
    def readAgain(self):
        """For what could not be read of an account that is open."""
        if self._admin["user"] and not self._admin.get("saving") and not self._admin.get("refreshing"):
            self._read_account(self._target, again=True)

    def _read_account(self, uid, again=False):
        """What is known of the account stays on screen while it is read again."""
        self._read += 1
        read = self._read
        self._target = uid
        if not again:
            # None: not read yet, unlike an empty list.
            self._change(user={}, sessions=None, teams=None, error="", loading=False, refreshing=False)
            self._change(sessionsError="", teamsError="")
        if not key(uid):
            return
        if uid == self.api.my_id:
            self._change(error="Open your own profile to edit this account.")
            return
        prefix = f"{MM}/users/{uid}"
        waiting = {"teams", "sessions"}
        self._change(**{"refreshing" if again else "loading": True})

        def account(user, error, *_):
            if read != self._read:
                return
            if error or not user or user.get("id") != uid or user.get("is_bot"):
                self._change(
                    user={},
                    sessions=None,
                    teams=None,
                    loading=False,
                    refreshing=False,
                    error=error or "This account cannot be managed here.",
                )
                return
            fields = ("id", "username", "email", "roles", "auth_service", "mfa_active", "delete_at")
            fields += ("nickname", "first_name", "last_name", "last_picture_update")
            safe = {k: user.get(k) for k in fields}
            safe["admin"] = "system_admin" in (safe["roles"] or "").split()
            safe["guest"] = "system_guest" in (safe["roles"] or "").split()
            safe["local"] = (safe["auth_service"] or "") in ("", "email")
            safe["signIn"] = sign_in_words(safe["auth_service"])
            self._change(user=safe, loading=False)
            self._request("GET", prefix + "/teams", listed("teams", team_row))
            self._request("GET", prefix + "/sessions", listed("sessions", session_row))

        def listed(name, row):
            def answer(data, error, *_):
                if read != self._read:
                    return
                waiting.discard(name)
                rows = data if isinstance(data, list) else []
                rows = [row(r) for r in rows if isinstance(r, dict) and key(r.get("id"))]
                self._change(
                    **{name: None if error else rows, name + "Error": error or ""},
                    refreshing=self._admin.get("refreshing", False) and bool(waiting),
                )

            return answer

        self._request("GET", prefix, account)

    @Slot(result=str)
    def makePassword(self):
        return make_password(self._min_length)

    @Slot(str, str, str, str, bool)
    def applyAdmin(self, uid, action, ref, password, sign_out):
        user = self._admin["user"]
        if (
            not self._is_admin
            or self._admin.get("saving")
            or self._admin.get("refreshing")
            or not key(uid)
            or uid != self._target
            or uid == self.api.my_id
            or user.get("id") != uid
        ):
            return
        prefix = MM + "/users/" + uid
        revoke = prefix + "/sessions/revoke/all"
        choices = {
            "revokeAll": ("POST", revoke, {}),
            "activate" if user["delete_at"] else "deactivate": (
                "PUT",
                prefix + "/active",
                {"active": bool(user["delete_at"])},
            ),
        }
        if user["local"] and user.get("email"):
            choices["reset"] = ("POST", MM + "/users/password/reset/send", {"email": user["email"]})
        if user["local"] and password:
            if len(password.encode()) > PASSWORD_MAX_BYTES:
                self._change(error="Use a password of at most 72 UTF-8 bytes.")
                return
            choices["password"] = ("PUT", prefix + "/password", {"new_password": password})
        if user["mfa_active"]:
            choices["mfa"] = ("PUT", prefix + "/mfa", {"activate": False})
        if not user["guest"] and user["roles"]:
            choices["demote" if user["admin"] else "promote"] = (
                "PUT",
                prefix + "/roles",
                {"roles": roles_for(user["roles"], not user["admin"])},
            )
        if any(s["id"] == ref and not s["pat"] for s in self._admin["sessions"] or []):
            choices["revoke"] = ("POST", prefix + "/sessions/revoke", {"session_id": ref})
        if key(ref) and any(t["id"] == ref for t in self._admin["teams"] or []):
            choices["remove"] = ("DELETE", f"{MM}/teams/{ref}/members/{uid}", None)
        if action not in choices:
            self._change(error="This action is unavailable. Reopen the account to check its current state.")
            return
        method, path, body = choices[action]
        self._change(saving=True, error="")

        def finished(_, error, *_meta):
            if error:
                self._change(saving=False, error=error)
            else:
                self.notice.emit(_DONE[action])
                changed()

        def changed(problem=""):
            self._change(saving=False, error=problem)
            self.actionDone.emit(action)
            if problem:  # Another one from reading the account again would take its place.
                return
            self._read_account(uid, again=True)
            if self._term:
                self._find()

        def signed_out(_, error, *_meta):
            if error:
                changed(f"Password changed. Sign-out failed. {error}")
            else:
                finished(None, "")

        def result(_, error, *_meta):
            if not error and action == "password" and sign_out:
                self._request("POST", revoke, signed_out)
            else:
                finished(None, error)

        self._request(method, path, result, body)

    @Slot(bool)
    def loadUpdate(self, check):
        if not self._is_admin or self._admin.get("installing") or self._admin.get("looking"):
            return
        if self._update_blocked():
            self._change(updateError=self._watched_plugin.error)
            return
        self._change(looking=True, updateError="")

        def result(data, error, code, _):
            message = "Update status needs Matty Plugin 4.4 or newer." if code == 404 else error
            if error:
                self._change(looking=False, updateError=message)
            else:
                self._change(looking=False, update=update_info(data or {}))

        path = MAT + "/admin/update"
        if check:
            self._request("POST", path + "/check", result, {})
        else:
            self._request("GET", path, result)

    @Slot(str)
    def installUpdate(self, version):
        update = self._admin["update"]
        if (
            self._update_blocked()
            or not self._is_admin
            or self._admin.get("installing")
            or self._admin.get("looking")
            or not update.get("ready")
            or version != update["latest"]
            or not _VERSION.fullmatch(version)
        ):
            return
        self._change(installing="Getting the verified bundle from this server…", updateError="")
        epoch, allowed = self._epoch, self._update_epoch

        def failed(reason):
            self._change(installing="", updateError=reason)
            self.notice.emit(reason)

        def bundle(data, error, code, headers):
            if error:
                failed(error)
                return
            if (
                code != 200
                or headers.get("x-matty-update-version") != version
                or not isinstance(data, bytes)
                or not 1 <= len(data) <= 64 * 1024 * 1024
            ):
                failed("The bundle or its version changed. Check for updates again.")
                return
            # Mattermost takes the running plugin away before it refuses one that needs a newer Mattermost.
            minimum = plugin_bundle.minimum(data)
            if minimum:
                self._request(
                    "GET",
                    MM + "/config/client?format=old",
                    lambda *answer: server(data, minimum, answer[0]),
                )
            else:
                upload(data)

        def server(data, minimum, config):
            if allowed != self._update_epoch or self._update_blocked():
                return
            has = plugin_bundle.version(config.get("Version") if isinstance(config, dict) else None)
            if has and has < plugin_bundle.version(minimum):
                failed(
                    f"Matty Plugin {version} needs Mattermost {minimum} or newer. Update Mattermost first."
                )
            else:
                upload(data)

        def upload(data):
            body, content_type = multipart(
                "plugin", f"ceo.villa.matty-{version}.tar.gz", "application/gzip", data, force=True
            )
            self._change(installing=f"Installing Matty Plugin {version}…")
            self.pluginInstalling.emit()
            self._request("POST", MM + "/plugins", uploaded, body, headers=content_type)

        def uploaded(data, error, *_):
            if error:
                failed(error)
            else:
                self._change(installing="Waiting for the new version to start…")
                poll(30)

        def poll(remaining):
            def result(data, error, *_):
                if not error and isinstance(data, dict) and data.get("version") == version:
                    self._change(installing="", update={})
                    self.pluginInstalled.emit()
                    self.notice.emit(f"Matty Plugin {version} is running.")
                    denial = policy.denial(data.get("app"))
                    if denial:
                        self._change(updateError=policy.message(denial))
                    else:
                        self.loadUpdate(False)
                elif remaining > 1:
                    QTimer.singleShot(2000, self, lambda: poll(remaining - 1))
                else:
                    failed("The server took the bundle but the new version has not yet been confirmed.")

            if epoch == self._epoch:
                self._request("GET", MAT + "/access", result)

        self._request("POST", MAT + "/admin/update/bundle", bundle, b"", raw=True)
