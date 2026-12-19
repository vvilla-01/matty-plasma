"""Conversations with integrations, public profiles and account preferences."""

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from PySide6.QtCore import Property, QTimer, QUrl, Signal, Slot

from .emoji import EMOJI, variant
from .extra_admin import MM, Admin, key, multipart, short_date
from .formatting import markdown


def custom_status(user):
    value = (user.get("props") or {}).get("customStatus", {})
    try:
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, dict):
            return {}
    except (ValueError, RecursionError):
        return {}
    expires = value.get("expires_at")
    if expires and value.get("duration") != "dont_clear":
        try:
            if 0 < datetime.fromisoformat(expires).timestamp() < datetime.now().timestamp():
                return {}
        except (ValueError, TypeError, OSError, OverflowError):
            pass
    result = {k: str(value.get(k) or "") for k in ("emoji", "text", "duration")}
    emoji = result["emoji"]
    if emoji:
        presets = {
            "calendar": "📆",
            "hamburger": "🍔",
            "palm_tree": "🌴",
            "face_with_thermometer": "🤒",
            "speech_balloon": "💬",
        }
        result["glyph"] = EMOJI.get(emoji) or presets.get(emoji, ":" + emoji + ":")
    return result


def expires_at(duration):
    seconds = {"thirty_minutes": 1800, "one_hour": 3600, "four_hours": 14400}
    if duration in seconds:
        dt = datetime.now(timezone.utc) + timedelta(seconds=seconds[duration])
    elif duration in ("today", "this_week"):
        now = datetime.now()
        end = now + timedelta(days=6 - now.weekday() if duration == "this_week" else 0)
        dt = end.replace(hour=23, minute=59, second=59).astimezone(timezone.utc)
    else:
        return None
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z")


def local_time(user):
    tz = user.get("timezone") or {}
    automatic = str(tz.get("useAutomaticTimezone")).lower() == "true"
    zone = tz.get("automaticTimezone" if automatic else "manualTimezone")
    if not zone:
        return ""
    try:
        there = datetime.now(ZoneInfo(zone))
    except (TypeError, KeyError, ValueError):
        return ""
    minutes = round((there.utcoffset() - there.astimezone().utcoffset()).total_seconds() / 60)
    diff = "Same time" if not minutes else f"{abs(minutes) / 60:g} h {'ahead' if minutes > 0 else 'behind'}"
    return f"{there:%H:%M %Z} · {diff}"


def command_rows(items):
    rows = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        command = str(item.get("Complete") or item.get("trigger") or "").strip().lstrip("/")
        if not command or "\n" in command:
            continue
        hint = item.get("Hint") or item.get("auto_complete_hint") or ""
        desc = item.get("Description") or item.get("auto_complete_desc") or item.get("description")
        title = f"/{command} {hint}".strip()
        rows.append({"label": f"{title} · {desc}" if desc else title, "insert": "/" + command + " "})
    return rows[:20]


def valid_submission(elements, values):
    fields, errors = {}, {}
    for element in elements:
        name = element["name"]
        value = values.get(name, "")
        if element.get("type") == "bool":
            fields[name] = value is True or value == "true"
            continue
        value = str(value)
        if not value.strip() and not element.get("optional"):
            errors[name] = "Fill in this field."
        elif value:
            lo, hi = element.get("min_length"), element.get("max_length")
            if isinstance(lo, int) and len(value) < lo:
                errors[name] = f"Enter at least {lo} characters."
            if isinstance(hi, int) and 0 < hi < len(value):
                errors[name] = f"Enter at most {hi} characters."
            if element.get("subtype") == "number":
                try:
                    value = float(value)
                    if not math.isfinite(value):
                        raise ValueError
                except ValueError:
                    errors[name] = "Enter a number."
        fields[name] = value
    return fields, errors


def sensitive_command(text):
    # Dynamic argument completions use a GET route. Keep tokens out of URLs.
    from .plugin import looks_like_token

    return re.search(r"\bbearer\s+", text, re.I) or any(looks_like_token(w) for w in text.split())


