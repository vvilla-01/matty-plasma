#!/usr/bin/env python3
"""Build a read-only English keypad index from local Moby Word Lists files.

Download common.txt, freq.txt and freq-int.txt from the public-domain collection
at https://www.gutenberg.org/files/3201/3201-h/3201-h.htm then run
python3 tools/build_keypad.py DIRECTORY. The application never downloads data.
"""

import hashlib
import re
import sys
from pathlib import Path

SOURCES = {
    "freq.txt": "ace4ecc06acf0d3df397cf4d680d0d9c7a308e4860c10eb9b9edf2f4e31076c9",
    "freq-int.txt": "179f741bbedba1aec01c134a2f399518d46372acb79995ed19ead76a8c55410b",
    "common.txt": "c7aa03c522e9e28bba1db692372119f21c73c646671af24b53a840e2d6f84fa7",
}
KEYS = str.maketrans("abcdefghijklmnopqrstuvwxyz", "22233344455566677778889999")

# Prefer conversational vocabulary over older formal or technical usages.
CHAT = """
a i hi hey hello good home gone hood world yes no ok okay thanks thank you see me
he so by if or an as am oh ah ha ha ok pm tv we no be up yo of
we are on go to do at it im is can be in my us up its you your for the and of
now how have here there what when where why who new more like love that this all
just need want great cool nice well done sure happy birthday later today tomorrow
morning night tonight evening weekend soon ready wait away back time late sorry
please again help call talk join voice room chat message text team meeting meet
send read reply post clip clips live watch watching play game games gaming stream
audio video volume sound mute mic camera headset headphones remote phone online
offline everyone friends family house work out lunch dinner coffee pizza food
quick check try link share file photo picture movie show music news update
matty mattermost mumble kde plasma qubes linux fedora selinux android bigscreen
wifi server channel log login password code settings app plugin bug fix test
lol haha yeah yep nope wow nice thx cya brb afk idk btw omg dm ping emoji gif tv
""".split()


def build(folder):
    words = list(CHAT)
    for name, digest in SOURCES.items():
        data = (folder / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected Moby source file {name}")
        for line in data.decode("latin1").splitlines():
            if name == "freq-int.txt":
                line = line.split()[-1] if line.split() else ""
            word = line.strip()
            if re.fullmatch("[a-z]{3,20}", word):
                words.append(word)
    groups = {}
    for word in dict.fromkeys(words):
        groups.setdefault(word.translate(KEYS), []).append(word)
    # Give incomplete words useful feedback before a full match is available.
    prefixes = {}
    for word in words[:2200]:
        for n in range(1, len(word)):
            prefix = word[:n]
            key = prefix.translate(KEYS)
            if key not in groups:
                options = prefixes.setdefault(key, [])
                if prefix not in options and len(options) < 6:
                    options.append(prefix)
    groups.update(prefixes)
    return "".join(f"{key} {' '.join(groups[key])}\n" for key in sorted(groups))


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "matty" / "keypad-en.txt"
    target.write_text(build(Path(sys.argv[1])), encoding="ascii")
