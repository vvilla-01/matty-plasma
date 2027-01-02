"""Render untrusted Markdown with Qt's native parser, without remote resources."""

import html
import json
import re
import secrets
from functools import lru_cache
from itertools import takewhile
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextDocument, QTextDocumentFragment, QTextFormat

from .clip_cards import SHARE_ID
from .composer import POST_PATH, TAG_NAME, TOKENS, units
from .emoji import EMOJI
from .server_json import CONTROLS
from .server_json import line as label


def display(user):
    return (
        user.get("nickname")
        or " ".join(filter(None, [user.get("first_name"), user.get("last_name")]))
        or user.get("username")
        or "Unknown"
    )


def status_text(user):
    try:
        obj = json.loads((user.get("props") or {}).get("customStatus") or "{}")
        return (EMOJI.get(obj.get("emoji"), "") + " " + obj.get("text", "")).strip()
    except (AttributeError, TypeError, ValueError):
        return ""


# The time for a table grows with the square of its rows, so a short message
# could keep the window busy for minutes. People read far smaller ones in a chat.
MAX_CELLS = 1000
# A message shows this many items of its lists as a list, and the rest as text.
MAX_ITEMS = 2000
# Lists in each other on one line, as in "- - 1. item". A line with more of them is text.
MAX_NESTED = 20
MAX_TEXT = 16384  # As in a Mattermost post.
_TABLE = re.compile(r"(?m)^(?=[^\n]*-)[ \t\v\f>*+\d.)|:-]*\|[ \t\v\f|:-]*$")
# The marks of the items that begin on a line, unless it is a line across the text, like "- - -".
_ITEMS = re.compile(
    r"(?m)^[ \t>]*+(?!(?:(?:-[ \t]*+){3,}+|(?:\*[ \t]*+){3,}+)$)"
    r"(?:(?:[-+*]|[0-9]{1,9}[.)])(?=[ \t]|$)[ \t>]*+)+"
)
_ITEM = re.compile(r"[-+*.)]")


class Tables:
    """How much of the tables and lists in one post is shown as such. The rest stays text."""

    def __init__(self):
        self.cells = MAX_CELLS
        self.items = MAX_ITEMS

    def check(self, match):
        if self.cells >= 0:
            after = match.string[match.end() :].split("\n", MAX_CELLS + 1)[1:]
            rows = 2 + sum(1 for _ in takewhile(lambda line: line.strip(" \t"), after))
            self.cells -= (match[0].count("|") + 1) * rows
        # Without this line under the titles, the rest is no table.
        return match[0] if self.cells >= 0 else match[0].replace("|", "\\|")

    def count(self, match):
        items = len(_ITEM.findall(match[0]))
        if items <= MAX_NESTED:
            self.items -= items
            if self.items >= 0:
                return match[0]
        # Behind a mark that is no mark, the others on the line are none either.
        return _ITEM.sub(r"\\\g<0>", match[0], count=1)

    def limit(self, text):
        text = _ITEMS.sub(self.count, re.sub("\r\n?", "\n", text))
        return _TABLE.sub(self.check, text) if "|" in text else text


def _token(match, custom, people=True):
    """Draw emoji and make links of what Mattermost links without any Markdown."""
    if match["post"]:
        return f"[{match[0]}]({match[0]})"
    if match["mention"] or match["tag"]:
        return f"[{match[0]}](matty:{match[0]})" if people else match[0]
    name = match["name"]
    if not name:
        return match[0]
    if name in EMOJI:
        return EMOJI[name]
    if custom and name in custom and re.fullmatch(r"[a-zA-Z0-9]+", custom[name]):
        return f"[{match[0]}](matty-emoji:{custom[name]})"
    return match[0]


# What can follow an address: a title, which is not shown anywhere.
_TITLE = r"""(?:\s++(?:"(?:\\.|[^"\\])*+"|'(?:\\.|[^'\\])*+'|\([^()]*+\)))?\s*+\)"""
# A picture with its words, its address and its size, which Mattermost writes as "=300x100", "=300"
# or "=x100". It can be all there is in a link, and then where that leads follows it.
_PICTURE = re.compile(
    r"(?P<open>\[)?!\[(?P<name>(?:[^\[\]\n]|\n(?![ \t]*\n))*+)\]\((?P<url>https?://[^\s)]{1,4096}+)"
    r"(?:\s++=(?P<width>\d{1,4})?(?:x(?P<height>\d{1,4})?)?(?=[\s)]))?"
    + _TITLE
    + r"(?(open)\]\((?P<link>https?://[^\s)]{1,4096}+)"
    + _TITLE
    + ")"
)
# What Qt reads in place of a picture: a link with the number of it. The number is in the address too,
# for Qt makes one link of two side by side with the same address. The marks around a number are
# others each time Matty starts, so none can come from a message, however it writes its characters.
_KEY = secrets.token_hex(8)
_MARK, _DRAWN = "\ufdd2" + _KEY, "\ufdd3" + _KEY
_LINKED = f"[{_MARK}%d{_MARK}](matty:picture%d)"
_NUMBER = re.compile(f"{_MARK}([0-9]+){_MARK}")
_IN_CODE = re.compile(rf"\[{_NUMBER.pattern}\]\(matty:picture[0-9]+\)")
_IN_BODY = re.compile(rf'<a href="matty:picture[0-9]+"([^>]*>(?:<[^>]*>)*){_NUMBER.pattern}')


def _marked(text):
    """The text with a mark for each picture, and the pictures."""
    pictures = []
    if "![" in text:

        def mark(match):
            number = len(pictures)
            pictures.append(match)
            return _LINKED % (number, number)

        text = _PICTURE.sub(mark, text)
    return text, pictures


def _picture(number, pictures):
    """The picture with this number, or None if there is no such one."""
    return pictures[int(number)] if len(number) < 6 and int(number) < len(pictures) else None


def _name(picture):
    return " ".join(picture["name"].split()) or "Image"


