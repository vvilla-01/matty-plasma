"""The filter in front of the sound server, with a stand-in for the server that writes down what it gets."""

import asyncio
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from matty import sound_filter as sound

ROOT = Path(__file__).resolve().parents[1]
CONTROL = sound.CONTROL


def u(number):
    return b"L", struct.pack(">I", number)


def text(value):
    return (b"t", value) if value else (b"N", b"")


def properties(**values):
    return b"P", [(name.replace("_", ".").encode(), value) for name, value in values.items()]


def record(name=b"", index=CONTROL, monitored=CONTROL, **values):
    """A new recording, as libpulse asks for it."""
    formats = [(b"B", b"\1"), (b"f", ((b"B", b"\1"), properties(format_rate=b"48000", other_x=b"1")))]
    return [
        *((b"a", b"\3\2" + struct.pack(">I", 48000)), (b"m", b"\2\1\2"), u(index), text(name), u(65536)),
        *((b"0", b""), u(4096), *[(b"0", b"")] * 9, properties(**values), u(monitored)),
        *([(b"0", b"")] * 3 + formats),
        *((b"v", b"\2" + struct.pack(">II", 65536, 65536)), *[(b"0", b"")] * 5),
    ]


PLAY = [(b"a", b"\3\2" + struct.pack(">I", 48000)), (b"m", b"\2\1\2"), u(CONTROL), text(b"speaker")]
SOURCES = {b"mic": CONTROL, b"@DEFAULT_SOURCE@": CONTROL, b"speaker.monitor": 7, b"8": 7}


def exactly(link, size):
    data = b""
    while len(data) < size:
        part = link.recv(size - len(data))
        if not part:
            raise EOFError
        data += part
    return data


def read(link):
    """One frame: the command, its number and values, or a channel with its sound."""
    length, channel, _, _, flags = sound.HEAD.unpack(exactly(link, 20))
    data = exactly(link, length)
    return sound.parsed(data) if channel == CONTROL else (channel, flags, data)


class Server(threading.Thread):
    def __init__(self, path):
        super().__init__(daemon=True)
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.bind(path)
        self.socket.listen()
        self.seen = []
        self.links = []

    def run(self):
        while True:
            try:
                link = self.socket.accept()[0]
            except OSError:
                return
            self.links.append(link)
            threading.Thread(target=self.talk, args=(link,), daemon=True).start()

    def talk(self, link):
        try:
            while True:
                command, tag, values = read(link)
                self.seen.append((command, tag, values))
                if isinstance(values, bytes):
                    continue
                answer = {
                    sound.AUTH: [u(0x80000000 | 40)],
                    sound.PLAY: [u(0), u(501), u(1000)],
                    sound.RECORD: [u(0), u(601), u(1000)],
                    21: [u(1), text(b"speaker"), (b"x", b"z" * 200_000)],
                }.get(command, [])
                if command == sound.SOURCE_INFO:
                    monitor = SOURCES.get(values[1][1])
                    if monitor is None:
                        link.sendall(sound.message(sound.ERROR, tag, [u(5)]))
                        continue
                    volume = (b"v", b"\1" + struct.pack(">I", 65536))
                    answer = [u(3), text(b"n"), text(b"d"), (b"a", b"\3\2\0\0\xbb\x80"), (b"m", b"\1\1")]
                    answer += [u(9), volume, (b"0", b""), u(monitor), text(b""), (b"U", bytes(8))]
                link.sendall(sound.message(sound.REPLY, tag, answer))
        except (OSError, EOFError):
            link.close()


