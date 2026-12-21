"""Read the pinned, public NUS English SMS corpus for offline development only."""

import hashlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile

ZIP_SHA256 = "bf73d77fce35c703dab21826cd2c1698205358c2c25b2d43da1f08671b825bdc"
PARTITIONS = {"train": range(40), "validation": range(40, 50), "holdout": range(50, 256)}
_REDACT = re.compile(r"<[^>]*>|\S*(?:@|://|www\.)\S*|\S*\d\S*")
_WORDS = re.compile("[a-z]+(?:'[a-z]+)?")


def samples(path, split):
    """Deduplicate before partitioning. Keep the 0.16 holdout identical."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ZIP_SHA256:
        raise ValueError("Unexpected archive digest. Supply the original NUS English SMS ZIP.")
    seen = set()
    allowed = PARTITIONS[split]
    with zipfile.ZipFile(io.BytesIO(raw)) as archive, archive.open(archive.namelist()[0]) as source:
        events = ET.iterparse(source, events=("start", "end"))
        next(events)
        depth = 0
        for event, node in events:
            depth += 1 if event == "start" else -1
            if depth:
                continue
            text = (node.findtext("text") or "").lower().replace("’", "'")
            node.clear()
            redacted = _REDACT.sub(" | ", text)
            words = tuple(w for w in _WORDS.findall(redacted) if len(w) <= 20)
            if not words:
                continue
            digest = hashlib.sha256(" ".join(words).encode()).digest()
            if digest[0] not in allowed or digest in seen:
                continue
            seen.add(digest)
            if split == "train":
                # Never join across punctuation, a removed address or a number.
                yield tuple(re.findall(r"[a-z]+(?:'[a-z]+)?|[^\s]", redacted))
            else:
                yield words
