"""Six reaction shortcuts, with account-local pins over public offline defaults."""

import hashlib
import re

from .emoji import EMOJI

DEFAULT_REACTIONS = ("+1", "heart", "joy", "fire", "eyes", "tada")
COUNT = len(DEFAULT_REACTIONS)


def site_key(site):
    return hashlib.sha256(site.encode()).hexdigest()


def account_key(site, user):
    return site_key(site) + hashlib.sha256(user.encode()).hexdigest()


def valid_pins(pins, *, account=False):
    if not isinstance(pins, list) or len(pins) > COUNT:
        return False
    used = set()
    for name in pins:
        if not isinstance(name, str):
            return False
        if not name:
            continue
        if name not in EMOJI and not (account and re.fullmatch(r"@[a-zA-Z0-9]{1,128}", name)):
            return False
        key = EMOJI.get(name, name)
        if key in used:
            return False
        used.add(key)
    return True


def update_pins(pins, index, value):
    """Moving an existing pin frees its old slot for automatic suggestions."""
    updated = (pins + [""] * COUNT)[:COUNT]
    for i, existing in enumerate(updated):
        if EMOJI.get(existing, existing) == EMOJI.get(value, value):
            updated[i] = ""
    updated[index] = value
    while updated and not updated[-1]:
        updated.pop()
    return updated


def choices(defaults, pins, favorite, recent, custom):
    """Reserve every pinned position before filling gaps from recent emoji.

    A custom emoji can be renamed, deleted or still loading. Resolve its current
    name by ID on this account only. Missing emoji fall back to a safe choice.
    """
    by_id = {"@" + ident: name for name, ident in custom.items()} if pins else {}
    rows = [dict(pinned=False, missing=False, inherited=False) for _ in range(COUNT)]
    used = set()

    def assign(row, name):
        key = EMOJI.get(name, name)
        if "name" in row or not name or key in used or (name not in EMOJI and name not in custom):
            return False
        used.add(key)
        row.update(name=name, symbol=EMOJI.get(name, ""), image=custom.get(name, ""))
        return True

    for row, item in zip(rows, pins):
        if item:
            row["pinned"] = True
            row["missing"] = not assign(row, by_id.get(item, item))
    for row, name in zip(rows, defaults):
        if assign(row, name):
            row["inherited"] = True
    candidates = iter((favorite, *recent, *DEFAULT_REACTIONS))
    for row in rows:
        if "name" not in row:
            for name in candidates:
                if assign(row, name):
                    break
    return rows
