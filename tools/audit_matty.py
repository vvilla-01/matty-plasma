#!/usr/bin/python3 -IB
"""Review SELinux denials involving Matty without printing raw audit records.

Run on each tested machine or inside the relevant Qubes app qube, immediately
after exercising Matty. Use an account with existing access to the audit logs.

  python3 -IB tools/audit_matty.py                 # last ten minutes
  python3 -IB tools/audit_matty.py --start boot
  python3 -IB tools/audit_matty.py --pid 1234      # also match unconfined Matty
  python3 -IB tools/audit_matty.py --input audit.log
  dmesg | python3 -IB tools/audit_matty.py --input -

Supply a known Matty PID only for a short interval. PIDs can be reused.
Offline input covers the supplied records only. Kernel and journal coverage
is partial. A quiet audit log cannot prove confinement or feature coverage.
Exit 0 for no Matty denials, 1 for denials, 2 for unavailable or partial data,
3 for denials with partial data. Permissive denials count as findings.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field

HEADER = re.compile(r"\btype=([A-Z0-9_]+)\s+(msg=)?audit\(([0-9.]+:\d+)\)")
FIELD = re.compile(r"""(?:^|[\s'])([a-z]+)=("[^"]*"|[^\s']+)""")
DENIAL = re.compile(r"\bavc:\s*denied\s*\{\s*([a-z0-9_ ]{1,512})\}", re.I)
MATTY = re.compile(r"matty_plasma(?:_[a-z0-9_]+)?_t")
AVC = {"AVC", "USER_AVC", "1400", "1107"}
START = {
    "recent": ("--since", "10 minutes ago"),
    "boot": ("-b",),
    "today": ("--since", "today"),
    "yesterday": ("--since", "yesterday"),
}


def label(context):
    """Keep the type, dropping the SELinux user, role and categories."""
    parts = context.split(":")
    return parts[2] if len(parts) >= 3 and re.fullmatch(r"[A-Za-z0-9_]{1,128}_t", parts[2]) else "?"


@dataclass
class Event:
    matty: bool = False
    denials: list = field(default_factory=list)

    def add(self, kind, message, pid):
        # Ignore arguments, PROCTITLE, free-form messages and substring matches.
        fields = {k: v.strip('"') for k, v in FIELD.findall(message)}
        source = label(fields.get("scontext", fields.get("subj", "")))
        target = label(fields.get("tcontext", fields.get("obj", "")))
        if MATTY.fullmatch(source) or MATTY.fullmatch(target):
            self.matty = True
        if any(fields.get(k) == "/usr/bin/matty-plasma" for k in ("exe", "name", "path")):
            self.matty = True
        if pid and fields.get("pid") == str(pid) and source == "unconfined_t":
            self.matty = True
        if kind not in AVC:
            return True
        match = DENIAL.search(message)
        if not match:
            return bool(re.search(r"\bavc:\s*granted\b", message, re.I))
        permissions = " ".join(match[1].split())
        obj = fields.get("tclass", "")
        if not re.fullmatch(r"[a-z0-9_]{1,64}", obj):
            obj = "?"
        action = "would deny (permissive)" if fields.get("permissive") == "1" else "denied"
        self.denials.append(f"{action} {{ {permissions} }}  {source} -> {target}  class {obj}")
        return "?" not in (source, target, obj) and bool(permissions)


def scan(lines, pid, journal=False):
    """Join companion records even when interleaved. Never print an input line."""
    events = defaultdict(Event)
    partial = journal
    records = 0
    for index, line in enumerate(lines):
        node = ""
        if journal:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            line = row.get("MESSAGE", "")
            if not isinstance(line, str):
                continue
            node = row.get("_BOOT_ID")
            if "_AUDIT_ID" in row:
                # Journald moves the type and serial out of MESSAGE.
                line = f"type={row.get('_AUDIT_TYPE_NAME')} msg=audit(0:{row['_AUDIT_ID']}): {line}"
        elif line.startswith("node="):
            node = line.split(maxsplit=1)[0]
        header = HEADER.search(line)
        if header:
            kind, audit_log, serial = header.groups()
            partial |= not audit_log
            message = line[header.end() :]
            key = (node, serial)
        elif re.search(r"\bavc:\s*(denied|granted)\b", line, re.I):
            # A bare kernel AVC has no usable key for joining records.
            kind, message, key = "AVC", line, index
            partial = True
        else:
            if re.search(r"\btype=(AVC|USER_AVC|1400|1107)\b", line):
                partial = True
            continue
        records += 1
        if kind in AVC or kind in {"SYSCALL", "PATH", "1300", "1302"}:
            if not events[key].add(kind, message, pid):
                partial = True
    found = [e.denials for e in events.values() if e.matty and e.denials]
    return found, partial or not records


def run(command):
    try:
        return subprocess.run(
            command,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={"LC_ALL": "C"},
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def with_broker(found, partial, journal_time):
    # dbus-broker can log its userspace AVC only to journald. Query the
    # broker itself, even when ausearch reported no kernel denials.
    journal = run(
        [
            "/usr/bin/journalctl",
            "--no-pager",
            "-o",
            "json",
            "--output-fields=MESSAGE",
            *journal_time,
            "_COMM=dbus-broker",
        ]
    )
    if not journal or journal.returncode != 0 or journal.stderr.strip():
        print("D-Bus broker journal unavailable.")
        return found, True
    print("Source  D-Bus broker journal")
    for line in journal.stdout.splitlines():
        try:
            row = json.loads(line)
            message = row["MESSAGE"]
            if not isinstance(message, str):
                continue
        except (ValueError, KeyError, TypeError):
            partial = True
            continue
        if not DENIAL.search(message):
            continue
        event = Event()
        parsed = event.add("USER_AVC", message, None)
        if event.matty:
            partial |= not parsed
            if event.denials:
                found.append(event.denials)
    return found, partial


def live(start, pid, since=None):
    if since is None:
        audit_time, journal_time = [start], START[start]
    else:
        stamp = time.localtime(since)
        # ausearch uses the C locale's short date, including its two-digit year.
        audit_time = [time.strftime("%m/%d/%y", stamp), time.strftime("%H:%M:%S", stamp)]
        journal_time = ("--since", f"@{since}")
        start = " ".join(audit_time)
    audit = run(["/usr/bin/ausearch", "--input-logs", "-m", "AVC,USER_AVC", "-ts", *audit_time])
    if audit:
        # Exit 1 also means access or argument errors. Accept only the explicit
        # C-locale no-match diagnostic with no additional warnings.
        if audit.returncode == 1 and (audit.stderr + audit.stdout).strip() == "<no matches>":
            print(f"Source  ausearch ({start})")
            return with_broker([], False, journal_time)
        if audit.returncode == 0 and audit.stdout.strip():
            print(f"Source  ausearch ({start})")
            found, partial = scan(audit.stdout.splitlines(), pid)
            return with_broker(found, partial or bool(audit.stderr.strip()), journal_time)
    print(f"Audit logs unavailable. Trying the partial system journal ({start}).")
    journal = run(
        [
            "/usr/bin/journalctl",
            "--no-pager",
            "-o",
            "json",
            "--output-fields=MESSAGE,_AUDIT_ID,_AUDIT_TYPE_NAME,_BOOT_ID",
            *journal_time,
            "_TRANSPORT=audit",
            "+",
            "_TRANSPORT=kernel",
            "+",
            "_COMM=dbus-broker",
        ]
    )
    if journal and journal.returncode == 0 and journal.stdout.strip():
        return scan(journal.stdout.splitlines(), pid, journal=True)
    print("System journal empty or inaccessible.")
    return [], True


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--start", choices=START, default="recent")
    group.add_argument("--since", type=int, help="Start at this Unix timestamp, in seconds.")
    group.add_argument("--input", metavar="FILE", help="Read an audit or kernel log, or - for stdin.")
    parser.add_argument("--pid", type=int, help="Also include this unconfined Matty process.")
    args = parser.parse_args(argv)
    if args.pid is not None and args.pid <= 0:
        parser.error("PID must be positive")
    if args.input is None:
        if args.since is not None and not 0 < args.since <= time.time():
            parser.error("--since must be a positive Unix timestamp in the past")
        found, partial = live(args.start, args.pid, args.since)
    else:
        print("Source  offline records only")
        try:
            if args.input == "-":
                found, partial = scan(sys.stdin, args.pid)
            else:
                with open(args.input, encoding="utf-8", errors="replace") as stream:
                    found, partial = scan(stream, args.pid)
        except OSError:
            print("Cannot read input.")
            return 2
    for index, denials in enumerate(found, 1):
        print(f"Matty event {index}")
        for denial in denials:
            print(" ", denial)
    print(f"Matty events with AVC denials  {len(found)}")
    if partial:
        print("PARTIAL or unavailable coverage. Verify access to the complete audit logs.")
    return 2 * partial + bool(found)


if __name__ == "__main__":
    raise SystemExit(main())
