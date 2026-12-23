"""Matty's only connection to the sound server. It can play, use the microphone and see the devices.

The server does more for its programs. It loads modules, some of which run
other code or listen on the network, and it records what other programs play.
A program that decodes other people's messages should not have any of that.
PipeWire speaks the same protocol as PulseAudio, which this filter reads.
"""

import array
import asyncio
import os
import re
import signal
import socket
import stat
import struct
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from matty.confine import limit_sockets
from matty.private_sockets import folder

FOLDER = "matty-plasma-sound"
HEAD = struct.Struct(">5I")  # Length, channel, two parts of an offset, flags.
START = struct.Struct(">cIcI")  # Every message starts with its command and its number.
CONTROL = NONE = 0xFFFFFFFF
LONGEST = 16 * 1024 * 1024  # As in the server.
LONGEST_MESSAGE = 256 * 1024
CONNECTIONS = 32
# The versions with the fields that this filter expects. A newer one agrees on the last.
OLDEST, NEWEST = 13, 35
OURS = 0xFFFFFFF0  # Numbers our own question. Programs count up from zero.
ERROR, REPLY = 0, 2
DENIED, MISSING = 1, 5
PLAY, RECORD, AUTH = 3, 5, 8
SOURCE_INFO = 23

ALLOWED = {
    PLAY,
    RECORD,
    AUTH,
    *(4, 6),  # End a stream.
    9,  # The name of the program.
    *(10, 11),  # Find a device.
    *(12, 14, 41, 42, 43, 46, 60, 72, 74, 81, 84),  # Its own playback.
    *(47, 57, 58, 59, 73, 75, 80, 83),  # Its own recording.
    *(82, 85),  # What the program says about itself.
    *(20, 21, 22, SOURCE_INFO, 24),  # The server and its devices.
    35,  # News about devices.
}
# The first value names a stream, and it must be one of this connection.
OWN_PLAYBACK = {29, 37, 67, 69}
OWN_RECORDING = {31, 98, 99}
# Everything else about a stream or program would become a setting in PipeWire.
PROPERTIES = re.compile(
    rb"application\.(?:name|id|version|icon_name|language|process\.(?:id|user|host|binary|machine_id|session_id))"
    rb"|media\.(?:name|title|artist|role|category|icon_name)"
)
FORMAT = re.compile(rb"format\.[a-z_]+")
_SIZES = {b"0": 0, b"1": 0, b"N": 0, b"B": 1, b"L": 4, b"V": 4, b"a": 6, b"R": 8, b"r": 8, b"T": 8, b"U": 8}


class Refused(Exception):
    """The connection ends. The argument is for tests."""


class Reader:
    """The values of one message. Every value has a letter for its type."""

    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, size):
        part = self.data[self.at : self.at + size]
        if len(part) != size:
            raise Refused("short")
        self.at += size
        return part

    def number(self):
        return int.from_bytes(self.take(4))

    def item(self, nested=False):
        kind = self.take(1)
        if kind in _SIZES:
            return kind, self.take(_SIZES[kind])
        if kind == b"t":
            end = self.data.find(b"\0", self.at)
            if end < 0:
                raise Refused("text")
            text = self.take(end - self.at)
            self.take(1)
            return kind, text
        if kind == b"x":
            return kind, self.take(self.number())
        if kind in b"mv":
            count = self.take(1)
            return kind, count + self.take(count[0] * (4 if kind == b"v" else 1))
        if kind == b"P":
            return kind, self.properties()
        if kind == b"f" and not nested:
            encoding, settings = self.item(True), self.item(True)
            if (encoding[0], settings[0]) != (b"B", b"P"):
                raise Refused("format")
            return kind, (encoding, settings)
        raise Refused("type")

    def properties(self):
        found = []
        while True:
            kind, name = self.item(True)
            if kind == b"N":
                return found
            size, value = self.item(True), self.item(True)
            if (kind, size[0], value[0]) != (b"t", b"L", b"x") or int.from_bytes(size[1]) != len(value[1]):
                raise Refused("property")
            found.append((name, value[1]))

    def rest(self):
        found = []
        while self.at < len(self.data):
            found.append(self.item())
        return found


