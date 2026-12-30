"""Find the message that a reply quotes.

Mattermost does not record it. Its Quote button and Matty's on every platform write the text into
the message box with "> " in front of each line, and the person answers below it.
"""

import re
from bisect import bisect_right
from functools import lru_cache
from itertools import accumulate

from .conversations import number
from .emoji import EMOJI
from .formatting import one_line

_QUOTED = re.compile(r" {0,3}> ?(.*)")
_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
_LANGUAGE = re.compile(r"(?m)^([ \t>]*`{3,})[^\n`]*$")
_LINK = re.compile(r"(?<!!)\[([^\[\]]{0,1024})\]\([^()\s]{0,2048}\)")
_EMOJI = re.compile(r":([\w+-]{1,64}):")
_INDENT = re.compile(r"(?m)^[ \t>]+")
_LEAD = re.compile(r"(?m)^(?:[-+*|:=_][-+*|:=_ \t]*$|[-+*][ \t]+|#{1,6}[ \t]+)")
# Mattermost shows the address in <https://example.org> or <ana@example.org> without the signs.
_ADDRESS = re.compile(r"<(?=[^ \t\n<>]+>)((?:www[0-9]{0,3}\.|[^ \t\n<>]+?(?:@|:/))[^ \t\n<>]+)>")
# A word of a script with spaces between its words, or else one character. "Quote selection" writes
# its own Markdown for what was selected, _so_ for *so*, so marks are left out.
_WORD = re.compile(r"[^\W_\u0900-\u1dff\u2000-\U0010ffff]+|[^\s_*~`\\|\[\]\u200d\ufe0f]")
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
    return bool(line.strip() and not _FENCE.match(line) and _plain(_key(line)).strip())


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


def _shown(message):
    """The words of a message without what it quotes itself, or that if it has no others."""
    own, quoted = _parts(message)
    return own if own.strip() else quoted


@lru_cache(maxsize=1024)
def excerpt(message):
    """The words of a message for the line above a reply, without what the message quotes itself."""
    return one_line(_LANGUAGE.sub(r"\1", _shown(message)))


def _key(text):
    """What two ways to write the same words have in common, with a space around each word."""
    text = _LEAD.sub("", _INDENT.sub("", _LANGUAGE.sub(r"\1", text)))
    text = _LINK.sub(r"\1", _ADDRESS.sub(r"\1", text))
    text = _EMOJI.sub(lambda m: EMOJI.get(m[1], m[0]), text)
    return " ".join(["", *_WORD.findall(text), ""])


def _plain(key):
    """A key without the signs that tell "x > 5" from "x < 5"."""
    return key.replace("< ", "").replace("> ", "")


class _Words:
    """The keys of a message, of its own words alone and of what it quotes."""

    def __init__(self, whole, own, quoted):
        self.whole, self.own, self.quoted = whole, own, quoted
        # For what was selected from the middle of a word.
        self.joined = own.replace(" ", "")
        self.both_joined = self.joined + "\n" + whole.replace(" ", "") if quoted else self.joined