def _unmarked(body, pictures):
    """The same body with a link for each picture, named with its words. In a link it is that link.

    Markdown has found out by now what is code, and there a picture is what its writer wrote."""
    if not pictures:
        return body

    def code(match):
        picture = _picture(match[1], pictures)
        return html.escape(picture[0]) if picture else match[0]

    def link(match):
        picture = _picture(match[2], pictures)
        if not picture:
            return match[0]
        address = html.escape(picture["link"] or picture["url"])
        return f'<a href="{address}"{match[1]}{html.escape(_name(picture))}'

    def name(match):
        picture = _picture(match[1], pictures)
        return html.escape(_name(picture)) if picture else match[0]

    # Behind other words of a link, a picture is one of them.
    return _NUMBER.sub(name, _IN_BODY.sub(link, _IN_CODE.sub(code, body)))


# Qt leaves out one half of a surrogate pair without the other.
_HALF = re.compile("[\ud800-\udfff]")


def _document(text, dialect=QTextDocument.MarkdownFeature.MarkdownDialectGitHub):
    # Qt has to read the same text as the patterns before it. It takes the first character for a
    # byte order mark if it can be one, so it gets one that is.
    text = "\ufeff" + _HALF.sub("\ufffd", text)
    # No raw HTML.
    doc = QTextDocument()
    doc.setMarkdown(text, dialect | QTextDocument.MarkdownFeature.MarkdownNoHTML)
    return doc


def _body(doc):
    # And no image sources. Even reference-style images must not cause a request from a TextEdit,
    # so remove all images from the parsed document.
    body = doc.toHtml().split("<body", 1)[-1].partition(">")[2].split("</body>", 1)[0]
    body = re.sub(r"<img\b[^>]*>", "", body, flags=re.I)
    return re.sub(r"margin-(top|bottom):[\d.]+px;", r"margin-\1:0px;", body)


def markdown(text, custom=None, tables=None):
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "…"
    text, pictures = _marked((tables or Tables()).limit(text))
    return _unmarked(_body(_document(TOKENS.sub(lambda match: _token(match, custom), text))), pictures)


# Markdown takes this for white space around emphasis, but not in front of a block. A line that
# starts with it keeps a "#", "-", "1.", ">", fence or row of a table as it was written.
_FLAT = "\u205f"
# Qt's own dialect would underline what Mattermost sets in italics or bold with underscores.
_INLINE = QTextDocument.MarkdownFeature.MarkdownDialectGitHub & ~QTextDocument.MarkdownFeature(0x4000)
MAX_LINE = 1000
MAX_LINES = 400


def _lines(text):
    lines = [" ".join(CONTROLS.sub(" ", part).split()) for part in text.strip().splitlines()]
    return [line for i, line in enumerate(lines) if line or lines[i - 1]]


def one_line(text):
    """The words of a text with inline Markdown, for a label that cuts off what does not fit."""
    text = text.strip()
    joined, pictures = _marked(" ".join(filter(None, _lines(text[:MAX_LINE]))))
    doc = _document(TOKENS.sub(lambda match: _token(match, None, False), _FLAT + joined), _INLINE)
    words = doc.toPlainText().replace("\ufffc", " ")
    if pictures:
        words = _IN_CODE.sub(lambda m: (_picture(m[1], pictures) or m)[0], words)
        words = _NUMBER.sub(
            lambda m: _name(picture) if (picture := _picture(m[1], pictures)) else m[0], words
        )
    words = " ".join(words.split())
    return words + "…" if len(text) > MAX_LINE else words


def inline_markdown(text, custom=None):
    """The same text whole, with its line breaks, emphasis, code, emoji and the links that Matty opens."""
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "…"
    lines = _lines(text)
    if len(lines) > MAX_LINES:
        lines[MAX_LINES:] = [" ".join(lines[MAX_LINES:])]
    text, pictures = _marked("  \n".join(_FLAT + line for line in lines))
    body = _body(_document(TOKENS.sub(lambda match: _token(match, custom, False), text), _INLINE))
    body = _unmarked(body, pictures)

    def link(match):
        if match[1].startswith("matty-emoji:") or is_link(html.unescape(match[1])):
            return match[0]
        return match[2].replace(" color:#0000ff;", "")

    body = re.sub(r'<a href="([^"]*)"[^>]*>(.*?)</a>', link, body, flags=re.S)
    # Qt leaves out a paragraph with nothing in it, and so a blank line.
    return body.replace(f">{_FLAT}</p>", ">&nbsp;</p>").replace(_FLAT, "")


def words(body):
    """The text of such a body for a screen reader, which would read the tags out."""
    return QTextDocumentFragment.fromHtml(body).toPlainText().strip()


# Use Qt's Unicode properties for native emoji including flags, skin tones,
# keycaps and joined sequences. Ordinary numbers and punctuation stay small.
_EMOJI_LINE = QRegularExpression(
    r"\A(?:\p{Regional_Indicator}{2}|[0-9#*]\x{FE0F}?\x{20E3}|"
    r"\x{1F3F4}[\x{E0020}-\x{E007E}]+\x{E007F}|"
    r"\p{Extended_Pictographic}\x{FE0F}?\p{Emoji_Modifier}?|\x{200D}(?=\p{Extended_Pictographic}))+\z"
)


def emoji_only(message, custom):
    line = message.strip()
    if not line or len(line) > 64 or units(line) > 64:
        return False
    # Replace recognized shortcodes with a single pictograph for classification
    # only. Keep the actual post and its original shortcode spelling intact.
    line = re.sub(
        r":([a-zA-Z0-9_+-]+):",
        lambda m: "🙂" if m[1] in EMOJI or m[1] in custom else m[0],
        line,
    )
    return _EMOJI_LINE.match(line.replace(" ", "")).hasMatch()


_MENTION = re.compile(r'<a href="matty:(@[\w.-]+)"><span [^>]+>\1</span></a>')
_ANCHOR = re.compile(r'<a href="([^"]+)"[^>]*>')  # Qt adds the title of a link, if it has one.
_INTERNAL = re.compile(
    rf"{POST_PATH}|/[A-Za-z0-9_-]{{1,64}}/(?:channels/[\w-]+|messages/@[\w.-]+)"
    r"|/plug/ceo\.villa\.(?:matty|villanet)/(?:clip|plan)/[\w-]+"
)
BROADCASTS = {"@all", "@channel", "@here"}


