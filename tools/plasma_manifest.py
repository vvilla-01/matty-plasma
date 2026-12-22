"""Generate bytes for offline signing, or verify a staged or extracted Plasma RPM."""

import argparse
import sys
from pathlib import Path

# Use the verifier in this source checkout, never code from the RPM under test.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from matty.selfcheck import check_payload, generate_manifest  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("generate", "verify"))
    parser.add_argument("root", type=Path, help="directory containing usr/ from the matching app RPM")
    args = parser.parse_args()
    if args.action == "generate":
        try:
            sys.stdout.buffer.write(generate_manifest(args.root))
        except (OSError, ValueError) as error:
            raise SystemExit(f"Cannot generate Plasma manifest: {error}") from None
    else:
        state, detail = check_payload(args.root)
        if state != "verified":
            raise SystemExit(f"Plasma release {state}: {detail}")
        print(detail)


if __name__ == "__main__":
    main()
