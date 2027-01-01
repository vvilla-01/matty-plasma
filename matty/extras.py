"""Conversations with integrations, public profiles and account preferences."""

import math
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from PySide6.QtCore import Property, QLocale, QTime, QTimer, Signal, Slot

from .emoji import EMOJI, variant
from .extra_admin import MM, Admin, key, multipart
from .files import desktop_files
from .formatting import card_parts, card_words, markdown
from .image_compression import compress_image
from .media_privacy import private_name
from .outgoing import sanitize
from .server_json import line, loads


def custom_status(user):
    props = user.get("props")
    if not isinstance(props, dict):
        return {}
    value = props.get("customStatus")
    try:
        if isinstance(value, str):
            value = loads(value)
        if not isinstance(value, dict):
            return {}
    except ValueError:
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


def local_time(user, now=None):
    tz = user.get("timezone")
    if not isinstance(tz, dict):
        return ""
    automatic = str(tz.get("useAutomaticTimezone")).lower() == "true"
    zone = tz.get("automaticTimezone" if automatic else "manualTimezone")
    if not isinstance(zone, str) or not zone or len(zone) > 128:
        return ""
    try:
        here = now or datetime.now().astimezone()
        there = here.astimezone(ZoneInfo(zone))
    except (KeyError, ValueError, OSError):
        return ""
    minutes = round((there.utcoffset() - here.utcoffset()).total_seconds() / 60)
    city = zone.rsplit("/", 1)[-1].replace("_", " ")
    clock = QLocale().toString(QTime(there.hour, there.minute), QLocale.ShortFormat)
    if not minutes:
        return f"{clock} · {city}"
    h, m = divmod(abs(minutes), 60)
    amount = " ".join(filter(None, (f"{h}h" if h else "", f"{m}m" if m else "")))
    return f"{clock} · {city} · {amount} {'ahead' if minutes > 0 else 'behind'}"


