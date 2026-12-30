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


def _keys(message):
    """A message as written and with its own words alone, and the keys of both and of what it quotes."""
    message = re.sub("\r\n?", "\n", message)
    own, quoted = _parts(message)
    whole = _key(message)
    said = message.strip(), own.strip()
    return (said, whole, _key(own), _key(quoted)) if quoted else (said, whole, whole, "")


def said(post):
    text = post.get("message")
    return text if isinstance(text, str) else ""


class Quotes:
    """Look up quotes in the threads of one conversation. A result is kept until its thread changes."""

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
        """The posts of a thread with their keys, and what was found in it."""
        posts = self._threads.get(root, [])
        if isinstance(posts, list):
            texts = [(post.get("id"), post.get("user_id"), said(post)) for post in posts]
            kept, keys, found = self._kept.get(root, (None, {}, {}))
            if kept != texts:
                keys, found = {text: keys.get(text) or _keys(text) for *_, text in texts}, {}
                self._kept[root] = texts, keys, found
            posts = self._threads[root] = {post.get("id"): post for post in posts}, keys, found
        return posts

    def source(self, reply):
        """What a reply quotes.

        The post, whether nobody else in the thread wrote the same, the words, and those below.
        """
        posts, keys, found = self._thread(reply["root_id"])
        asked = reply["id"], said(reply)
        if asked not in found:
            at = number(reply.get("create_at"))
            earlier = [post for post in posts.values() if number(post.get("create_at")) < at]
            found[asked] = _find(said(reply), [(post, *keys[said(post)]) for post in earlier])
        pid, *rest = found[asked]
        return posts.get(pid), *rest


def _find(text, thread):
    # Somebody who only quoted wrote none of it.
    thread = [row for row in thread if row[1][1]]
    for words, below in split(text):
        key = _key(words)
        letters = key.replace(" ", "")
        # Marks are left out of the key, but "x > 5" is not "x < 5".
        tries = [lambda said, whole, own, quoted: words.strip() in said]
        if letters:
            tries.append(lambda said, whole, own, quoted: key == own or key == whole and own.strip())
        # A "?" stands in many messages.
        if letters and _TELLING.search(words):
            tries += [
                # A part of it was selected. Whoever quoted that part before did not write it.
                lambda said, whole, own, quoted: key in own,
                lambda said, whole, own, quoted: key in whole and key not in quoted,
            ]
            if len(letters) >= _PART and not (letters[0].isdigit() or letters[-1].isdigit()):
                tries.append(lambda said, whole, own, quoted: letters in own.replace(" ", ""))
        for fits in tries:
            posts = [post for post, *keys in thread if fits(*keys)]
            if posts:
                last = max(posts, key=lambda post: number(post.get("create_at")))
                return last["id"], len({post.get("user_id") for post in posts}) == 1, words, below
    return None, False, "", None