def written(items, keys=PROPERTIES):
    """The message again, with none but the allowed properties."""
    result = bytearray()
    for kind, value in items:
        result += kind
        if kind == b"P":
            for name, text in value:
                if keys.fullmatch(name):
                    size = struct.pack(">I", len(text))
                    result += b"t" + name + b"\0L" + size + b"x" + size + text
            result += b"N"
        elif kind == b"f":
            result += written(value, FORMAT)
        elif kind == b"x":
            result += struct.pack(">I", len(value)) + value
        else:
            result += value + (b"\0" if kind == b"t" else b"")
    return bytes(result)


def message(command, tag, items=()):
    data = START.pack(b"L", command, b"L", tag) + written(items)
    return HEAD.pack(len(data), CONTROL, 0, 0, 0) + data


def parsed(data):
    if len(data) < START.size:
        raise Refused("short")
    kind, command, other, tag = START.unpack_from(data)
    if kind != b"L" or other != b"L":
        raise Refused("start")
    reader = Reader(data)
    reader.at = START.size
    return command, tag, reader.rest()


def greeting(data):
    """The first message, without the offer to share memory with the server."""
    command, tag, items = parsed(data)
    if command != AUTH or [kind for kind, _ in items] != [b"L", b"x"]:
        raise Refused("greeting")
    version = min(int.from_bytes(items[0][1]) & 0xFFFF, NEWEST)
    if version < OLDEST:
        raise Refused("version")
    return tag, message(command, tag, [(b"L", struct.pack(">I", version)), items[1]])


def recording(items):
    """Which source a new recording asks for. None for the usual one, and Refused for a playing stream."""
    kinds = b"".join(kind for kind, _ in items[:18])
    if not re.fullmatch(rb"amL[tN]L[01]L[01]{9}PL", kinds):
        raise Refused("recording")
    if int.from_bytes(items[2][1]) != NONE or int.from_bytes(items[17][1]) != NONE:
        raise PermissionError
    name = items[3][1] if items[3][0] == b"t" else b""
    return None if name in (b"", b"@DEFAULT_SOURCE@") else name


def microphone(answer):
    """Whether this describes a real source, not the monitor of a loudspeaker."""
    _, _, items = parsed(answer)
    if b"".join(kind for kind, _ in items[:9])[:4] != b"Ltta" or items[8][0] != b"L":
        raise Refused("source")
    return int.from_bytes(items[8][1]) == NONE