def last_online(stamp, now):
    """Elapsed time up to a day, then calendar days in the reader's time zone."""
    try:
        if stamp <= 0:
            return ""
        last = datetime.fromtimestamp(stamp / 1000)
        today = datetime.fromtimestamp(now / 1000).date()
    except (ValueError, TypeError, OSError, OverflowError):
        return ""
    minutes = int((now - stamp) // 60000)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    days = (today - last.date()).days
    if minutes < 1440 or days < 1:
        return f"{minutes // 60} hr ago"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return last.strftime("%b %-d" if today.year == last.year else "%b %-d, %Y")


def award_line(row):
    """Keep the plugin's title, order and rank. Expand the facts for known kinds."""

    def count(value, word):
        return f"{value} {word}" + ("" if value == 1 else "s")

    def number(field):
        value = row.get(field)
        return value if type(value) is int and value >= 0 else 0

    def months(values):
        labels = []
        for value in values if isinstance(values, list) else []:
            try:
                labels.append(datetime.strptime(value, "%Y-%m").strftime("%b %Y"))
            except (TypeError, ValueError):
                continue
        return ", ".join(labels)

    rank = number("rank")
    parts = [row.get("title"), row.get("board"), f"#{rank}" if rank else ""]
    kind = row.get("kind")
    if kind == "board":
        seconds = number("seconds")
        h, m = divmod(seconds // 60, 60)
        duration = " ".join(filter(None, (f"{h}h" if h else "", f"{m}m" if m else "")))
        if not duration:
            duration = f"{seconds}s"
        parts.append(f"{duration} {row.get('doing') or ''}".strip())
    elif kind == "clipper":
        parts.append(f"{count(number('upvotes'), 'upvote')} on {count(number('clips'), 'clip')}")
    elif kind == "fan":
        parts.append(count(number("hours"), "hour") + " watching")
    elif kind == "achievements" and isinstance(row.get("steps"), list):
        parts.extend(step.get("name") for step in row["steps"] if isinstance(step, dict))
    elif kind == "months":
        parts.append(months(row.get("gold")))
        if isinstance(row.get("tallies"), list):
            for tally in row["tallies"]:
                if isinstance(tally, dict) and tally.get("rank") in (2, 3):
                    dates = months(tally.get("months"))
                    if dates:
                        parts.append(f"#{tally['rank']} in {dates}")
    return " · ".join(part for part in parts if isinstance(part, str) and part)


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
        # Both are words of whoever made the command.
        hint, desc = line(hint, 128, " "), line(desc, 512, " ")
        title = f"/{command} {hint}".strip()
        rows.append(
            {
                "label": f"{title} · {desc}" if desc else title,
                "insert": "/" + command + " ",
                "title": title,
                "hint": desc,
            }
        )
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
    lastSeenRequested = Signal(str)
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
        self._profile_reads = set()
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

    @Slot(str, int, result="QVariantList")
    def cardParts(self, message, room):
        return list(card_parts(message, room))

    @Slot(str, result=str)
    def cardWords(self, message):
        return card_words(message) if message else ""

    def _set(self, **fields):
        self._state.update(fields)
        self.stateChanged.emit()

    def event(self, name, data=None):
        if data is None:  # QObject.event(QEvent)
            return super().event(name)
        if self._profile and name == "status_change" and data.get("user_id") == self._profile:
            self._profile_reads.discard("presence")
            self._set(presence=data.get("status", ""), last=data.get("last_activity_at", 0))
        if self._profile and name == "user_updated":
            user = data.get("user")
            if isinstance(user, str):
                try:
                    user = loads(user)
                except ValueError:
                    return
            if isinstance(user, dict) and user.get("id") == self._profile:
                self._profile_reads.discard("user")
                self._set(user=user, custom=custom_status(user), localTime=local_time(user))
        if name != "open_dialog" or not self.api.my_id:
            return
        try:
            request = data.get("dialog")
            if isinstance(request, str):
                request = loads(request)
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
        except (ValueError, TypeError, KeyError):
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
        reads = self._profile_reads = {"user", "presence"}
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

        def finish(field):
            reads.remove(field)
            # Ask at most once per opening and only after both responses are in.
            if (
                not reads
                and uid != self.api.my_id
                and self._state.get("presence") == "offline"
                and not self._state["user"].get("is_bot")
                and not self._state["user"].get("delete_at")
            ):
                self.lastSeenRequested.emit(uid)

        def fresh(data, error, *_):
            if (
                reads is self._profile_reads
                and "user" in reads
                and not error
                and isinstance(data, dict)
                and data.get("id") == uid
            ):
                self._set(user=data, custom=custom_status(data), localTime=local_time(data))
                finish("user")

        def presence(data, error, *_):
            if (
                reads is self._profile_reads
                and "presence" in reads
                and not error
                and isinstance(data, dict)
                and data.get("user_id", uid) == uid
            ):
                self._set(presence=data.get("status", ""), last=data.get("last_activity_at", 0))
                finish("presence")

        self._request("GET", MM + "/users/" + uid, fresh)
        self._request("GET", MM + "/users/" + uid + "/status", presence)

    @Slot()
    def closeProfile(self):
        self._profile = ""
        self._profile_reads = set()
        self._set(user={}, custom={}, localTime="", presence="", last=0)

    @Slot()
    def refreshProfileClock(self):
        if self._profile:
            user = self._state["user"]
            self._set(custom=custom_status(user), localTime=local_time(user))

    @Slot(float, float, result=str)
    def lastOnline(self, stamp, now):
        return last_online(stamp, now)

    @Slot("QVariantMap", result="QVariantMap")
    def customStatus(self, user):
        return custom_status(user)

    @Slot("QVariantList", result=str)
    def awardLines(self, rows):
        return "\n".join(filter(None, (award_line(row) for row in rows if isinstance(row, dict))))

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

    @Slot()
    def chooseAvatar(self):
        owner = self.api.epoch, self.api.my_id

        def chosen(picked, error):
            if owner != (self.api.epoch, self.api.my_id):
                return
            if error:
                self._set(profileError=error)
            elif picked:
                self.avatar(picked[0])

        desktop_files.choose("picture", chosen)

    def avatar(self, file):
        if not key(self.api.my_id):
            return
        try:
            data = file.read(10 * 1024 * 1024)
            if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")):
                raise ValueError
            # Mattermost makes its own small PNG of an avatar. Nothing is gained by another format.
            _, mime, data = compress_image(*sanitize(file.name, data), webp=False)
            if len(data) > 10 * 1024 * 1024:
                raise ValueError
        except (OSError, ValueError):
            self._set(profileError="Choose a local JPEG, PNG or GIF up to 10 MiB.")
            return
        body, headers = multipart("image", private_name("", mime), mime, data)
        self._save("POST", f"/users/{self.api.my_id}/image", body, headers=headers)