class Extras(Admin):
    suggestionsChanged = Signal()
    stateChanged = Signal()
    postUpdated = Signal("QVariantMap")
    refreshRequested = Signal()
    closeViews = Signal()
    commandLink = Signal(str)
    formOpened = Signal("QVariantMap")
    formClosed = Signal()
    profileSaved = Signal()
    suggestions = Property("QVariantList", lambda self: self._suggestions, notify=suggestionsChanged)
    state = Property("QVariantMap", lambda self: self._state, notify=stateChanged)

    def __init__(self, api):
        super().__init__(api)
        self._debounce = QTimer(self, singleShot=True, interval=160)
        self._debounce.timeout.connect(self._suggest)
        self.reset()

    def start(self):
        self.reset()

    def reset(self):
        self._debounce.stop()
        self._reset_admin()
        self._state = {
            "user": {},
            "custom": {},
            "form": {},
            "errors": {},
            "options": {},
            "installed": [],
            "pending": [],
        }
        self._form = None
        self._profile = ""
        self._query = None
        self._suggestions = []
        self._options = set()
        self.closeViews.emit()
        self.stateChanged.emit()
        self.suggestionsChanged.emit()

    @Slot(str, str, result="QVariantMap")
    def emojiVariant(self, name, tone):
        return variant(name, tone)

    @Slot(str, result=str)
    def render(self, message):
        return markdown(message) if message else ""

    def _set(self, **fields):
        self._state.update(fields)
        self.stateChanged.emit()

    def event(self, name, data=None):
        if data is None:  # QObject.event(QEvent)
            return super().event(name)
        if name == "status_change" and data.get("user_id") == self._profile and self._profile:
            self._set(presence=data.get("status", "offline"))
        if name != "open_dialog" or not self.api.my_id:
            return
        try:
            request = data.get("dialog")
            if isinstance(request, str):
                request = json.loads(request)
            form = request["dialog"]
            if not isinstance(form, dict) or not isinstance(request.get("url"), str):
                return
            elements = form.get("elements") or []
            if not isinstance(elements, list) or len(elements) > 100:
                return
            names = set()
            for field in elements:
                name = field["name"]
                if (
                    not isinstance(name, str)
                    or not name
                    or name in names
                    or name in {"__proto__", "constructor", "prototype"}
                ):
                    return
                names.add(name)
        except (ValueError, TypeError, RecursionError, KeyError):
            return
        if self._form:
            self.notice.emit("Finish the current integration dialog and try the other action again.")
            return
        self._form = {
            "callback_id": form.get("callback_id", ""),
            "url": request["url"],
            "state": form.get("state", ""),
            "user_id": self.api.my_id,
            "channel_id": self.api.channel_id,
            "team_id": self.api.team_id,
        }
        self._set(form=form, errors={}, formError="", submitting=False)
        self.formOpened.emit(form)

    @Slot("QVariantMap", bool)
    def submit(self, values, cancel):
        form, details = self._form, self._state["form"]
        if not form or self._state.get("submitting"):
            return

        def close():
            self._form = None
            self._set(form={}, errors={}, submitting=False)
            self.formClosed.emit()

        def result(data, error, *_):
            if cancel or self._form is not form:
                return
            data = data if isinstance(data, dict) else {}
            if error or data.get("errors") or data.get("error"):
                self._set(
                    submitting=False,
                    errors=data.get("errors", {}),
                    formError=error or data.get("error", ""),
                )
            else:
                close()

        fields = {}
        if cancel:
            close()
            if not details.get("notify_on_cancel"):
                return
        else:
            fields, errors = valid_submission(details.get("elements") or [], values)
            self._set(errors=errors, formError="", submitting=not errors)
            if errors:
                return
        # The plugin's URL belongs inside the POST. Never open it locally.
        self._request(
            "POST", MM + "/actions/dialogs/submit", result, dict(form, submission=fields, cancelled=cancel)
        )

    @Slot(str)
    def loadOptions(self, source):
        team = key(self.api.team_id)
        code = team + ":" + source
        if not team or source not in ("users", "channels") or code in self._options:
            return
        self._options.add(code)

        def loaded(data, error, *_):
            if error:
                self._options.discard(code)
                self.notice.emit(error)
                return
            if source == "users":
                rows = [
                    {"text": "@" + u["username"], "value": u["id"]}
                    for u in (data or {}).get("users") or []
                    if u.get("id") and u.get("username")
                ]
            else:
                rows = [
                    {"text": c.get("display_name") or c.get("name"), "value": c["id"]}
                    for c in data or []
                    if c.get("type") in ("P", "O") and c.get("id")
                ]
            self._set(options={**self._state["options"], code: rows})

        route = (
            f"/users/autocomplete?name=&in_team={team}&limit=100"
            if source == "users"
            else f"/users/me/teams/{team}/channels?include_deleted=false"
        )
        self._request("GET", MM + route, loaded)

    @Slot(str, str, str, bool)
    def action(self, post_id, action_id, option, selected):
        if not key(post_id) or not action_id or action_id in (".", "..") or "/" in action_id:
            self.notice.emit("The server did not supply an action ID.")
            return
        path = f"{MM}/posts/{post_id}/actions/{quote(action_id, safe='')}"
        if path in self._state["pending"]:
            return
        self._set(pending=self._state["pending"] + [path])

        def result(data, error, *_):
            self._set(pending=[v for v in self._state["pending"] if v != path])
            if error:
                self.notice.emit(error)
            elif data:
                if isinstance(data.get("update"), dict):
                    self.postUpdated.emit(data["update"])
                if data.get("ephemeral_text"):
                    self.notice.emit(data["ephemeral_text"])

        self._request("POST", path, result, {"selected_option": option} if selected else {})

    @Slot(str)
    @Slot(str, str)
    def complete(self, text, root_id=""):
        self._debounce.stop()
        self._suggestions = []
        self._query = None
        self.suggestionsChanged.emit()
        if (
            not text.startswith("/")
            or text.startswith("//")
            or "\n" in text
            or len(text) > 120
            or not key(self.api.team_id)
            or not self.api.channel_id
            or self.api.demo
            or (self.api.token and self.api.token in text)
            or sensitive_command(text)
        ):
            return
        self._query = (text, root_id, self.api.team_id, self.api.channel_id)
        self._debounce.start()

    def _suggest(self):
        query = self._query
        if not query:
            return
        text, root, team, channel = query
        path = f"{MM}/teams/{team}/commands/autocomplete"

        def current():
            return query == self._query and self.api.team_id == team and self.api.channel_id == channel

        def found(data, error, code, _, fallback=False):
            if not current():
                return
            if code == 404 and not fallback and " " not in text:
                self._request("GET", path, lambda *args: found(*args, fallback=True))
                return
            if error:
                return
            if fallback:
                data = [v for v in data or [] if v.get("trigger", "").startswith(text[1:])]
            self._suggestions = command_rows(data)
            self.suggestionsChanged.emit()

        params = urlencode({"user_input": text, "channel_id": channel, "root_id": root}, quote_via=quote)
        self._request("GET", path + "_suggestions?" + params, found)

    def execute(self, text, root_id, callback):
        if (self.api.token and self.api.token in text) or sensitive_command(text):
            callback("Keep bearer tokens out of commands. Use the plugin panel to unlock a stream.")
            return

        def executed(data, error, *_):
            callback(error or "")
            if not error and data:
                if data.get("goto_location"):
                    self.commandLink.emit(data["goto_location"])
                if data.get("text") and data.get("response_type") == "ephemeral":
                    self.notice.emit(data["text"])

        self._request(
            "POST",
            MM + "/commands/execute",
            executed,
            {
                "channel_id": self.api.channel_id,
                "team_id": self.api.team_id,
                "root_id": root_id,
                "command": text,
            },
        )

    @Slot()
    def loadPlugins(self):
        self._set(installed=[], pluginNote="Looking up server plugins…")

        def found(data, error, *_):
            items = (
                []
                if error
                else [
                    {"id": p["id"], "version": p.get("version") or ""} for p in (data or []) if p.get("id")
                ]
            )
            self._set(installed=items, pluginNote=error or ("" if items else "No web plugins listed."))

        if self.api.demo:
            found([{"id": "ceo.villa.matty", "version": "Preview"}], "")
        else:
            self._request("GET", MM + "/plugins/webapp", found)

    @Slot("QVariantMap")
    def profile(self, user):
        uid = self._profile = key(user.get("id"))
        self._set(
            user=user,
            custom=custom_status(user),
            localTime=local_time(user),
            presence=user.get("status") or "",
            last=0,
            profileError="",
        )
        if not uid or self.api.demo:
            return

        def fresh(data, error, *_):
            if uid == self._profile and not error and data and data.get("id") == uid:
                self._set(user=data, custom=custom_status(data), localTime=local_time(data))

        def presence(data, error, *_):
            if uid == self._profile and not error and data:
                self._set(presence=data.get("status", ""), last=data.get("last_activity_at", 0))

        self._request("GET", MM + "/users/" + uid, fresh)
        self._request("GET", MM + "/users/" + uid + "/status", presence)

    @Slot(float, result=str)
    def localDate(self, stamp):
        return short_date(stamp)

    def _save(self, method, path, body=None, headers=None, status=""):
        if self._state.get("saving"):
            return
        self._set(saving=True, profileError="")

        def saved(data, error, *_):
            self._set(saving=False, profileError=error)
            if error:
                return
            if status:
                self._set(presence=status)
            self.refreshRequested.emit()
            if self._profile == self.api.my_id:
                self.profile({**self._state["user"], "status": status or self._state.get("presence")})
            self.profileSaved.emit()
            self.notice.emit("Profile updated.")

        self._request(method, MM + path, saved, body, headers=headers)

    @Slot(str)
    def setPresence(self, status):
        uid = key(self.api.my_id)
        if uid and status in ("online", "away", "dnd", "offline"):
            self._save("PUT", f"/users/{uid}/status", {"user_id": uid, "status": status}, status=status)

    @Slot(str, str, str)
    def setStatus(self, emoji, text, duration):
        body = {"emoji": emoji.strip(" :") or "speech_balloon", "text": text.strip(), "duration": duration}
        expires = expires_at(duration)
        if expires:
            body["expires_at"] = expires
        self._save("PUT", "/users/me/status/custom", body)

    @Slot()
    def clearStatus(self):
        self._save("DELETE", "/users/me/status/custom")

    @Slot("QVariantMap")
    def updateProfile(self, fields):
        patch = {
            field: str(fields[field]).strip()
            for field in ("first_name", "last_name", "nickname", "position")
            if field in fields
        }
        self._save("PUT", "/users/me/patch", patch)

    @Slot(str)
    def avatar(self, local_url):
        url = QUrl(local_url)
        if not url.isLocalFile() or url.host() or not key(self.api.my_id):
            return
        try:
            path = Path(url.toLocalFile())
            if not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
                raise ValueError
            with path.open("rb") as file:
                data = file.read(10 * 1024 * 1024 + 1)
            ext = next(
                ext
                for sig, ext in ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF8", "gif"))
                if data.startswith(sig)
            )
            if len(data) > 10 * 1024 * 1024:
                raise ValueError
        except (StopIteration, OSError, ValueError):
            self._set(profileError="Choose a local JPEG, PNG or GIF up to 10 MiB.")
            return
        body, headers = multipart("image", "avatar." + ext, "image/" + ext, data)
        self._save("POST", f"/users/{self.api.my_id}/image", body, headers=headers)