class Link:
    """One connection of Matty, and the one to the server that belongs to it."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.server = self.up = None
        self.turn = asyncio.Lock()  # One whole message at a time for the program.
        self.waiting = {}
        self.playing, self.recording = set(), set()
        self.question = None

    async def run(self, address):
        head = HEAD.unpack(await self.reader.readexactly(HEAD.size))
        if head[0] > 1024 or head[1] != CONTROL or head[4]:
            raise Refused("greeting")
        tag, hello = greeting(await self.reader.readexactly(head[0]))
        self.waiting[tag] = AUTH
        connection = socket.socket(socket.AF_UNIX)
        try:
            connection.connect(address)
            # A server may want to see who it is. The kernel checks these numbers.
            who = array.array("i", (os.getpid(), os.getuid(), os.getgid()))
            if connection.sendmsg([hello], [(socket.SOL_SOCKET, socket.SCM_CREDENTIALS, who)]) != len(
                hello
            ):
                raise OSError
            self.server, self.up = await asyncio.open_unix_connection(sock=connection)
        except BaseException:
            connection.close()
            raise
        both = [asyncio.ensure_future(part) for part in (self.upward(), self.downward())]
        try:
            await asyncio.wait(both, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for part in both:
                part.cancel()
            await asyncio.gather(*both, return_exceptions=True)
            self.up.close()

    async def copy(self, source, target, begin, left):
        """Sound and long answers pass in small parts, never all at once."""
        target.write(begin)
        while left:
            data = await source.read(min(left, 65536))
            if not data:
                raise EOFError
            left -= len(data)
            target.write(data)
            await target.drain()
        await target.drain()

    async def upward(self):
        while True:
            head = await self.reader.readexactly(HEAD.size)
            length, channel, _, _, flags = HEAD.unpack(head)
            # Higher flags stand for shared memory, which the greeting ruled out.
            if length > LONGEST or flags > 0xFF:
                raise Refused("frame")
            if channel != CONTROL:
                await self.copy(self.reader, self.up, head, length)
                continue
            if length > LONGEST_MESSAGE:
                raise Refused("length")
            command, tag, items = parsed(await self.reader.readexactly(length))
            if tag in self.waiting or tag == OURS or len(self.waiting) >= 4096:
                raise Refused("number")
            problem = await self.problem(command, items)
            if problem:
                async with self.turn:
                    self.writer.write(message(ERROR, tag, [(b"L", struct.pack(">I", problem))]))
                    await self.writer.drain()
                continue
            self.waiting[tag] = command
            self.up.write(message(command, tag, items))
            await self.up.drain()

    async def problem(self, command, items):
        """Zero if the server may see this message."""
        own = (
            self.playing
            if command in OWN_PLAYBACK
            else self.recording
            if command in OWN_RECORDING
            else None
        )
        if own is not None:
            known = items and items[0][0] == b"L" and int.from_bytes(items[0][1]) in own
            return 0 if known else DENIED
        if command not in ALLOWED or command == AUTH:
            return DENIED
        if command == RECORD:
            try:
                name = recording(items)
            except PermissionError:
                return DENIED
            self.question = asyncio.get_running_loop().create_future()
            ask = [(b"L", struct.pack(">I", NONE)), (b"t", name or b"@DEFAULT_SOURCE@")]
            self.up.write(message(SOURCE_INFO, OURS, ask))
            await self.up.drain()
            answer = await self.question
            self.question = None
            if answer is None:
                return MISSING
            return 0 if microphone(answer) else DENIED
        return 0

    async def downward(self):
        while True:
            head = await self.server.readexactly(HEAD.size)
            length, channel, _, _, flags = HEAD.unpack(head)
            if length > LONGEST or flags > 0xFF:
                raise Refused("frame")
            start = b""
            if channel == CONTROL and length >= START.size:
                start = await self.server.readexactly(min(length, 20))
                _, command, _, tag = START.unpack_from(start)
                if command in (ERROR, REPLY):
                    if tag == OURS and self.question is not None:
                        rest = await self.server.readexactly(length - len(start))
                        self.question.set_result(start + rest if command == REPLY else None)
                        continue
                    asked = self.waiting.pop(tag, None)
                    if command == REPLY:
                        start = self.answered(asked, start)
            async with self.turn:
                await self.copy(self.server, self.writer, head + start, length - len(start))

    def answered(self, asked, start):
        if asked == AUTH:
            version = min(int.from_bytes(start[11:15]) & 0xFFFF, NEWEST)
            return start[:11] + struct.pack(">I", version) + start[15:]
        # The number of the channel comes first, then that of the stream.
        if asked in (PLAY, RECORD) and len(start) == 20 and start[10:11] == start[15:16] == b"L":
            (self.playing if asked == PLAY else self.recording).add(int.from_bytes(start[16:20]))
        return start


async def serve(path, address, ready, ended):
    links = set()

    async def connected(reader, writer):
        if len(links) >= CONNECTIONS:
            writer.close()
            return
        links.add(writer)
        try:
            await Link(reader, writer).run(address)
        except (Refused, OSError, EOFError):
            pass
        finally:
            links.discard(writer)
            writer.close()

    server = await asyncio.start_unix_server(connected, path)
    ready()
    await ended.wait()
    server.close()  # Without waiting for connections that are still open.


def upstream(environment):
    """The socket of the sound server. Only one of this computer."""
    address = environment.get("PULSE_SERVER") or environment["XDG_RUNTIME_DIR"] + "/pulse/native"
    path = address.removeprefix("unix:")
    if not os.path.isabs(path) or re.search(r"\s", path):
        raise ValueError
    return path


def main():
    # Only the application holds the other end of this pipe, and it closes with it.
    if len(sys.argv) != 1 or not stat.S_ISFIFO(os.fstat(1).st_mode):
        return 1
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    os.umask(0o077)
    try:
        address = upstream(os.environ)
        path = folder(os.environ["XDG_RUNTIME_DIR"], FOLDER) / f"{os.getppid()}-{os.getpid()}"
    except (KeyError, OSError, ValueError):
        return 1
    limit_sockets([address if os.path.exists(address) else os.path.dirname(address)])

    async def run():
        ended = asyncio.Event()
        asyncio.get_running_loop().add_reader(1, ended.set)
        await serve(path, address, lambda: os.write(1, f"{path}\n.".encode()), ended)

    try:
        asyncio.run(run())
    finally:
        path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
