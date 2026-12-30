"""Links to videos and music on the sites that OpenTubeX plays, rebuilt from their own parts.

Matty for Android has the same table in ui/VideoSites.kt. Change both.
"""

import re
from typing import NamedTuple
from urllib.parse import parse_qs


class Site(NamedTuple):
    hosts: tuple
    # Every page of these patterns, without the slash at the end.
    pages: tuple
    # Where the link goes. Empty keeps the host that it names.
    host: str = ""
    # How the site's links name a moment: "?t" in the query, "#t" in the fragment.
    time: str = ""
    # A parameter that says which video, and one that can say more.
    needs: tuple = ()
    takes: tuple = ()
    # Whether the address itself says that there is something to play, and all of it. A
    # post on a social network can be text alone, and of an album OpenTubeX plays only
    # the first song. Those open there only when somebody asks.
    media: bool = True
    # What stands before the page on the host where the link goes.
    path: str = ""


UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"


def _name(pattern, *reserved):
    """A person's or channel's name, which can't be one of the site's own pages."""
    return rf"(?!(?i:{'|'.join(reserved)})(?![^/])){pattern}"


_TWITCH = _name(
    "[A-Za-z0-9_]{1,25}",
    *"activate bits broadcast collections directory downloads drops embed friends inventory jobs login "
    "messages moderator p popout prime search settings signup subscriptions team turbo u videos wallet".split(),
)
_KICK = _name(
    "[A-Za-z0-9_-]{1,60}",
    *"about api auth browse careers categories category clips community-guidelines cookies-policy creator "
    "dashboard dmca-policy download downloads drops embed following help login messages notifications "
    "partners popout privacy-policy register search settings signup subscriptions terms-of-service "
    "transactions video videos".split(),
)
# Two letters are a country's front page.
_DAILYMOTION = _name(
    "[A-Za-z0-9_.-]{3,100}",
    *"account crawler embed explore following hashtag legal library player playlist search settings signin "
    "signup swf tag upload video".split(),
)
_SOUNDCLOUD = _name(
    "[A-Za-z0-9_-]{1,100}",
    *"apps artists charts checkout community-guidelines connect creators discover embed feed for go help "
    "imprint jobs legal library login logout messages mobile notifications oauth pages people player popular "
    "premium press pro search settings signin signup stations stream tags terms-of-use upgrade upload you".split(),
)
_ODYSEE = r"[A-Za-z0-9._~%-]{1,254}(?::[0-9a-f]{1,40})?"