def message_links(parts):
    """Keep actual Markdown destinations available to keyboard and remote users."""
    links = {}
    mentions = set()
    for part in parts:
        body = part.get("html", "")
        mentions.update(name.lower() for name in _MENTION.findall(body))
        for match in _ANCHOR.finditer(body):
            if len(links) >= 64:
                break
            url = html.unescape(match[1])
            if url.startswith("matty:"):
                name = url[6:]
                if name.lower() in BROADCASTS or not re.fullmatch(
                    rf"#{TAG_NAME}|[@~][\w.-]{{1,128}}", name
                ):
                    continue
            elif not is_link(url):
                continue
            links[url] = None
    return list(links), sorted(mentions)


FENCE = re.compile(
    r"(?m)^ {0,3}(?P<mark>`{3,}+|~{3,}+)[ \t]*(?P<lang>[a-zA-Z0-9_.+#-]{0,40})[^\n]*\n(?P<code>[\s\S]*?)^ {0,3}(?P=mark)[`~]*[ \t]*(?:\n|$)"
)


# The languages that get colors, as people call them in a chat and as KDE does. Measure a long block
# before you add one.
LANGUAGES = {
    name: known
    for known, names in {
        "Bash": "bash shell sh",
        "Zsh": "zsh",
        "C": "c h",
        "C++": "c++ cpp hpp",
        "C#": "c# cs csharp",
        "CMake": "cmake",
        "CSS": "css",
        "SCSS": "scss",
        "Dart": "dart",
        "Diff": "diff patch",
        "Dockerfile": "docker dockerfile",
        "Go": "go golang",
        "Haskell": "haskell hs",
        "HTML": "html",
        "XML": "xml svg",
        "INI Files": "ini conf",
        "Java": "java",
        "JavaScript": "javascript js",
        "JavaScript React (JSX)": "jsx",
        "JSON": "json",
        "Kotlin": "kotlin kt",
        "LaTeX": "latex tex",
        "Lua": "lua",
        "Makefile": "make makefile",
        "Markdown": "markdown md",
        "Nix": "nix",
        "Perl": "perl pl",
        "PHP (HTML)": "php",
        "PowerShell": "powershell ps1",
        "Python": "python py",
        "QML": "qml",
        "R Script": "r",
        "Ruby": "ruby rb",
        "Rust": "rust rs",
        "SQL": "sql",
        "Swift": "swift",
        "TOML": "toml",
        "TypeScript": "typescript ts",
        "TypeScript React (TSX)": "tsx",
        "YAML": "yaml yml",
    }.items()
    for name in names.split()
}
# All the code of a message has colors for this many characters and lines, and no line is longer.
# What does not fit stays plain.
MAX_COLORED = 5000
MAX_COLORED_LINES = 300
MAX_COLORED_LINE = 1000
# Where Qt begins a new line of a plain text.
_LINE_END = re.compile("\r\n?|[\n\u2029\ufdd0\ufdd1]")


def rich_parts(text, body, custom):
    """Separate complete fenced blocks for the native KDE highlighter."""
    if "```" not in text and "~~~" not in text:
        return [{"html": body}] if text else []
    result = []
    cursor = 0
    tables = Tables()
    room, rows = MAX_COLORED, MAX_COLORED_LINES
    for m in FENCE.finditer(text):
        prefix = text[cursor : m.start()].strip("\n")
        if prefix:
            result.append({"html": markdown(prefix, custom, tables)})
        code, syntax = m["code"].removesuffix("\n"), LANGUAGES.get(m["lang"].lower(), "")
        if syntax:
            lines = [units(line) for line in _LINE_END.split(code)]
            if units(code) <= room and len(lines) <= rows and max(lines) <= MAX_COLORED_LINE:
                room -= units(code)
                rows -= len(lines)
            else:
                syntax = ""
        result.append({"code": code, "language": m["lang"], "syntax": syntax})
        cursor = m.end()
        if len(result) > 60:
            break
    tail = text[cursor:].strip("\n")
    if tail:
        result.append({"html": markdown(tail, custom, tables)})
    return result


YOUTUBE = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
SPOTIFY = {"open.spotify.com", "play.spotify.com"}
SPOTIFY_KINDS = {
    "track": "Song",
    "artist": "Artist",
    "album": "Album",
    "playlist": "Playlist",
    "show": "Podcast",
    "episode": "Podcast episode",
    "audiobook": "Audiobook",
    "chapter": "Chapter",
}


def _web(value):
    """Parse only web addresses. A site's label never comes from its preview text."""
    if (
        not isinstance(value, str)
        or len(value) > 4096
        or re.search(r'[\s\x00-\x1f\x7f\\<>"\u202a-\u202e\u2066-\u2069]', value)
    ):
        return None
    try:
        parts = urlsplit("https://" + value if value.lower().startswith("www.") else value)
        if (
            parts.scheme in ("https", "http")
            and parts.hostname
            and parts.username is None
            and parts.port != 0
        ):
            return parts
    except ValueError:
        pass
    return None


def is_link(value):
    """A web address or a link within this server, as a post may show it."""
    return bool(_INTERNAL.fullmatch(value) or _web(value))


def _start_at(value):
    if re.fullmatch(r"[0-9]{1,5}", value):
        return int(value)
    match = re.fullmatch(r"(?:([0-9]{1,2})h)?(?:([0-9]{1,4})m)?(?:([0-9]{1,5})s)?", value)
    if not match:
        return 0
    h, m, s = (int(v or 0) for v in match.groups())
    return h * 3600 + m * 60 + s


