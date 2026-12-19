"""Names and categories from the same Mattermost table as Matty on Android."""

from pathlib import Path


def _read():
    entries = []
    by_name = {}
    with Path(__file__).with_suffix(".tsv").open(encoding="utf-8") as file:
        for line in file:
            sequence, names, group, variant = line.rstrip().split("\t")
            symbol = "".join(chr(int(cp, 16)) for cp in sequence.split("-"))
            labels = names.split(",")
            for label in labels:
                by_name.setdefault(label, symbol)
            if variant == "0":
                entries.append({"name": labels[0], "aliases": names, "group": group, "symbol": symbol})
    return by_name, entries


EMOJI, PICKABLE = _read()
TONES = ("", "light", "medium_light", "medium", "medium_dark", "dark")


def variant(name, tone):
    if tone in TONES and tone:
        key = f"{name}_{tone}_skin_tone"
        if key in EMOJI:
            return {"name": key, "symbol": EMOJI[key]}
    return {"name": name, "symbol": EMOJI.get(name, "")}