SITES = (
    Site(
        ("www.twitch.tv", "twitch.tv", "m.twitch.tv", "go.twitch.tv"),
        (
            r"/videos/[0-9]{1,20}",
            rf"/{_TWITCH}(?:/(?:about|clips|schedule|videos)|/clip/[A-Za-z0-9_-]{{1,100}}|/v(?:ideo)?/[0-9]{{1,20}})?",
        ),
        "www.twitch.tv",
        "?t",
    ),
    Site(("clips.twitch.tv",), (rf"/{_name('[A-Za-z0-9_-]{1,100}', 'create', 'embed')}",)),
    Site(
        ("rumble.com", "www.rumble.com"),
        (
            r"/v[a-z0-9]{1,20}(?:-[A-Za-z0-9._~%-]{0,300})?\.html",
            r"/(?:c|user)/[A-Za-z0-9_.-]{1,100}(?:/(?:about|livestreams|shorts|videos))?",
        ),
        "rumble.com",
        "?start",
    ),
    Site(
        ("kick.com", "www.kick.com", "m.kick.com"),
        (rf"/{_KICK}(?:/(?:about|clips|videos)|/videos/{UUID}|/clips/clip_[A-Za-z0-9_-]{{1,60}})?",),
        "kick.com",
        "?t",
        takes=("clip", r"clip_[A-Za-z0-9_-]{1,60}"),
    ),
    Site(("odysee.com", "www.odysee.com"), (rf"/@{_ODYSEE}(?:/{_ODYSEE})?",), "odysee.com", "?t"),
    Site(
        ("www.dailymotion.com", "dailymotion.com"),
        (r"/video/[A-Za-z0-9]{1,30}", rf"/(?:user/)?{_DAILYMOTION}(?:/(?:playlists|videos))?"),
        "www.dailymotion.com",
        "?start",
    ),
    Site(("dai.ly",), (r"/[A-Za-z0-9]{1,30}",), "www.dailymotion.com", "?start", path="/video"),
    Site(
        ("soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"),
        (rf"/{_SOUNDCLOUD}(?:/(?!sets(?![^/]))[A-Za-z0-9_-]{{1,255}}(?:/s-[A-Za-z0-9]{{1,60}})?)?",),
        "soundcloud.com",
        "#t",
    ),
    Site(
        ("soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"),
        (rf"/{_SOUNDCLOUD}/sets/[A-Za-z0-9_-]{{1,255}}(?:/s-[A-Za-z0-9]{{1,60}})?",),
        "soundcloud.com",
        media=False,
    ),
    # Short links don't say what they lead to.
    Site(("on.soundcloud.com", "b23.tv"), (r"/[A-Za-z0-9]{1,20}",), media=False),
    Site(
        ("www.bilibili.com", "bilibili.com", "m.bilibili.com"),
        (r"/video/(?i:bv[0-9a-z]{10}|av[0-9]{1,20})", r"/bangumi/play/(?:ep|ss)[0-9]{1,12}"),
        "www.bilibili.com",
        "?t",
        takes=("p", r"[1-9][0-9]{0,3}"),
    ),
    Site(("space.bilibili.com",), (r"/[1-9][0-9]{0,19}(?:/(?:dynamic|upload/video|video))?",)),
    Site(("live.bilibili.com",), (r"/[1-9][0-9]{0,11}",)),
    Site(
        ("media.ccc.de", "www.media.ccc.de"),
        (r"/v/[A-Za-z0-9_.~%-]{1,250}", r"/c/[A-Za-z0-9_.~%-]{1,100}"),
        "media.ccc.de",
        "#t",
    ),
    Site(
        ("www.nicovideo.jp", "nicovideo.jp", "sp.nicovideo.jp"),
        (r"/watch/(?:[a-z]{2})?[0-9]{1,12}",),
        "www.nicovideo.jp",
    ),
    # It shortens addresses of pictures and communities too.
    Site(("nico.ms",), (r"/(?:nm|sm|so)[0-9]{1,12}",)),
    Site(
        ("vimeo.com", "www.vimeo.com"),
        (r"/(?:channels/[A-Za-z0-9_-]{1,60}/)?[0-9]{5,12}", r"/[0-9]{5,12}/[0-9a-f]{8,12}"),
        "vimeo.com",
        "#t",
    ),
    Site(
        ("www.tiktok.com", "tiktok.com", "m.tiktok.com"),
        (r"/@[A-Za-z0-9_.-]{1,50}/video/[0-9]{1,25}", r"/t/[A-Za-z0-9]{1,20}"),
        "www.tiktok.com",
    ),
    Site(("vm.tiktok.com", "vt.tiktok.com"), (r"/[A-Za-z0-9]{1,20}",)),
    Site(
        ("www.instagram.com", "instagram.com"),
        (r"/(?:[A-Za-z0-9_.]{1,30}/)?(?:reels?|tv)/[A-Za-z0-9_-]{8,50}",),
        "www.instagram.com",
    ),
    Site(
        ("www.instagram.com", "instagram.com"),
        (r"/(?:[A-Za-z0-9_.]{1,30}/)?p/[A-Za-z0-9_-]{8,50}",),
        "www.instagram.com",
        media=False,
    ),
    Site(
        ("www.facebook.com", "facebook.com", "m.facebook.com"),
        (r"/reel/[0-9]{1,20}", r"/[A-Za-z0-9.-]{1,100}/videos/(?:[A-Za-z0-9_.~%-]{1,200}/)?[0-9]{1,20}"),
        "www.facebook.com",
    ),
    Site(
        ("www.facebook.com", "facebook.com", "m.facebook.com"),
        (r"/watch(?:/live)?", r"/video\.php"),
        "www.facebook.com",
        needs=("v", r"[0-9]{1,20}"),
    ),
    Site(
        ("vk.com", "www.vk.com", "m.vk.com"),
        (r"/(?:video|clip)-?[0-9]{1,20}_[0-9]{1,20}",),
        "vk.com",
    ),
    Site(
        ("vkvideo.ru", "www.vkvideo.ru", "m.vkvideo.ru"),
        (r"/(?:video|clip)-?[0-9]{1,20}_[0-9]{1,20}",),
        "vkvideo.ru",
    ),
    Site(
        ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"),
        (r"/(?:[A-Za-z0-9_]{1,15}|i/web)/status/[0-9]{1,20}/video/[1-4]",),
        "x.com",
    ),
    Site(
        ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"),
        (r"/(?:[A-Za-z0-9_]{1,15}|i/web)/status/[0-9]{1,20}(?:/photo/[1-4])?",),
        "x.com",
        media=False,
    ),
    Site(
        (
            "www.reddit.com",
            "reddit.com",
            "old.reddit.com",
            "new.reddit.com",
            "sh.reddit.com",
            "m.reddit.com",
        ),
        (r"/(?:r|u|user)/[A-Za-z0-9_-]{1,50}/comments/[a-z0-9]{1,12}(?:/[A-Za-z0-9_~%-]{1,200})?",),
        "www.reddit.com",
        media=False,
    ),
    Site(
        ("bsky.app",),
        (r"/profile/[A-Za-z0-9.:%-]{1,253}/post/[a-z0-9]{1,20}",),
        media=False,
    ),
)
_BY_HOST = {}
for _site in SITES:
    for _host in _site.hosts:
        _BY_HOST.setdefault(_host, []).append(_site)

