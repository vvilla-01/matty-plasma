"""Find the message that a reply quotes.

Mattermost does not record it. Its Quote button and Matty's on every platform write the text into
the message box with "> " in front of each line, and the person answers below it.
"""

import re
from functools import lru_cache

from .conversations import number
from .emoji import EMOJI
from .formatting import one_line

_QUOTED = re.compile(r" {0,3}> ?(.*)")
_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_LANGUAGE = re.compile(r"(?m)^([ \t>]*`{3,})[^\n`]*$")
_LINK = re.compile(r"(?<!!)\[([^\[\]]{0,1024})\]\([^()\s]{0,2048}\)")
_EMOJI = re.compile(r":([\w+-]{1,64}):")
_LEAD = re.compile(r"(?m)^[ \t>]*(?:[-+*|:=_][-+*|:=_ \t]*$|[-+*][ \t]+|#{1,6}[ \t]+)")
# A word of a script with spaces between its words, or else one character. "Quote selection" writes
# its own Markdown for what was selected, _so_ for *so*, so marks are left out.
_WORD = re.compile(r"[^\W_\u0900-\u1dff\u2000-\U0010ffff]+|[^\s_*~`\\<>|\[\]\u200d\ufe0f]")
_TELLING = re.compile(r"[^\W_]|[\u2190-\U0010ffff]")
# People also select from the middle of a word. Fewer letters than this turn up in other words.
_PART = 12
# How many characters of the messages before a reply are searched for a part of one, from the newest
# back. A thread can be full of long ones.
_SEARCHED = 200_000


def _lines(message):
    """The lines of a message, each with what it quotes, or None."""
    fence = ""
    for line in re.sub("\r\n?", "\n", message).split("\n"):
        mark = _FENCE.match(line)
        quoted = None
        if fence:
            if mark and mark[1].startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif mark:
            fence = mark[1]
        else:
            quoted = _QUOTED.match(line)
        yield line, quoted and quoted[1]


def _continues(line):
    return bool(line.strip() and not _FENCE.match(line) and _key(line).strip())


@lru_cache(maxsize=1024)
def split(message):
    """The ways to read the first quote in a message.

    Each is the quoted text and the words below it, or None for those if other words come first.
    """
    lines = list(_lines(message)) if ">" in message else []
    start = next((at for at, (_, quoted) in enumerate(lines) if quoted is not None), len(lines))
    end = start
    while end < len(lines) and lines[end][1] is not None:
        end += 1
    quote = [quoted for _, quoted in lines[start:end]]
    if not _TELLING.search("".join(quote)):
        # A face, >:( , unless it is written as a quote with an answer.
        rest = [line.strip() for line, _ in lines[end:]]
        if not (
            "".join(quote).strip()
            and lines[start][0].lstrip().startswith("> ")
            and any(rest)
            and not rest[0]
        ):
            return ()
    led = any(line.strip() for line, _ in lines[:start])
    # For Markdown, lines right below a quote belong to it, and people paste several lines behind
    # one mark. But Matty before 0.45 put the answer there. A block of code ends the quote, and so
    # does a line that has no words to look for.
    more = end
    while more < len(lines) and lines[more][1] is None and _continues(lines[more][0]):
        more += 1
    ways = []
    for stop in dict.fromkeys((more, end)):
        words = "\n".join(quote + [line for line, _ in lines[end:stop]]).strip("\n")
        ways.append((words, None if led else "\n".join(line for line, _ in lines[stop:]).strip("\n")))
    return tuple(ways)


def _parts(message):
    """The own words of a message, and those it quotes."""
    if ">" not in message:
        return message, ""
    lines = list(_lines(message))
    own = "\n".join(line for line, quoted in lines if quoted is None)
    return own, "\n".join(quoted for _, quoted in lines if quoted is not None)


@lru_cache(maxsize=1024)
def excerpt(message):
    """The words of a message for the line above a reply, without what the message quotes itself."""
    own, quoted = _parts(message)
    return one_line(_LANGUAGE.sub(r"\1", own if own.strip() else quoted))


def _key(text):
    """What two ways to write the same words have in common, with a space around each word."""
    text = _LEAD.sub("", _LINK.sub(r"\1", _LANGUAGE.sub(r"\1", text)))
    text = _EMOJI.sub(lambda m: EMOJI.get(m[1], m[0]), text)
    return " ".join(["", *_WORD.findall(text), ""])


class _Message:
    """A message as written and with its own words alone, and the keys of both and of what it quotes."""

    def __init__(self, message):
        message = re.sub("\r\n?", "\n", message)
        own, quoted = _parts(message)
        self.text, self.own_text = message.strip(), own.strip()
        self.whole = self.own = _key(message)
        self.quoted = ""
        if quoted:
            self.own, self.quoted = _key(own), _key(quoted)
        # For what was selected from the middle of a word.
        self.joined = [key.replace(" ", "") for key in dict.fromkeys((self.own, self.whole))]