def _media_link(parts):
    """Make the action URL from a recognized service, kind and id. Drop share parameters."""
    if not parts or parts.port not in (None, 443 if parts.scheme == "https" else 80):
        return None
    host = parts.hostname.rstrip(".")
    path = parts.path.strip("/").split("/")
    if host in SPOTIFY:
        if re.fullmatch(r"intl-[a-z]{2}(?:-[a-zA-Z]{2,4})?", path[0]):
            path = path[1:]
        if len(path) == 3 and path[0] == "embed":
            path = path[1:]
        if len(path) == 4 and path[0] == "user" and path[2] == "playlist":
            path = path[2:]
        if len(path) == 2 and path[0] in SPOTIFY_KINDS and re.fullmatch("[0-9A-Za-z]{22}", path[1]):
            return "Spotify", SPOTIFY_KINDS[path[0]], f"https://open.spotify.com/{path[0]}/{path[1]}"
        return None
    if host not in YOUTUBE:
        return None
    site = "https://music.youtube.com" if host == "music.youtube.com" else "https://www.youtube.com"
    query = parse_qs(parts.query, keep_blank_values=True)
    kind = "Video"
    if host in ("youtu.be", "www.youtu.be") and len(path) == 1:
        ident = path[0]
    elif host in ("youtu.be", "www.youtu.be"):
        return None
    elif path in (["playlist"], ["embed", "videoseries"]):
        ident = query.get("list", [""])[0]
        if re.fullmatch(r"[0-9A-Za-z_-]{13,64}", ident):
            return "YouTube", "Playlist", site + "/playlist?list=" + ident
        return None
    elif path == ["watch"]:
        ident = query.get("v", [""])[0]
    elif path == ["embed", "live_stream"]:
        # Whatever a channel sends now. It has the length of a video's name.
        return None
    elif len(path) == 2 and path[0] in ("live", "shorts", "v", "embed"):
        ident = path[1]
        kind = {"live": "Live", "shorts": "Shorts"}.get(path[0], kind)
    else:
        return None
    if not re.fullmatch(r"[0-9A-Za-z_-]{11}", ident):
        return None
    if kind == "Shorts":
        return "YouTube", kind, "https://www.youtube.com/shorts/" + ident
    start = _start_at(query.get("t", query.get("start", [""]))[0])
    suffix = f"&t={start}s" if 1 <= start <= 86400 and kind == "Video" else ""
    return "YouTube", kind, site + "/watch?v=" + ident + suffix


def _artwork(images):
    # QML compares the prefix against the active Mattermost installation, including its subpath.
    # Only the relative key is ever passed to the existing authenticated media loader.
    result = []
    for image in images[:4] if isinstance(images, list) else []:
        if not isinstance(image, dict):
            continue
        for key in ("secure_url", "url"):
            url = image.get(key)
            if not isinstance(url, str) or len(url) > 4096:
                continue
            site, sep, path = url.partition("/api/v4/")
            if (
                sep
                and (not site or _web(site))
                and re.fullmatch(
                    r"(?:files/[a-zA-Z0-9]+(?:/preview|/thumbnail)?|(?:users|teams|emoji)/[a-zA-Z0-9]+/image)(?:\?_=[0-9]+)?",
                    path,
                )
            ):
                result.append({"site": site, "path": path})
    return result


def _line(value, limit):
    if not isinstance(value, str):
        return ""
    return " ".join(re.sub(r"[\u202a-\u202e\u2066-\u2069]", "", value[:limit]).split())


_SPOTIFY_COVER = re.compile(r"https://i\.scdn\.co/image/[a-fA-F0-9]{40}")
_YOUTUBE_COVER = re.compile(
    r"https://i\.ytimg\.com/vi/[A-Za-z0-9_-]{11}/(?:mqdefault|hqdefault|sddefault|maxresdefault|default)\.jpg"
)
_YOUTUBE_PICTURE = re.compile(
    r"https://i[0-9]*\.ytimg\.com/vi(?:_webp)?/([A-Za-z0-9_-]{11})/[a-z0-9_]+\.(?:jpg|webp)(?:\?[^\s]*)?"
)
# Every video has this picture. Others exist only for some videos, or with a signature.
_YOUTUBE_STILL = "https://i.ytimg.com/vi/{}/hqdefault.jpg"


def _unproxied(address):
    """The address of another site, also when the server rewrote it to its own image proxy."""
    site, proxied, query = address.partition("/api/v4/image?")
    return parse_qs(query).get("url", [""])[0] if proxied else address


def _cover(images, provider, url):
    """One picture for the media loader, which applies the network policy. Never fetch here."""
    found = []
    for image in images[:4] if isinstance(images, list) else []:
        if isinstance(image, dict):
            for key in ("secure_url", "url"):
                value = image.get(key)
                if isinstance(value, str) and len(value) <= 4096:
                    found.append(_unproxied(value))
    if provider == "Spotify":
        return next((address for address in found if _SPOTIFY_COVER.fullmatch(address)), "")
    video = re.search(r"/(?:watch\?v=|shorts/)([A-Za-z0-9_-]{11})(?:&|$)", url)
    for address in found:
        match = _YOUTUBE_PICTURE.fullmatch(address)
        if match and (not video or match[1] == video[1]):
            return address if _YOUTUBE_COVER.fullmatch(address) else _YOUTUBE_STILL.format(match[1])
    # Also when the server could not read the page or keeps no previews.
    return _YOUTUBE_STILL.format(video[1]) if video else ""


def _spotify_layout(card, options):
    """Read only fixed presentation hints. The action URL never carries these parameters."""
    options = {
        key: str(options[key])
        for key in ("theme", "height", "width", "t")
        if isinstance(options.get(key), (int, str))
    }
    if "theme" in options:
        card["dark"] = options["theme"] == "0"
    if "height" in options:
        card["compact"] = options["height"].removesuffix("px") in ("80", "152")
    if "width" in options:
        width = options["width"].removesuffix("px")
        card["embedWidth"] = int(width) if re.fullmatch("[1-9][0-9]{0,3}", width) else 0
    if "t" in options:
        start = _start_at(options["t"])
        card["startSeconds"] = start if 1 <= start <= 86400 else 0


def _spotify_query(card, source):
    options = parse_qs(source.query, keep_blank_values=True)
    _spotify_layout(card, {k: v[0] for k, v in options.items() if len(v) == 1})


def _media_card(media, parts, og=None, title="", description=""):
    provider, kind, url = media
    og = og or {}
    card = dict(
        title=title,
        description=description,
        url=url,
        domain=urlsplit(url).hostname,
        link=next(part for part in reversed(parts) if part).geturl(),
        provider=provider,
        kind=kind,
        artwork=_artwork(og.get("images")),
        fallback=not title,
    )
    if not title:
        label = url.split("/")[-2] if provider == "Spotify" else kind.lower()
        card["title"] = f"{provider} {label}"
    if cover := _cover(og.get("images"), provider, url):
        card["coverUrl"] = cover
    if provider == "Spotify":
        card.update(compact=False, dark=False, embedWidth=0, startSeconds=0)
        _spotify_layout(card, og)
        # A server can strip the original embed's query when canonicalizing
        # a link. Prefer the actual post's options over server defaults.
        for source in (_web(og.get("url")), *parts):
            if source and source.query and _media_link(source) == media:
                _spotify_query(card, source)
    return card


