#!/usr/bin/env python3
"""Compare Matty's offline predictions with a 0.15 index on the NUS English SMS ZIP.

    git show 8f219a8:matty/keypad-en.txt > /tmp/previous-index.txt
    python3 tools/check_keypad_corpus.py ARCHIVE.zip --baseline /tmp/previous-index.txt --development

Omit --development for the independent holdout. Each unique normalized message
goes to development if the first byte of its SHA-256 digest is below 50, else
to the holdout. No training, network, corpus output or cross-message context.

Score each word at its complete key sequence including the actual cost of
cycling past longer completions. Context is the preceding two actual words. First, top-three
and reachable rates use every eligible token. Star presses use only words
reachable in both versions, with the first choice costing zero presses.
"""

import argparse
import hashlib
import io
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from matty.keypad import Keypad

ZIP_SHA256 = "bf73d77fce35c703dab21826cd2c1698205358c2c25b2d43da1f08671b825bdc"
KEYS = str.maketrans("abcdefghijklmnopqrstuvwxyz", "22233344455566677778889999", "'")


def messages(path, development):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ZIP_SHA256:
        raise SystemExit("Unexpected archive digest. Supply the original NUS English SMS ZIP.")
    seen = set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive, archive.open(archive.namelist()[0]) as source:
        events = ET.iterparse(source, events=("start", "end"))
        next(events)  # root
        depth = 0
        for event, node in events:
            depth += 1 if event == "start" else -1
            if depth:
                continue
            text = (node.findtext("text") or "").lower().replace("’", "'")
            node.clear()
            text = re.sub(r"<[^>]*>|\S*(?:@|://|www\.)\S*|\S*\d\S*", " ", text)
            words = tuple(w for w in re.findall("[a-z]+(?:'[a-z]+)?", text) if len(w) <= 20)
            if not words:
                continue
            digest = hashlib.sha256(" ".join(words).encode()).digest()
            if (digest[0] < 50) != development or digest in seen:
                continue
            seen.add(digest)
            yield words


def rank(word, choices):
    return choices.index(word) if word in choices else None


@dataclass
class Score:
    first: int = 0
    top_three: int = 0
    reachable: int = 0
    stars: int = 0

    def add(self, place, shared):
        if place is not None:
            self.first += place == 0
            self.top_three += place < 3
            self.reachable += 1
            if shared:
                self.stars += place


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("zip", type=Path)
    parser.add_argument("--baseline", type=Path, required=True, help="Previous keypad-en.txt")
    parser.add_argument("--development", action="store_true", help="Score only the development split")
    args = parser.parse_args()
    with args.baseline.open(encoding="ascii") as index:
        baseline = {digits: words for digits, *words in map(str.split, index)}
    keypad = Keypad()
    groups = {1: (Score(), Score(), Score()), 3: (Score(), Score(), Score())}
    totals = {1: 0, 3: 0}
    shared = {1: 0, 3: 0}
    count = opportunities = offered = hits = 0
    for words in messages(args.zip, args.development):
        count += 1
        for i, word in enumerate(words):
            digits = word.translate(KEYS)
            context = " ".join(words[max(0, i - 2) : i])
            old = rank(word, baseline.get(digits, ()))
            plain = rank(word, keypad.words(digits))
            new = rank(word, keypad.words(digits, context))
            if context:
                options = keypad.nextWords(context)
                opportunities += 1
                offered += bool(options)
                hits += word in options
            both = old is not None and new is not None
            for length, (before, dictionary, after) in groups.items():
                if len(digits) >= length:
                    totals[length] += 1
                    shared[length] += both
                    before.add(old, both)
                    dictionary.add(plain, both)
                    after.add(new, both)

    print("Development" if args.development else "Holdout")
    print(
        f"{count:,} messages. Next-word top 3: {hits:,}/{opportunities:,}, strip offered {offered:,} times."
    )
    for length, scores in groups.items():
        total, common = totals[length], shared[length]
        print(f"{length}+ letters, {total:,} tokens, {common:,} reachable by both")
        for label, score in zip(("Baseline", "Words", "Context"), scores):
            stars = f"{100 * score.stars / common:.2f}" if common else "n/a"
            print(
                f"  {label:8}  first {score.first / total:.2%}  top 3 {score.top_three / total:.2%}"
                f"  reachable {score.reachable / total:.2%}  stars per 100 shared {stars}"
            )


if __name__ == "__main__":
    main()