class Filter(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.server = Server(folder + "/server")
        self.server.start()
        self.addCleanup(self.server.socket.close)
        self.path = folder + "/filter"
        ready = threading.Event()

        def work():
            async def run():
                self.loop, self.ended = asyncio.get_running_loop(), asyncio.Event()
                await sound.serve(self.path, folder + "/server", ready.set, self.ended)

            asyncio.run(run())

        thread = threading.Thread(target=work)
        thread.start()
        self.assertTrue(ready.wait(5))

        def end():
            self.loop.call_soon_threadsafe(self.ended.set)
            thread.join(5)

        self.addCleanup(end)

    def connect(self, greet=True):
        link = socket.socket(socket.AF_UNIX)
        self.addCleanup(link.close)
        link.settimeout(5)
        link.connect(self.path)
        if greet:
            self.assertEqual(self.ask(link, sound.AUTH, u(0xC0000000 | 35), (b"x", bytes(256))), [u(35)])
        return link

    tag = 0

    def ask(self, link, command, *values):
        """The values of the reply, or the number of the error."""
        self.tag += 1
        link.sendall(sound.message(command, self.tag, values))
        answer, tag, values = read(link)
        self.assertEqual(tag, self.tag)
        return values if answer == sound.REPLY else int.from_bytes(values[0][1])

    def ends(self, link, data):
        seen = len(self.server.seen)
        link.sendall(data)
        with self.assertRaises((EOFError, ConnectionResetError)):
            read(link)
        self.assertEqual(len(self.server.seen), seen)

    def test_the_greeting_offers_no_shared_memory(self):
        self.connect()
        command, _, values = self.server.seen[0]
        self.assertEqual((command, values[0]), (sound.AUTH, u(35)))
        link = self.connect(greet=False)
        self.assertEqual(self.ask(link, sound.AUTH, u(99), (b"x", b"")), [u(35)])
        self.assertEqual(self.server.seen[-1][2][0], u(35))

    def test_what_matty_never_uses_is_refused(self):
        link = self.connect()
        self.server.seen.clear()
        never = {
            *(51, 52, 87, 104),  # Modules and their messages.
            *(36, 38, 39, 40, 44, 45, 70, 71, 90, 96, 97, 100),  # The devices of the desktop.
            *(25, 26, 27, 28, 30, 32, 33, 34, 48, 49, 50, 68),  # Other programs and what they play.
            *(15, 16, 17, 18, 19),  # Samples kept in the server.
            *(7, 13, 88, 89, 101, 102, 103, 105, 4000),
        }
        for command in sorted(never):
            self.assertEqual(self.ask(link, command, text(b"x"), text(b"y")), sound.DENIED, command)
        self.assertEqual(self.server.seen, [])
        self.assertEqual(self.ask(link, 20), [])
        self.assertEqual(len(self.ask(link, 21, u(1), text(b""))[2][1]), 200_000)

    def test_only_known_properties_reach_the_server(self):
        link = self.connect()
        self.ask(
            link,
            9,
            properties(
                application_name=b"Matty\0", node_name=b"x", media_class=b"Audio/Sink", media_name=b"Call"
            ),
        )
        self.assertEqual(
            self.server.seen[-1][2], [properties(application_name=b"Matty\0", media_name=b"Call")]
        )
        self.ask(link, sound.PLAY, *PLAY, properties(target_object=b"x", media_role=b"phone"))
        self.assertEqual(self.server.seen[-1][2][-1], properties(media_role=b"phone"))

    def test_recording_is_for_microphones(self):
        link = self.connect()
        for name in (b"mic", b"@DEFAULT_SOURCE@", b""):
            self.assertEqual(self.ask(link, sound.RECORD, *record(name))[1], u(601))
        seen = self.server.seen[-1][2]
        extra = record(b"mic", stream_capture_sink=b"true", media_name=b"Call")
        self.assertEqual(self.ask(link, sound.RECORD, *extra)[1], u(601))
        self.assertEqual(self.server.seen[-1][2][16], properties(media_name=b"Call"))
        self.assertEqual(seen[22][1][1], properties(format_rate=b"48000"))
        before = [row[0] for row in self.server.seen].count(sound.RECORD)
        for values, problem in (
            (record(b"speaker.monitor"), sound.DENIED),
            (record(b"8"), sound.DENIED),
            (record(b"mic", index=8), sound.DENIED),
            (record(b"mic", monitored=12), sound.DENIED),
            (record(b"missing"), sound.MISSING),
        ):
            self.assertEqual(self.ask(link, sound.RECORD, *values), problem)
        self.assertEqual([row[0] for row in self.server.seen].count(sound.RECORD), before)

    def test_only_own_streams_can_be_changed(self):
        link = self.connect()
        volume = b"v", b"\1" + struct.pack(">I", 100)
        self.assertEqual(self.ask(link, 37, u(501), volume), sound.DENIED)
        self.ask(link, sound.PLAY, *PLAY)
        self.ask(link, sound.RECORD, *record())
        for command in sound.OWN_PLAYBACK:
            self.assertEqual(self.ask(link, command, u(501), volume), [])
            for other in (u(502), u(601), volume):
                self.assertEqual(self.ask(link, command, other, volume), sound.DENIED)
            self.assertEqual(self.ask(link, command), sound.DENIED)
        for command in sound.OWN_RECORDING:
            self.assertEqual(self.ask(link, command, u(601), volume), [])
            self.assertEqual(self.ask(link, command, u(501), volume), sound.DENIED)
        self.assertEqual(self.ask(self.connect(), 37, u(501), volume), sound.DENIED)

    def test_sound_passes_unchanged_in_both_directions(self):
        link = self.connect()
        data = os.urandom(300_000)
        for part in (data, b"", data[:10]):
            link.sendall(sound.HEAD.pack(len(part), 4, 0, 16, 2) + part)
        self.ask(link, 20)
        self.assertEqual(self.server.seen[-4:-1], [(4, 2, data), (4, 2, b""), (4, 2, data[:10])])
        frame = sound.HEAD.pack(len(data), 0, 0, 0, 0) + data
        writer = threading.Thread(target=self.server.links[-1].sendall, args=(frame,))
        writer.start()
        self.assertEqual(read(link), (0, 0, data))
        writer.join()

    def test_anything_unexpected_ends_the_connection(self):
        start = sound.START.pack(b"L", 20, b"L", 900)
        head = sound.HEAD.pack
        for data in (
            head(8, 0, 0, 0, 0x80000000) + bytes(8),  # Shared memory, in its three forms.
            head(16, 0, 0, 0, 0xA0000000) + bytes(16),
            head(0, CONTROL, 0, 0, 0x40000000),
            head(sound.LONGEST + 1, 0, 0, 0, 0),
            head(sound.LONGEST_MESSAGE + 1, CONTROL, 0, 0, 0),
            head(4, CONTROL, 0, 0, 0) + b"L\0\0\0",
            head(11, CONTROL, 0, 0, 0) + start + b"Z",
            head(12, CONTROL, 0, 0, 0) + start + b"tx",
            head(15, CONTROL, 0, 0, 0) + start + b"x\xff\xff\xff\xff",
            head(13, CONTROL, 0, 0, 0) + start + b"PL1",
            head(12, CONTROL, 0, 0, 0) + start + b"fP",
            head(13, CONTROL, 0, 0, 0) + start + b"v\2\0",
            sound.message(20, sound.OURS),
            sound.message(sound.RECORD, 900, PLAY),
        ):
            self.ends(self.connect(), data)
        for data in (
            sound.message(20, 1),
            sound.message(sound.AUTH, 1, [u(12), (b"x", b"")]),
            b"GET / HTTP/1.1\r\nHost: x\r\n\r\n",
        ):
            self.ends(self.connect(greet=False), data)
        link = self.connect()
        self.assertEqual(self.ask(link, sound.AUTH, u(35), (b"x", b"")), sound.DENIED)

    def test_no_number_stands_for_two_questions(self):
        link = self.connect()
        self.server.links[-1].shutdown(socket.SHUT_RDWR)
        with self.assertRaises((EOFError, ConnectionResetError)):
            read(link)
        link = sound.Link(None, None)
        link.waiting[5] = sound.PLAY
        frames = asyncio.StreamReader

        async def run():
            link.reader = frames()
            link.reader.feed_data(sound.message(20, 5))
            await link.upward()

        with self.assertRaises(sound.Refused):
            asyncio.run(run())


class Program(unittest.TestCase):
    def test_it_ends_with_the_application(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        os.chmod(folder, 0o700)
        os.mkdir(folder + "/pulse")
        server = Server(folder + "/pulse/native")
        server.start()
        self.addCleanup(server.socket.close)
        env = {k: v for k, v in os.environ.items() if k != "PULSE_SERVER"} | {"XDG_RUNTIME_DIR": folder}
        ours, theirs = os.pipe()
        command = [sys.executable, "-IB", str(ROOT / "matty/sound_filter.py")]
        process = subprocess.Popen(command, stdout=theirs, env=env)
        os.close(theirs)
        line = b""
        while not line.endswith(b"."):
            line += os.read(ours, 100)
        path = line.decode().partition("\n")[0]
        self.assertEqual(Path(path).parent, Path(folder, sound.FOLDER))
        with socket.socket(socket.AF_UNIX) as link:
            link.connect(path)
            link.sendall(sound.message(sound.AUTH, 0, [u(35), (b"x", bytes(256))]))
            self.assertEqual(read(link)[2], [u(35)])
            os.close(ours)
            self.assertEqual(process.wait(5), 0)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(subprocess.run(command, stdout=subprocess.DEVNULL, env=env).returncode, 1)

    def test_only_a_server_on_this_computer_is_filtered(self):
        env = dict(XDG_RUNTIME_DIR="/run/user/1")
        for value, path in (
            ("", "/run/user/1/pulse/native"),
            ("unix:/run/a", "/run/a"),
            ("/run/b", "/run/b"),
        ):
            self.assertEqual(sound.upstream(env | {"PULSE_SERVER": value}), path)
        for value in ("tcp:example", "relative", "unix:/a tcp:b", "{id}unix:/a"):
            with self.assertRaises(ValueError):
                sound.upstream(env | {"PULSE_SERVER": value})


if __name__ == "__main__":
    unittest.main()