def said(post):
    text = post.get("message")
    return text if isinstance(text, str) else ""


def _place(post):
    return number(post.get("create_at")), str(post.get("id"))


class _Thread:
    """The messages of a thread, oldest first, and what its replies were found to quote."""

    def __init__(self, texts, held):
        self.texts = texts
        known = held.messages if held else {}
        self.messages = {text: known.get(text) or _Message(text) for *_, text in texts}
        # What stands before a reply decides. Usually only a new message was added behind it.
        self.found = {}
        if held:
            changed = min((at for (at, *_) in {*held.texts} ^ {*texts}), default=float("inf"))
            self.found = {asked: found for asked, found in held.found.items() if asked[2] <= changed}
        self.rows, self.by_text, self.by_key = [], {}, {}
        for at, pid, writer, text in texts:
            row = at, pid, writer, self.messages[text]
            # Somebody who only quoted wrote none of it.
            if not row[3].own_text:
                continue
            self.rows.append(row)
            for words in {row[3].text, row[3].own_text}:
                self.by_text.setdefault(words, []).append(row)
            for key in {row[3].own, row[3].own.strip() and row[3].whole}:
                self.by_key.setdefault(key, []).append(row)


class Quotes:
    """Look up quotes in the threads of one conversation.

    A result is kept until something before the reply changes.
    """

    def __init__(self):
        self._threads = {}
        self._kept = {}

    def read(self, posts):
        """Take the posts as they are now."""
        self._threads = {}
        for post in posts:
            root = post.get("root_id") or post.get("id")
            if isinstance(root, str):
                self._threads.setdefault(root, []).append(post)

    def _thread(self, root):
        """The posts of a thread and what is known of them."""
        posts = self._threads.get(root, [])
        if isinstance(posts, list):
            posts.sort(key=_place)
            texts = [(*_place(post), str(post.get("user_id")), said(post)) for post in posts]
            kept = self._kept.get(root)
            if not kept or kept.texts != texts:
                kept = self._kept[root] = _Thread(texts, kept)
            posts = self._threads[root] = {post.get("id"): post for post in posts}, kept
        return posts

    def source(self, reply):
        """What a reply quotes.

        The post, whether nobody else in the thread wrote the same, the words, and those below.
        """
        posts, thread = self._thread(reply["root_id"])
        asked = reply["id"], said(reply), number(reply.get("create_at"))
        if asked not in thread.found:
            thread.found[asked] = _find(*asked[1:], thread)
        pid, *rest = thread.found[asked]
        return posts.get(pid), *rest


def _signs(text):
    return re.sub("[^<>]", "", text)


def _find(text, at, thread):
    for words, below in split(text):
        key = _key(words)
        letters = key.replace(" ", "")
        same = [row for row in thread.by_key.get(key, ()) if row[0] < at] if letters else []
        exact = [row for row in thread.by_text.get(words.strip(), ()) if row[0] < at]
        rows, writers, everywhere = exact or same, exact + same, True
        if exact:
            # Marks are left out of the key, but "x > 5" is not "x < 5". For *so* and _so_ it can be
            # either.
            signs = _signs(words)
            writers = exact + [
                row
                for row in same
                if (key == row[3].own and signs == _signs(row[3].own_text))
                or (key == row[3].whole and signs == _signs(row[3].text))
            ]
        # A "?" stands in many messages.
        elif not same and letters and _TELLING.search(words):
            rows, everywhere = _part_of(key, letters, at, thread.rows)
            writers = rows
        if rows:
            certain = everywhere and len({writer for _, _, writer, _ in writers}) == 1
            return rows[-1][1], certain, words, below
    return None, False, "", None


def _part_of(key, letters, at, rows):
    """The messages that a part was selected from, and whether all of them were searched."""
    near = []
    left = _SEARCHED
    for row in reversed(rows):
        if row[0] >= at:
            continue
        if left <= 0:
            break
        left -= len(row[3].own) + len(row[3].quoted)
        if any(letters in joined for joined in row[3].joined):
            near.append(row)
    near.reverse()
    for fits in (
        lambda said: key in said.own,
        # Whoever quoted that part before did not write it.
        lambda said: key in said.whole and key not in said.quoted,
        lambda said: (
            len(letters) >= _PART
            and not (letters[0].isdigit() or letters[-1].isdigit())
            and letters in said.joined[0]
        ),
    ):
        found = [row for row in near if fits(row[3])]
        if found:
            return found, left > 0
    return [], True