def link_card(embeds, source=None):
    """Prefer server text for a matching media link. Never synthesize track or video metadata."""
    original = _media_link(source)
    fallback = {}
    for embed in embeds if isinstance(embeds, list) else []:
        if not isinstance(embed, dict) or embed.get("type") not in (None, "", "opengraph", "link"):
            continue
        og = embed.get("data") if embed.get("type") != "link" else {}
        parts = _web(embed.get("url"))
        if not parts or not isinstance(og, dict):
            continue
        title = _line(og.get("title"), 300)
        description = _line(og.get("description"), 512)
        media = _media_link(parts)
        if not title and not original:
            # A video still has its picture when the server found no words for it.
            if media and media[0] == "YouTube" and not fallback:
                fallback = _media_card(media, (parts,), og)
            continue
        if original:
            if not media or media[2].partition("&t=")[0] != original[2].partition("&t=")[0]:
                continue
            media = original
        if not media:
            if not fallback:
                fallback = dict(
                    title=title,
                    description=description,
                    url=parts.geturl(),
                    link=parts.geturl(),
                    domain=parts.hostname,
                    provider="",
                    kind="",
                    artwork=[],
                )
            continue
        provider = media[0]
        if og.get("url"):
            target = _web(og["url"])
            if not target or target.hostname.rstrip(".") not in (
                SPOTIFY if provider == "Spotify" else YOUTUBE
            ):
                continue
        if provider == "Spotify":
            wrapper = re.fullmatch(r"Listen to (.+) \| (?:Spotify|.+ on Spotify)", title)
            if wrapper:
                title = re.sub(
                    r" - (?:Album|Single|EP|Song|Compilation|Playlist|Podcast|Episode|Audiobook|Chapter) by .+$",
                    "",
                    wrapper[1],
                )
            description = description.removesuffix("[...]").split(" on Spotify. ")[-1].strip()
            description = re.split(
                r" · (?:song|album|single|ep|playlist|artist|episode|podcast)(?= · |$)",
                description,
                flags=re.I,
            )[0]
        return _media_card(media, (parts, source), og, title, description)
    return _media_card(original, (source,)) if original else fallback


# Parse only the attributes emitted by Spotify's Copy embed code
# action. No HTML document, script, style or iframe is ever loaded.
_FRAME_ATTRIBUTE = re.compile(r"""\s+([a-zA-Z-]+)(?:\s*=\s*(?:"([^"<>]*)"|'([^'<>]*)'|([0-9]+%?)))?""")
_FRAME_FIELDS = {
    "src",
    "width",
    "height",
    "style",
    "data-testid",
    "allow",
    "loading",
    "frameborder",
    "allowfullscreen",
    "title",
    "referrerpolicy",
}


def _spotify_frame(text):
    if len(text) > 8192 or not (match := re.fullmatch(r"<iframe([^<>]*)>\s*</iframe\s*>", text, re.I)):
        return None
    raw = match[1].rstrip()
    attrs = {}
    pos = 0
    while pos < len(raw):
        attr = _FRAME_ATTRIBUTE.match(raw, pos)
        if not attr:
            return None
        name = attr[1].lower()
        if name not in _FRAME_FIELDS or name in attrs:
            return None
        if name != "allowfullscreen" and attr.lastindex == 1:
            return None
        value = html.unescape(attr[2] or attr[3] or attr[4] or "")
        if any(c in value for c in ("<", ">", "\0")):
            return None
        if name == "style" and not re.fullmatch(
            r"\s*border-radius\s*:\s*[0-9]{1,3}px\s*;?\s*", value, re.I
        ):
            return None
        attrs[name] = value
        pos = attr.end()
    source = _web(attrs.get("src"))
    media = _media_link(source)
    if (
        not media
        or source.scheme != "https"
        or source.netloc.lower() != "open.spotify.com"
        or source.path != "/embed" + urlsplit(media[2]).path
    ):
        return None
    return source, attrs


def _preview(message, embeds):
    text = message.strip()
    if text.startswith(("`", "~~~")) or message.lstrip("\r\n").startswith(("    ", "\t")):
        return {}, message
    if "<iframe" in text.lower():
        parsed = _spotify_frame(text)
        if not parsed:
            return {}, message
        source, attrs = parsed
        card = link_card(embeds, source)
        card["link"] = card["url"]
        _spotify_layout(card, attrs)
        return card, ""
    address = text[1:-1] if text.startswith("<") and text.endswith(">") else text
    source = _web(address) if address.lower().startswith(("https://", "http://", "www.")) else None
    card = link_card(embeds, source)
    if source and card.get("provider") and _media_link(source):
        return card, ""
    return card, beside_card(message, card)


_BLOCK = re.compile(r"^(?:\t| {4}| {0,3}(?:[#>]|[-+*]\s|[0-9]+[.)]\s|[-=*~`_]{3,}))")


