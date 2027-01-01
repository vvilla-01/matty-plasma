"""A completely local session to exercise navigation and composition without a server."""

import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .free_week import DAY, HOUR, WEEK, week_of


def sample(client):
    now = int(time.time() * 1000)
    people = [
        ("leo", "Leo Park", "online"),
        ("mara", "Mara Chen", "online"),
        ("finn", "Finn Ross", "online"),
        ("sofia", "Sofia Vale", "away"),
        ("noah", "Noah Reed", "dnd"),
        ("zara", "Zara Khan", "offline"),
    ]
    client.users = {
        i: {"id": i, "username": i, "first_name": n.split()[0], "last_name": n.split()[1], "status": s}
        for i, n, s in people
    }
    client.users["sofia"]["props"] = {"customStatus": '{"emoji":"coffee","text":"Coffee break"}'}
    client._teams = [
        {"id": "north", "name": "northstar", "display_name": "Northstar"},
        {"id": "lab", "name": "studio", "display_name": "Studio"},
    ]
    client._teamId = "north"
    client._demoChannels = {
        "north": ["lounge", "announcements", "gaming", "music", "screenshots", "weekend-plans"],
        "lab": ["studio-chat", "design", "feedback"],
    }
    client._demoPosts = {}

    def add(cid, uid, msg, ago, react=(), root=""):
        items = client._demoPosts.setdefault(cid, [])
        pid = cid + str(len(items) + 1)
        items.append(
            {
                "id": pid,
                "message": msg,
                "user_id": uid,
                "create_at": now - ago * 60000,
                "channel_id": cid,
                "root_id": root,
                "metadata": {"reactions": [{"emoji_name": e, "user_id": i} for e, i in react]},
            }
        )
        if root:
            orig = next(p for p in items if p["id"] == root)
            orig["reply_count"] = orig.get("reply_count", 0) + 1
        return pid

    for team, channels in client._demoChannels.items():
        for channel in channels[1:]:
            add(
                channel,
                "finn",
                {
                    "announcements": "The new server is up!",
                    "gaming": "Anyone up for a co-op run?",
                    "screenshots": "Drop your favorite moments here.",
                    "music": "What are you listening to?",
                }.get(channel, "What should we do this weekend?"),
                86,
            )
    add("studio-chat", "mara", "The new icons are ready for review.", 19)
    add("lounge", "sofia", "Are we still on for **game night**?", 75)
    root = add(
        "lounge",
        "mara",
        "Absolutely. How about 8 tonight? I can host.",
        62,
        [("thumbsup", "leo"), ("thumbsup", "finn"), ("thumbsup", "noah")],
    )
    add("lounge", "leo", "Works for me!", 59, root=root)
    add("lounge", "finn", "I'll bring the snacks.", 55, root=root)
    add("lounge", "leo", "I made a shortlist in ~gaming. We have room for two more.", 42)
    add("lounge", "finn", "My vote goes to the space one 🚀", 36, [("rocket", "mara"), ("rocket", "leo")])
    add("lounge", "sofia", "Count me in. I'll join voice after dinner.", 22)
    add("lounge", "mara", "@leo can you share the stream with the group?", 14, [("eyes", "leo")])
    add("lounge", "leo", "Yep, going live as soon as everyone is here.", 6)
    add("lounge", "finn", "Perfect. See you there! 🎮", 2, [("heart", "mara"), ("heart", "sofia")])
    for uid in ("mara", "finn", "sofia"):
        add("dm" + uid, uid, "See you in the lounge!", 35)


