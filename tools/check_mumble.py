#!/usr/bin/env python3
"""Exercise real TLS and Opus between two local clients with a disposable Murmur instance."""

import array
import hashlib
import math
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication, QObject, Signal

from matty.mumble import Mumble, Opus, pb
from matty.routing import PanelVoice
from matty.voice import Voice


class PanelClient(QObject):
    feedback = Signal(str)
    userData = Signal()
    prefs = Signal()
    sessionEnded = Signal()
    signedIn = True
    template = isDemo = False
    site = "https://chat.example.invalid"
    myId = "ava"
    me = {"username": "Ava"}
    settings = {"allowWebRTC": False}

    def __init__(self, addr, pin, channels):
        super().__init__()
        self.servers = [{"url": self.site, "mumble": addr, "sha256": pin}]
        self.api = SimpleNamespace(
            offline=False,
            demo=False,
            my_id=self.myId,
            token="local-sample",
            base=self.site,
            allow_webrtc=False,
        )
        self.voice = Voice(self.api)
        self.voice.sounds = False
        self.voice.roster(
            {"contract": 4, "access": "linked", "voice": {"talk": "on"}},
            {"voice": {"connected": True, "channels": channels}},
        )


class Local:
    offline = demo = False
    my_id = "test"


def wait(test, timeout=6):
    end = time.monotonic() + timeout
    while not test() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    assert test(), (a.status, b.status)


def exercise(server):
    path = Path.cwd()
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-keyout",
            "key.pem",
            "-out",
            "cert.pem",
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path("cert.pem").read_text())).hexdigest()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    addr = "127.0.0.1:" + str(port)
    Path("server.ini").write_text(
        f"database={path}/test.sqlite\nhost=127.0.0.1\nport={port}\n"
        f"sslCert={path}/cert.pem\nsslKey={path}/key.pem\nserverpassword=sample\nbonjour=false\nice=\nlogfile=\n"
    )
    # Create one room on the isolated test server as its owner. The two test
    # participants have ordinary guest privileges throughout the call.
    initial = secrets.token_urlsafe(24)
    subprocess.run(
        [server, "-ini", str(path / "server.ini"), "-readsupw"],
        input=(initial + "\n").encode(),
        check=True,
        stderr=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    owner = Mumble(Local(), playback=False)
    proc = subprocess.Popen([server, "-fg", "-ini", str(path / "server.ini")], stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + 12
        while time.monotonic() < end:
            assert proc.poll() is None
            try:
                with socket.create_connection(("127.0.0.1", port), 0.1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError("Mumble server did not start")
        a.join(addr, "Ava", "sample", "0" * 64)
        wait(lambda: not a.active)
        assert "certificate" in a.status.lower(), a.status
        b.join(addr, "Ben", "sample", pin)
        owner.join(addr, "SuperUser", initial, pin)
        wait(lambda: owner.connected and b.connected)
        owner._send(7, pb.ChannelState(parent=0, name="Game room"))
        wait(lambda: len(b.rooms) == 2)
        owner.leave()
        wait(lambda: len(b.users) == 1)
        rooms = [{"id": num, **info} for num, info in b.rooms.items()]
        game = next(k for k in b.rooms if k)
        client = PanelClient(addr, pin, rooms)
        routing = PanelVoice(client, a)
        prompts = []
        routing.prompt.connect(lambda name, user: prompts.append((name, user)))
        assert routing.direct and routing.canJoin and not client.voice.canJoin
        routing.join(game)
        wait(lambda: len(prompts) == 1)
        assert prompts == [("Game room", "Ava")] and not a.active
        routing.authenticate("Ava", "sample")
        wait(lambda: a.connected and not a.busy and len(a.users) == 2)
        assert a.current == game and a.muted and b.muted and not client.voice.active
        assert not a.password
        b.move(game)
        wait(lambda: b.current == a.current)
        print(
            "PASS — direct panel route, password retry, selected room, verified pin and initial mute with WebRTC disabled"
        )
        frames = []
        b.audioReceived.connect(lambda session, packet: frames.append(packet))
        a.setHoldMode(True)
        wait(lambda: not b.users[a.session].get("self_mute", True))
        encoder = Opus(True)
        decoder = Opus()
        data = array.array(
            "h", [int(9000 * math.sin(2 * math.pi * 400 * i / 48000)) for i in range(960)]
        ).tobytes()
        for i in range(12):
            a.speak(encoder.convert(data))
            for _ in range(4):
                app.processEvents()
                time.sleep(0.005)
        wait(lambda: len(frames) >= 8)
        out = decoder.convert(frames[0])
        assert len(out) == 1920 and any(out)
        print(f"PASS — {len(frames)} tunneled Opus frames received, PCM decoded")
        routing.join(0)
        wait(lambda: a.current == 0 and not a.busy)
        b.move(0)
        wait(lambda: b.current == 0 and b.users[a.session].get("channel_id") == 0)
        assert a.muted and not client.voice.active
        print("PASS — switched to root through panel and synchronized channel roster")
        a.toggleDeafen()
        wait(lambda: b.users[a.session].get("self_deaf"))
        a.leave()
        wait(lambda: len(b.users) == 1)
        print("PASS — deafen and leave synchronized")
    finally:
        owner.leave()
        a.leave()
        b.leave()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


if __name__ == "__main__":
    app = QCoreApplication([])
    a, b = Mumble(Local(), playback=False), Mumble(Local(), playback=False)
    exe = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "mumble-server"
    with tempfile.TemporaryDirectory() as temp:
        os.chdir(temp)
        exercise(exe)
