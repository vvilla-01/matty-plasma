"""A completely local session to exercise navigation and composition without a server."""

import time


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