def beside_card(message, card):
    """Hide a matching edge or standalone address and retain its Spotify options."""
    if not card.get("provider"):
        return message
    lines = message.split("\n")
    nonblank = [i for i, line in enumerate(lines) if line.strip()]
    kept = []
    changed = False
    fence = ""
    inline_code = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence or marker:
            if not fence:
                fence = marker[1]
            elif stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = ""
            kept.append(line)
            continue
        if "`" in line and len(re.findall(r"`+", line)) % 2:
            inline_code = not inline_code
        if (
            not stripped
            or inline_code
            or _BLOCK.match(line)
            or any(c in line for c in ("|", "`", "![", "]("))
        ):
            kept.append(line)
            continue
        words = list(re.finditer(r"\S+", line))
        left, right = 0, len(line)
        for word in words[:1] if len(words) == 1 else [words[0], words[-1]]:
            first = i == nonblank[0] and word is words[0]
            last = i == nonblank[-1] and word is words[-1]
            if not (first or last or len(words) == 1):
                continue
            addr = word[0]
            if addr.startswith("<") and addr.endswith(">"):
                addr = addr[1:-1]
            if addr.endswith((".", ",", "!", "?", ":", ";", ")", "]", "*", "`")):
                continue
            source = _web(addr)
            media = _media_link(source)
            if not media or media[2] != card["url"]:
                continue
            if media[0] == "Spotify" and source.query:
                _spotify_query(card, source)
            if len(words) == 1:
                right = 0
            elif first:
                left = words[1].start()
            elif last:
                right = words[-2].end()
        remaining = line[left:right]
        if remaining == line or _BLOCK.match(remaining):
            kept.append(line)
            continue
        if (
            not remaining
            and i + 1 < len(lines)
            and _BLOCK.match(lines[i + 1])
            and lines[i + 1].startswith(("    ", "\t"))
        ):
            kept.append(line)
            continue
        changed = True
        if remaining:
            kept.append(remaining)
        elif i + 1 < len(lines) and not lines[i + 1].strip():
            while kept and not kept[-1].strip():
                kept.pop()
    if not changed:
        return message
    return "\n".join(kept).strip("\r\n").rstrip()


# Keep Markdown labels, code, and other URLs separate from the address the image replaces.
_GIF_TOKEN = re.compile(
    r"(?P<code>`+[^`]*`+)|"
    r"(?P<image>!?)\[(?P<label>[^\[\]\n]{0,1000})\]\((?P<markdown>(?:https?://|/api/v4/)[^\s)<>]+)(?:\s+\"[^\"]*\")?\)|"
    r"<(?P<angle>https?://[^\s<>]+)>|"
    r"(?<![\w/\[(])(?P<bare>https?://[^\s<>`]+)",
    re.I,
)


def _gif_address(token):
    if token["code"]:
        return ""
    return token["markdown"] or token["angle"] or token["bare"].rstrip(".,!?:;)]}")


def inline_gifs(text, meta):
    """Match post images with their displayed URLs. The media loader applies the network policy."""
    sources = {}
    images = meta.get("images")
    if isinstance(images, dict):
        for url, info in images.items():
            if isinstance(info, dict) and str(info.get("format", "")).lower() == "gif":
                sources[url] = url

    def is_gif(url):
        # While the server's image proxy is on, every picture's address in a message leads through it. A post
        # loaded later has its metadata under those addresses too, but one posted just now still under the
        # pictures' own: Mattermost reads it first and changes the addresses after.
        return (
            isinstance(url, str)
            and len(url) <= 4096  # A link preview's pictures come with addresses of any length.
            and any(
                re.search(r"\.gif(?:[?#]|$)", address, re.I) or address in sources
                for address in (url, _unproxied(url))
            )
        )

    embeds = meta.get("embeds")
    previews = []
    for embed in embeds if isinstance(embeds, list) else []:
        if not isinstance(embed, dict) or embed.get("type") not in ("image", "opengraph", "link"):
            continue
        url = embed.get("url")
        if not isinstance(url, str) or not _web(url):
            continue
        data = embed.get("data") or {}
        if isinstance(data, dict):
            if str(data.get("format", "")).lower() == "gif":
                sources[url] = url
            pictures = data.get("images")
            if not is_gif(url) and isinstance(pictures, list):
                for picture in pictures[:4]:
                    if not isinstance(picture, dict):
                        continue
                    src = picture.get("secure_url") or picture.get("url")
                    if is_gif(src) and not _media_link(_web(url)):
                        sources[url] = src
                        break
        if is_gif(url):
            previews.append(url)

    files = meta.get("files") or []
    uploaded = {
        f.get("id")
        for f in files
        if isinstance(f, dict)
        and isinstance(f.get("id"), str)
        and (
            str(f.get("mime_type")).lower().startswith("image/gif")
            or str(f.get("name")).lower().endswith(".gif")
        )
    }
    matches = {}
    for part in _GIF_TOKEN.finditer(text):
        url = _gif_address(part)
        if not url or len(url) > 4096:
            continue
        file = re.search(r"/api/v4/files/([A-Za-z0-9]+)$", url)
        share = re.fullmatch(
            r"https://(?:www\.)?giphy\.com/gifs/(?:[A-Za-z0-9_-]+-)?([A-Za-z0-9]{5,64})(?:\?[^\s]+)?", url
        )
        if is_gif(url) or file and (file[1] in uploaded or part["image"]):
            matches[url] = sources.get(url, url)
        elif share:
            matches[url] = f"https://media.giphy.com/media/{share[1]}/giphy.gif"
        if len(matches) >= 8:
            break
    if not text.strip():
        for url in previews[:8]:
            matches[url] = sources.get(url, url)
    return [{"url": url, "source": source} for url, source in matches.items()]


def beside_gifs(text, ready):
    """Change presentation only after the corresponding image has decoded."""

    def omit(match):
        address = _gif_address(match)
        if not address or address not in ready:
            return match[0]
        if match["image"] and text[: match.start()].endswith("[") and text.startswith("](", match.end()):
            return match[0]  # All there is to click on in the link around it.
        if match["markdown"] and not match["image"]:
            label = match["label"].strip()
            if label != address and label.lower() not in ("", "gif", "giphy"):
                return match[0]
        return match[0][len(address) :] if match["bare"] else ""

    return _GIF_TOKEN.sub(omit, text).strip()


# How many pictures the cards of one message can show.
CARD_PICTURES = 20
# In a list Qt needs far more time for each of them.
MAX_BREAKS = 1000
_BREAK = re.compile(
    r"(?m)(?P<fence>^[ \t]{0,3}(?P<mark>`{3,}+|~{3,}+)[^\n]*\n[\s\S]*?"
    r"(?:^[ \t]{0,3}(?P=mark)[`~]*[ \t]*(?:\n|$)|\Z))|(?<=[^ \t\n])[ \t]*+\\?\n(?=[^\n])"
    rf"(?P<pictures>(?=(?:{_IN_CODE.pattern}[ \t]*)++$))?"
)
_PICTURES = re.compile(rf"\s*(?:{_NUMBER.pattern}\s*)+")
_ROW = re.compile(rf"<(p|h[1-6])\b[^>]*>(?:<span[^>]*>)?{_DRAWN}([0-9 ]+){_DRAWN}(?:</span>)?</\1>")