class SampleHours:
    """What a server would answer about free times, for a week that repeats. Nothing of it is saved."""

    PEOPLE = {"finn": "Finn Ross", "mara": "Mara Chen", "sofia": "Sofia Vale", "zara": "Zara Khan"}
    # Who isn't free in the evening, by day of the week from Monday. All of them are on Wednesday.
    OUT = ((), ("finn",), ("finn", "mara", "sofia", "zara"), ("mara", "sofia", "zara"), (), (), ("zara",))
    CLOCKS = {"finn": -6, "zara": 9}  # Hours from the reader's clock.

    def __init__(self, me):
        self.me = me
        self.kept = {"set": False, "shifts": [], "off": []}

    def hours(self, method, sent):
        if method == "DELETE":
            self.kept = {"set": False, "shifts": [], "off": []}
        elif method == "PUT":
            self.kept = {"set": True, **sent}
        return self.kept

    def times(self, question):
        now = datetime.now().astimezone()
        people = self.PEOPLE | ({self.me: "Leo Park"} if self.kept["set"] else {})
        days = [self._day(now + timedelta(days=i), people) for i in range(14)]
        best = [day for day in days if "best" in day]
        answer = {
            "people": [{"userId": uid, "who": who} for uid, who in people.items()],
            "days": days,
            "pick": min(best, key=lambda day: len(day["best"]["out"]))["date"],
        }
        if "at" in question:
            start = datetime.fromtimestamp(question["at"] / 1000).astimezone()
            asked = self._start(start)
            if start.hour < 17 and start.weekday() < 5:
                asked["out"] = ["mara", "sofia"]
            near = [self._start(self._evening(start + timedelta(days=i))) for i in (0, 1, -1, 2, -2)]
            better = min(near, key=lambda time: len(time["out"]))
            if len(better["out"]) < len(asked["out"]) and better["start"] > now.timestamp() * 1000:
                asked["better"] = better
            answer["asked"] = asked
        return answer

    @staticmethod
    def _evening(day):
        return day.replace(hour=20 if day.weekday() < 5 else 18, minute=0, second=0, microsecond=0)

    def _day(self, day, people):
        start = self._start(self._evening(day))
        row = {"date": day.date().isoformat()}
        enough = 2 * len(start["out"]) <= len(people)
        return row | ({"best": start} if enough and start["start"] > time.time() * 1000 else {})

    def _free(self, start):
        """Whether the reader is, for the two hours that a stream takes."""
        there = start.astimezone(ZoneInfo(self.kept["zone"]))
        minute = there.isoweekday() % 7 * DAY + there.hour * HOUR + there.minute
        week = week_of(self.kept["shifts"])
        return all(week[at % WEEK] for at in range(minute, minute + 2 * HOUR))

    def _start(self, start):
        ms = int(start.timestamp() * 1000)
        reader = int(start.utcoffset().total_seconds() // 60)
        out = list(self.OUT[start.weekday()])
        away = [uid for uid in out if uid == "zara"]
        if self.kept["set"] and not self._free(start):
            out.append(self.me)
        return {
            "start": ms,
            "from": ms - 3 * 3600000,
            "to": int(start.replace(hour=0, minute=0).timestamp() * 1000) + 86400000,
            "out": out,
            "holiday": away,
            "clocks": [
                {"userId": uid, "offset": reader + 60 * h}
                for uid, h in self.CLOCKS.items()
                if uid not in away
            ],
        }


class SampleChats:
    """The chats of the two streams in the demo. They last as long as the demo does."""

    SAID = {
        "a": (
            ("finn", 9, "You made it out on the second try :tada:", ("sofia", "zara")),
            ("zara", 7, "Wait, was that the **whole** boss?", ()),
            ("zara", 7, "I looked away for one second", ()),
            ("mara", 6, "He gives up if you dash enough :joy:", ("finn",)),
            ("noah", 3, "What are you playing with, the axe?", ()),
            ("mara", 2, "@noah The staff. It took me a while to like it", ()),
            ("finn", 1, "Next run with `no dash`, please", ("noah", "zara", "sofia")),
        ),
        "b": (
            ("noah", 4, "The cows have better names than mine", ()),
            ("sofia", 2, "Taking suggestions for the next one :cow:", ("noah",)),
        ),
    }

    def __init__(self):
        now = int(time.time() * 1000)
        self._chats = {
            handle: {
                f"{handle}{i}": {
                    "id": f"{handle}{i}",
                    "user_id": uid,
                    "create_at": now - minutes * 60_000 + i,
                    "update_at": 1,
                    "message": text,
                    "metadata": {"reactions": [{"user_id": who, "emoji_name": "heart"} for who in hearts]},
                }
                for i, (uid, minutes, text, hearts) in enumerate(said)
            }
            for handle, said in self.SAID.items()
        }

    def posts(self, handle):
        return list(self._chats.get(handle, {}).values())

    def keep(self, handle, post):
        post = post | {"update_at": post["update_at"] + 1}
        self._chats.setdefault(handle, {})[post["id"]] = post
        return post

    def drop(self, handle, ident):
        self._chats.get(handle, {}).pop(ident, None)
