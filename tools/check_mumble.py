#!/usr/bin/env python3
"""Exercise real TLS and Opus while switching two loopback Mattermost sessions."""

import array
import hashlib
import json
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

from PySide6.QtCore import QCoreApplication
from test_session import Mattermost

from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.mumble import Mumble, Opus, pb
from matty.network import Transport
from matty.plugin import BASE, PREFIX, Plugin
from matty.routing import PanelVoice
from matty.voice import Voice


class Workspace(Mattermost):
    """The two independent logins deliberately advertise the same Mumble rooms."""

    def _dispatch(self, method, path, body, headers):
        if path.startswith(BASE + "/"):
            if headers.get("authorization") != "Bearer " + self.token:
                self.errors.append("Incorrect plugin login")
                return 401, {}
            if path == BASE + "/access":
                return 200, dict(
                    contract=4, access="linked", configured=True, version="4.7.0", voice={"talk": "on"}
                )
            if path == BASE + "/streams":
                return 200, {"voice": {"connected": True, "channels": self.rooms}}
            if path == BASE + "/release":
                return 404, {}
            return 200, {}
        return super()._dispatch(method, path, body, headers)


def workspace():
    config = Config()
    config.settings.update(
        remember=False, autoConnect=False, cache=False, voiceSounds=False, allowWebRTC=False
    )
    api = Transport()
    plugin = Plugin(api)
    plugin.voice = Voice(api)
    return Client(config, api, plugin, plugin.voice, Extras(api))


class Local:
    offline = demo = False
    my_id = "test"


def wait(test, timeout=6):
    end = time.monotonic() + timeout
    while not test() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    assert test(), (a.status, b.status)


def exercise(server, client):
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
    alpha, beta = Workspace(), Workspace()
    beta.token = "sample-session-beta"
    client.routing = routing = PanelVoice(client, a)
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
        b.join(addr, "Ben", "sample", pin)
        owner.join(addr, "SuperUser", initial, pin)
        wait(lambda: owner.connected and b.connected)
        owner._send(7, pb.ChannelState(parent=0, name="Game room"))
        wait(lambda: len(b.rooms) == 2)
        owner.leave()
        wait(lambda: len(b.users) == 1)
        rooms = [{"id": num, **info} for num, info in b.rooms.items()]
        game = next(k for k in b.rooms if k)
        for label, origin in (("Alpha", alpha), ("Beta", beta)):
            origin.rooms = rooms
            client.saveServer(label, origin.url, "", addr, pin)

        def enter(origin):
            client.login(origin.url, "token", "", origin.token, "")
            wait(lambda: client.online and client.posts and client.voice.panelAllowed)

        enter(alpha)
        a.join(addr, "Ava", "sample", "0" * 64)
        wait(lambda: not a.active)
        assert "certificate" in a.status.lower(), a.status
        prompts = []
        routing.prompt.connect(lambda name, user: prompts.append((name, user)))
        assert routing.direct and routing.canJoin and not client.voice.canJoin
        routing.join(game)
        wait(lambda: len(prompts) == 1)
        assert prompts == [("Game room", "iris")] and not a.active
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
        sock, session = a.socket, a.session
        for i in range(100):
            if i == 12:
                client.chooseServers()
                assert routing.mismatch and routing.callSite == alpha.url
            elif i == 25:
                enter(beta)
                assert routing.mismatch and not routing.canJoin and routing.callSite == alpha.url
                routing.join(0)
            elif i in (45, 75):
                client.activateServer(alpha.url)
                wait(lambda: client.online and client.posts and not routing.mismatch)
            elif i == 60:
                client.activateServer(beta.url)
                wait(lambda: client.online and client.posts and routing.mismatch)
            assert (
                a.session == session and a.socket is sock and a.active and a.holdMode and a.current == game
            )
            a.speak(encoder.convert(data))
            for _ in range(4):
                app.processEvents()
                time.sleep(0.005)
        wait(lambda: len(frames) == 100)
        print("PASS — one Mumble socket and session through setup and four workspace changes")
        out = decoder.convert(frames[0])
        assert len(out) == 1920 and any(out)
        print(f"PASS — {len(frames)} tunneled Opus frames received, PCM decoded")
        # Drop a real TLS connection while a different login occupies the
        # foreground. The old server requires a password and a pinned cert.
        client.activateServer(beta.url)
        wait(lambda: client.online and client.posts and routing.mismatch)
        a.socket.abort()
        wait(lambda: a.reconnecting and len(b.users) == 1)
        assert a.active and a.busy and a.muted and not a.holdMode
        assert routing.callSite == alpha.url and not routing.canJoin
        wait(lambda: a.connected and not a.busy and b.users.get(a.session, {}).get("self_mute"))
        assert a.socket is not sock and a.current == game and not a.reconnecting
        assert client.site == beta.url and routing.callSite == alpha.url and routing.mismatch
        assert len(prompts) == 1
        print("PASS — password-protected reconnect rejoined the original room muted from another workspace")
        client.activateServer(alpha.url)
        wait(lambda: client.online and client.posts and not routing.mismatch)
        routing.join(0)
        wait(lambda: a.current == 0 and not a.busy)
        b.move(0)
        wait(lambda: b.current == 0 and b.users[a.session].get("channel_id") == 0)
        assert a.muted and not client.voice.active
        print("PASS — switched to root through panel and synchronized channel roster")
        a.toggleDeafen()
        wait(lambda: b.users[a.session].get("self_deaf"))
        client.activateServer(beta.url)
        wait(lambda: client.online and client.posts and routing.mismatch)
        assert len(alpha.sockets) == len(beta.sockets) == 1
        # The background server removes the selected channel from its live roster.
        alpha.broadcast(
            PREFIX + "streams", payload=json.dumps({"voice": {"connected": True, "channels": []}})
        )
        wait(lambda: len(b.users) == 1 and not a.active)
        assert not a._credential and not a.reconnecting
        assert client.site == beta.url and client.online and routing.canJoin
        assert not alpha.errors and not beta.errors, (alpha.errors, beta.errors)
        print("PASS — deafen synchronized and owner-side room revocation ended the call")
        routing.join(0)
        wait(lambda: len(prompts) == 2)
        routing.authenticate("Ava", "sample")
        wait(lambda: a.connected and not a.busy and b.users.get(a.session, {}).get("self_mute"))
        assert a.current == 0 and a.muted and routing.callSite == beta.url
        print("PASS — joined the server's starting room directly and verified mute on the peer")
    finally:
        client.disconnectServer()
        alpha.close()
        beta.close()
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
    exe = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "mumble-server"
    with tempfile.TemporaryDirectory() as temp:
        os.chdir(temp)
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_CACHE_HOME"] = temp
        client = workspace()
        a, b = Mumble(client.api, client.voice, playback=False), Mumble(Local(), playback=False)
        exercise(exe, client)
