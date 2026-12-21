#!/usr/bin/env python3
"""Compare offline keypad predictions against a previous vocabulary.

    git show 8f219a8:matty/keypad-en.txt > /tmp/previous-index.txt
    python3 tools/check_keypad_corpus.py ARCHIVE.zip --baseline /tmp/previous-index.txt --development

Use --development for validation. Omit for the holdout. Never scores training
messages. Prior words are correct reference spellings, reset per message.
Star presses are counted only on sequences reachable in both vocabularies.
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from matty.keypad import Keypad
from matty.keypad_words import KEYS
from tools.keypad_corpus import samples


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
    parser.add_argument("--development", action="store_true", help="Score only the validation split")
    args = parser.parse_args()
    with args.baseline.open(encoding="ascii") as index:
        baseline = {digits: words for digits, *words in map(str.split, index)}
    keypad = Keypad()
    groups = {1: (Score(), Score(), Score()), 3: (Score(), Score(), Score())}
    totals = {1: 0, 3: 0}
    shared = {1: 0, 3: 0}
    count = opportunities = offered = first = hits = 0
    longer = longer_hits = two_digits = prefix = 0
    for words in samples(args.zip, "validation" if args.development else "holdout"):
        count += 1
        for i, word in enumerate(words):
            digits = word.translate(KEYS)
            context = " ".join(words[max(0, i - 3) : i])
            old = rank(word, baseline.get(digits, ()))
            plain = rank(word, keypad.words(digits))
            new = rank(word, keypad.words(digits, context))
            if context:
                options = keypad.nextWords(context)
                opportunities += 1
                offered += bool(options)
                first += options[:1] == [word]
                hits += word in options
                if len(digits) >= 4:
                    longer += 1
                    longer_hits += word in options
                    completions = keypad.words(digits[:2], context)
                    two_digits += word in completions[:3]
                    prefix += word in completions[:3] and word not in options
            both = old is not None and new is not None
            for length, (before, dictionary, after) in groups.items():
                if len(digits) >= length:
                    totals[length] += 1
                    shared[length] += both
                    before.add(old, both)
                    dictionary.add(plain, both)
                    after.add(new, both)

    print("Validation" if args.development else "Holdout")
    print(
        f"{count:,} messages. Next-word first {first:,}. Top 3: {hits:,}/{opportunities:,}, strip offered {offered:,} times."
    )
    print(f"Four or more digits. Next-word top 3: {longer_hits:,}/{longer:,}.")
    print(f"After two digits. Top 3: {two_digits:,}/{longer:,}. Additional matches: {prefix:,}.")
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