def _in_lines(text):
    """Read the Markdown of a card. Each of its lines begins a new one, as in Mattermost."""

    def read(line_break):
        def between(match):
            if match["fence"]:
                return match[0]
            # A line of pictures stands alone, also right below a list.
            return line_break if match["pictures"] is None else "\n\n"

        return _document(_BREAK.sub(between, text))

    def blocks(doc):
        block = doc.begin()
        while block.isValid():
            yield block.position(), "".join(block.text().split()), block.textList() is not None
            block = block.next()

    plain = read("\n")
    items = list(blocks(plain))
    if not any(listed for _, _, listed in items):
        return read("  \n")
    if text.count("\n") > MAX_BREAKS:
        return plain
    # Qt takes a new line in a list for a new item of it. The text without them tells which are items.
    doc = read("  \n")
    lines, joins = blocks(doc), []
    for _, whole, listed in items:
        _, found, _ = next(lines, (0, "", False))
        while len(found) < len(whole):
            position, more, _ = next(lines, (0, None, False))
            if more is None:
                return plain
            found += more
            if listed:
                joins.append(position)
        if found != whole:
            return plain
    cursor = QTextCursor(doc)
    cursor.beginEditBlock()
    for position in joins:
        # One character takes the place of another, so the other positions stay right.
        cursor.setPosition(position)
        cursor.deletePreviousChar()
        cursor.insertText("\u2028")
    cursor.endEditBlock()
    return doc


def _draw(doc, pictures, room):
    """Set apart the lines with nothing but pictures, for as many as there is room for."""
    block = doc.begin()
    while block.isValid():
        text = block.text()
        if _MARK in text and _PICTURES.fullmatch(text) and not block.textList():
            numbers = _NUMBER.findall(text)
            cursor = QTextCursor(block)
            quoted = block.blockFormat().hasProperty(QTextFormat.Property.BlockQuoteLevel)
            if len(numbers) <= room and not quoted and not cursor.currentTable():
                room -= len(numbers)
                cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(_DRAWN + " ".join(numbers) + _DRAWN, QTextCharFormat())
        block = block.next()


@lru_cache(maxsize=256)
def card_parts(text, room=CARD_PICTURES):
    """The text of a card in order: its words as HTML, and the pictures on lines of their own.

    A line with more pictures than there is room for stays text, with a link for each."""
    if not text.strip():
        return ()
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "…"
    text, pictures = _marked(Tables().limit(text))
    doc = _in_lines(TOKENS.sub(lambda match: _token(match, None), text))
    if pictures and room > 0:
        _draw(doc, pictures, room)
    parts = []
    pieces = _ROW.split(_body(doc)) if pictures else [_body(doc)]
    for i, piece in enumerate(pieces):
        if i % 3 == 0 and re.sub(r"<(?!hr\b)[^>]*>", "", piece).strip():
            parts.append({"html": _unmarked(piece, pictures)})
        elif i % 3 == 2:
            drawn = [_picture(number, pictures) for number in piece.split()]
            parts.append({"pictures": [_shown(picture) for picture in drawn if picture]})
    return tuple(parts)


def _shown(picture):
    return {
        "name": _name(picture),
        "url": picture["url"],
        "link": picture["link"] or "",
        "width": int(picture["width"] or 0),
        "height": int(picture["height"] or 0),
    }


def card_words(text):
    """The words of a card alone, with a link for each picture."""
    return "".join(part["html"] for part in card_parts(text, 0))


def _card_links(cards):
    """Where the links in the cards of a post lead, for the keyboard and the remote."""
    for card in cards:
        yield from (card["title_link"], card["author_link"])
        main = card["text"] or ("" if card["title"] else card["fallback"])
        texts = [(card["pretext"], 0), (main, card["room"])]
        for text, room in (*texts, *((field["value"], 0) for field in card["fields"])):
            # Every address that opens has one of these.
            if "/" in text or "www." in text:
                for part in card_parts(text, room):
                    yield from (html.unescape(url) for url in _ANCHOR.findall(part.get("html", "")))
                    yield from (one["link"] or one["url"] for one in part.get("pictures", ()))


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _rows(value, limit):
    """Only objects, and no more than anyone would read, whatever a server sends."""
    return [v for v in value if isinstance(v, dict)][:limit] if isinstance(value, list) else []


def _attachments(value):
    """The cards of an integration, or of any member who writes the same into a message."""
    left, room, tables = 2 * MAX_TEXT, CARD_PICTURES, Tables()

    def short(row, *keys):
        nonlocal left
        for key in keys:
            text = row.get(key)
            text = text if isinstance(text, str) else "" if text is None else json.dumps(text)
            row[key] = text if len(text) <= left else text[:left] + "…"
            left -= min(left, len(text))
        return row

    result = []
    for card in _rows(value, 20):
        card = short(dict(card), "pretext", "author_name", "title", "text", "fallback", "footer")
        card.update({key: tables.limit(card[key]) for key in ("pretext", "text", "fallback")})
        # A message shows so many pictures, however many cards they are in.
        card["room"] = room
        room = max(0, room - (card["text"] or card["fallback"]).count("!["))
        for key in ("author_icon", "author_link", "footer_icon", "image_url", "thumb_url", "title_link"):
            address = card.get(key)
            card[key] = address if isinstance(address, str) and len(address) <= 4096 else ""
        card["fields"] = [short(dict(field), "title", "value") for field in _rows(card.get("fields"), 50)]
        for field in card["fields"]:
            field["value"] = tables.limit(field["value"])
        card["actions"] = [
            dict(
                act,
                name=label(act.get("name"), 64, " "),
                options=[
                    dict(o, text=label(o.get("text"), 128, " ")) for o in _rows(act.get("options"), 200)
                ],
            )
            for act in _rows(card.get("actions"), 25)
        ]
        result.append(card)
    return result