class _Message:
    """A message as written and with its own words alone, and its keys with and without < and >."""

    def __init__(self, message):
        message = re.sub("\r\n?", "\n", message)
        own, quoted = _parts(message)
        self.text, self.own_text = message.strip(), own.strip()
        whole = _key(message)
        keys = (whole, _key(own), _key(quoted)) if quoted else (whole, whole, "")
        self.signed = self.plain = _Words(*keys)
        if "<" in whole or ">" in whole:
            self.plain = _Words(*map(_plain, keys))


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
        self.messages = {text: known.get(text) or _Message(text) for text in {row[3] for row in texts}}
        # What stands before a reply decides. Usually only a new message was added behind it.
        self.found = {}
        if held:
            changed = min((at for (at, *_) in {*held.texts} ^ {*texts}), default=float("inf"))
            self.found = {asked: found for asked, found in held.found.items() if asked[2] <= changed}
        self.rows, self.by_text, self.by_key, self.by_plain = [], {}, {}, {}
        for at, pid, writer, text in texts:
            row = at, pid, writer, self.messages[text]
            # Somebody who only quoted wrote none of it.
            if not row[3].own_text:
                continue
            self.rows.append(row)
            for words in {row[3].text, row[3].own_text}:
                self.by_text.setdefault(words, []).append(row)
            for keys, index in ((row[3].signed, self.by_key), (row[3].plain, self.by_plain)):
                for key in {keys.own, row[3].plain.own.strip() and keys.whole}:
                    index.setdefault(key, []).append(row)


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

        The post, whether its writer can be named, the words, and those below. Nobody is named if
        somebody else in the thread wrote the same, or if the words are not quite the post's own.
        """
        posts, thread = self._thread(reply["root_id"])
        asked = reply["id"], said(reply), number(reply.get("create_at"))
        if asked not in thread.found:
            thread.found[asked] = _find(*asked[1:], thread)
        pid, *rest = thread.found[asked]
        return posts.get(pid), *rest


def _find(text, at, thread):
    for words, below in split(text):
        key = _key(words)
        plain = _plain(key)

        def before(rows):
            return [row for row in rows or () if row[0] < at]

        exact = before(thread.by_text.get(words.strip()))
        rows, everywhere = [], True
        if plain.strip():
            rows = before(thread.by_key.get(key))
            # A "?" stands in many messages.
            near = []
            if not exact and not rows and _TELLING.search(words):
                near, everywhere = _near(plain, at, thread.rows)
                rows = _part_of(key, plain, near, "signed")
            if not exact and not rows:
                # Whoever wrote "x > 5" is not named for "x < 5".
                everywhere = False
                rows = before(thread.by_plain.get(plain)) or _part_of(plain, plain, near, "plain")
        if exact or rows:
            # For *so* and _so_ it can be either.
            certain = everywhere and len({writer for _, _, writer, _ in exact + rows}) == 1
            _, pid, _, message = (exact or rows)[-1]
            return pid, certain and _wrote(message, words, key), words, below
    return None, False, "", None


def _wrote(message, words, key):
    """Whether the words that stand above the reply, of a quote with this key, are the message's own ones.

    They need not be. A quote can run into what the message quotes itself, and letters are also
    looked for without their spaces, of which one more or less can turn the sense around.
    """
    # The first and the last word can be the rest of a longer one.
    shown = _shown(words)
    return (key if shown == words else _key(shown)).strip() in message.signed.own


def _near(plain, at, rows):
    """The messages with these letters in a row, and whether all of them were searched."""
    window = []
    left = _SEARCHED
    for row in reversed(rows):
        if row[0] >= at:
            continue
        if left <= 0:
            break
        left -= len(row[3].signed.own) + len(row[3].signed.quoted)
        window.append(row)
    return _having(
        plain.replace(" ", ""), window[::-1], lambda message: message.plain.both_joined
    ), left > 0


def _having(part, rows, text):
    """The rows with this part in the text of their message.

    The texts are searched as one. In a long text Python takes a number of steps like its length, but
    in a short one like its length times that of the part, and somebody can write hundreds of those.
    """
    texts = [text(row[3]) for row in rows]
    starts = [0, *accumulate(len(each) + 1 for each in texts)]
    texts = "\n".join(texts)
    found = []
    at = texts.find(part)
    while at >= 0:
        after = bisect_right(starts, at)
        found.append(rows[after - 1])
        at = texts.find(part, starts[after])
    return found


def _part_of(key, plain, near, kind):
    """The messages that a part was selected from."""

    def having(rows, words):
        return _having(key, rows, lambda message: getattr(getattr(message, kind), words))

    found = having(near, "own")
    if not found:
        # Whoever quoted that part before did not write it.
        quoting = [row for row in near if getattr(row[3], kind).quoted]
        again = {pid for _, pid, *_ in having(quoting, "quoted")}
        found = [row for row in having(quoting, "whole") if row[1] not in again]
    letters = plain.replace(" ", "")
    if not found and len(letters) >= _PART and not (letters[0].isdigit() or letters[-1].isdigit()):
        found = _having(key.replace(" ", ""), near, lambda message: getattr(message, kind).joined)
    return found