# These have an address of their own for every artist.
_BANDCAMP = (
    Site((), (r"/track/[A-Za-z0-9_-]{1,200}",), time="?t"),
    Site((), (r"/album/[A-Za-z0-9_-]{1,200}",), media=False),
)
_BANDCAMP_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.bandcamp\.com")
# PeerTube runs on everybody's own servers. Only its addresses look the same everywhere.
_PEERTUBE = Site(
    (), (rf"/(?:w|videos/(?:watch|embed))/(?:{UUID}|[1-9A-HJ-NP-Za-km-z]{{22}})",), time="?start"
)
_PUBLIC_HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?=[a-z0-9-]*[a-z])[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)
# YouTube has its own rules, in vacuumtube.py.
_YOUTUBE = re.compile(r"(?:.+\.)?(?:youtube(?:-nocookie)?\.com|youtu\.be)")

# 40, 1h2m3s or 1:02:03
_TIME = re.compile(r"(?=[0-9])[0-9hms:]{1,12}")
# The packaged launcher refuses anything longer.
LONGEST = 500


class Found(NamedTuple):
    url: str
    # Whether the address itself says that there is something to play.
    media: bool
    # Whether it goes to one of the sites named above, not to somebody's own server.
    known: bool


def _value(query, name, pattern):
    """The one value of a parameter, where it is as it should be."""
    values = query.get(name, ())
    return values[0] if len(values) == 1 and re.fullmatch(pattern, values[0]) else ""


def _rebuilt(site, host, parts):
    # Marks that a name may have and that need no code in an address. The patterns know only the code.
    path = re.sub(r"[!'()*+,]", lambda mark: f"%{ord(mark[0]):02X}", parts.path.rstrip("/"))
    if not any(re.fullmatch(page, path) for page in site.pages):
        return ""
    query = parse_qs(parts.query, keep_blank_values=True)
    said = []
    if site.needs:
        if not (value := _value(query, *site.needs)):
            return ""
        said.append(f"{site.needs[0]}={value}")
    if site.takes and (value := _value(query, *site.takes)):
        said.append(f"{site.takes[0]}={value}")
    fragment = ""
    if site.time:
        name = site.time[1:]
        inside = parse_qs(parts.fragment) if site.time[0] == "#" else query
        if time := _value(inside, name, _TIME):
            if site.time[0] == "#":
                fragment = f"#{name}={time}"
            else:
                said.append(f"{name}={time}")
    asked = "?" + "&".join(said) if said else ""
    return "https://" + (site.host or host) + site.path + path + asked + fragment


def find(parts):
    """What a web address, already split, is on one of these sites. None for everything else."""
    if not parts or parts.port not in (None, 443 if parts.scheme == "https" else 80):
        return None
    host = parts.hostname.rstrip(".")
    if _YOUTUBE.fullmatch(host):
        return None
    if host in _BY_HOST:
        candidates, known = _BY_HOST[host], True
    elif _BANDCAMP_HOST.fullmatch(host):
        candidates, known = _BANDCAMP, True
    elif len(host) <= 253 and _PUBLIC_HOST.fullmatch(host):
        candidates, known = (_PEERTUBE,), False
    else:
        return None
    for site in candidates:
        url = _rebuilt(site, host, parts)
        if url and len(url) <= LONGEST:
            return Found(url, site.media, known)
    return None