def decorate_people(row, users):
    """Project the current directory onto a fresh row or shallow copy of a displayed row."""
    user = users.get(row.get("user_id"))
    row["author"] = (
        dict(user)
        if user is not None
        else {
            "id": row.get("user_id", ""),
            "username": str(_mapping(row.get("props")).get("override_username") or "…")[:128],
        }
    )
    if row["reacts"]:
        row["reacts"] = [
            dict(group, users=[display(users.get(uid, {})) for uid in group["ids"]])
            for group in row["reacts"]
        ]


def plain_row(post, users, saved):
    """The row of a post with content that Matty cannot show: its words as they were written, if it has any."""
    row = {key: post[key] for key in ("id", "create_at", "update_at") if key in post}
    for key in ("user_id", "channel_id", "root_id"):
        row[key] = post[key] if isinstance(post.get(key), str) else ""
    row = decorate(row | {"message": "*This message cannot be shown.*"}, users, saved)
    text = post.get("message")
    if isinstance(text, str) and text.strip():
        row["message"] = text
        row["body"] = f'<p style="white-space: pre-wrap;">{html.escape(text[:MAX_TEXT])}</p>'
        row["parts"] = [{"html": row["body"]}]
    return row


def decorate(post, users, saved, body=None, custom=None, *, link_previews=True, own_words=None):
    """A post as a row of the chat. Own words are those to draw if its quote is shown elsewhere."""
    p = dict(post)
    p["metadata"] = meta = _mapping(p.get("metadata"))
    p["props"] = props = _mapping(p.get("props"))
    p["message"] = p.get("message") or ""
    p["type"] = p.get("type") or ""
    p["body"] = body if body is not None else markdown(p["message"], custom)
    custom = custom or {}
    p["custom"] = [
        {"name": n, "id": custom[n]}
        for n in dict.fromkeys(re.findall(r":([a-zA-Z0-9_+-]+):", p["message"]))
        if n in custom
    ][:20]
    p["files"] = _rows(meta.get("files"), 50) or [
        {"id": x, "name": "Attachment"} for x in p.get("file_ids") or []
    ]
    p["attachments"] = _attachments(props.get("attachments"))
    p["saved"] = p["id"] in saved
    if not p["message"] and not p["files"] and not p["attachments"] and p["type"].startswith("custom_"):
        p["message"] = p["type"].replace("_", " ")
        p["body"] = markdown(p["message"])
    # The client caches body by the original text. Two identical messages can have different embeds.
    text = p["message"] if own_words is None else own_words
    p["linkCard"], shown = _preview(text, meta.get("embeds")) if link_previews else ({}, text)
    shown_body = p["body"] if shown == p["message"] else markdown(shown, custom) if shown else ""
    p["parts"] = rich_parts(shown, shown_body, custom)
    p["inlineGifs"] = []
    if "http" in shown.lower() or "/api/v4/files/" in shown or meta.get("embeds"):
        if not shown.strip() and own_words is None and not p["linkCard"].get("provider"):
            # Some integrations send only an image embed. Always leave a usable fallback.
            previews = inline_gifs("", meta)
            if previews:
                shown = "\n".join(item["url"] for item in previews)
                p["parts"] = [{"html": markdown(shown, custom)}]
        prose = []
        cursor = 0
        for fence in FENCE.finditer(shown):
            prose.append(shown[cursor : fence.start()].strip("\n"))
            cursor = fence.end()
        prose.append(shown[cursor:].strip("\n"))
        for part, raw in zip((p for p in p["parts"] if "html" in p), filter(None, prose)):
            gifs = inline_gifs(raw, meta)
            if gifs:
                part["gifText"] = raw
                for item in gifs:
                    if item not in p["inlineGifs"] and len(p["inlineGifs"]) < 8:
                        p["inlineGifs"].append(item)
    p["largeEmoji"] = emoji_only(text, custom)
    # A normal message, or the plugin's *_copy fallback, can carry arbitrary
    # props. Only the two canonical types replace their text with an active card.
    p["clip"] = p["plan"] = ""
    for kind in ("clip", "plan"):
        if p.get("type") == "custom_villanet_" + kind:
            ident = props.get("villanet_" + kind + "_id")
            if isinstance(ident, str) and SHARE_ID.fullmatch(ident):
                p[kind] = ident
                p["parts"], p["inlineGifs"], p["linkCard"] = [], [], {}
                p["clipGone"] = kind == "clip" and "villanet_clip_gone" in props
                p["clipTitle"] = str(props.get("villanet_clip_title") or "")[:512]
                p["clipStreamer"] = str(props.get("villanet_clip_streamer") or "")[:128]
                ms = str(props.get("villanet_clip_duration_ms") or "")
                p["clipDuration"] = int(ms) if re.fullmatch("[0-9]{1,10}", ms) else 0
                start = str(props.get("villanet_plan_starts_at") or "")
                p["planStart"] = int(start) if re.fullmatch("[0-9]{1,13}", start) else 0
            break
    # The links and mentions of a quote count wherever it is shown.
    p["links"], p["mentionNames"] = message_links(
        p["parts"] if own_words is None else [{"html": p["body"]}]
    )
    # The card replaces its matching bare address in the rendered prose.
    # Keep that destination available to remote users, without duplicating
    # a short link or a Markdown link already represented by the same card.
    card = p["linkCard"]
    if card and len(p["links"]) < 64 and card["url"] not in p["links"]:
        if not card.get("provider") or not any(
            (media := _media_link(_web(link))) and media[2] == card["url"] for link in p["links"]
        ):
            p["links"].append(card["url"])
    for url in _card_links(p["attachments"]):
        if len(p["links"]) >= 64:
            break
        if url not in p["links"] and is_link(url):
            p["links"].append(url)
    reactions = {}
    for r in _rows(meta.get("reactions"), 10_000):
        name, person = r.get("emoji_name"), r.get("user_id")
        if not isinstance(name, str) or not isinstance(person, str):
            continue
        entry = reactions.setdefault(
            name,
            {
                "name": name,
                "emoji": EMOJI.get(name, ":" + name + ":"),
                "image": custom.get(name, ""),
                "ids": [],
            },
        )
        entry["ids"].append(person)
    p["reacts"] = list(reactions.values())
    decorate_people(p, users)
    return p
