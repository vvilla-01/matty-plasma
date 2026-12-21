#!/usr/bin/env python3
"""Read-only comparison with local Android and plugin checkouts. Never auto-rotate trust pins."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("android", type=Path)
    parser.add_argument("plugin", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    contract = json.loads((args.plugin / "contract/contract.json").read_text())
    if contract != {"revision": 4, "since": "4.0.0"}:
        raise SystemExit("Plugin contract changed. Review compatibility before updating fixtures.")
    plugin = json.loads((args.plugin / "plugin.json").read_text())
    if plugin.get("id") != "ceo.villa.matty":
        raise SystemExit("Unexpected plugin identifier.")
    files = {
        root / "matty/emoji.tsv": args.android / "app/src/main/assets/emoji.tsv",
        root / "matty/matty.svg": args.android / "docs/icon.svg",
    }
    # Only the four call sounds are shared. Bigscreen navigation sounds
    # are generated locally and verified against their score in test_ui_sounds.
    for cue in ("join", "leave", "other_join", "other_leave"):
        name = f"voice_{cue}.wav"
        files[root / "matty/sounds" / name] = args.android / "app/src/main/res/raw" / name
    for directory, origin in (
        ("tests/fixtures/plugin", args.plugin / "contract/fixtures"),
        ("tests/fixtures/voice", args.plugin / "contract/fixtures"),
        ("tests/fixtures/verify", args.android / "app/src/test/resources/verify"),
        ("matty/pins", args.plugin / "server/release/pins"),
    ):
        for f in (root / directory).iterdir():
            if f.is_file():
                files[f] = origin / f.name
    changed = [
        str(f.relative_to(root))
        for f, source in files.items()
        if not f.is_file() or not source.is_file() or source.read_bytes() != f.read_bytes()
    ]
    if changed:
        raise SystemExit("Review changed or missing companion files\n" + "\n".join(changed))
    print(f"Matty Plugin {plugin['version']} · contract 4 · {len(files)} shared files match.")


if __name__ == "__main__":
    main()
