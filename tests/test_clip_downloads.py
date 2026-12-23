"""Synthetic ticket exchanges, streamed exports, account ownership and TV controls."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from chosen import Chosen
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from matty.__main__ import _window
from matty.accounts import Account
from matty.client import Client
from matty.config import Config
from matty.extras import Extras
from matty.network import Transport
from matty.plugin import BASE, CLIP_LIMIT, Plugin
from matty.voice import Voice

A, B = "a" * 16, "b" * 16
TICKET = BASE + "/clips/download?t=" + "a" * 64
MP4 = b"\x00\x00\x00\x18ftypisom" + b"x" * 12


class Reply(QObject):
    readyRead = Signal()
    downloadProgress = Signal(int, int)

    def __init__(self, path, callback):
        super().__init__()
        self.path, self.callback = path, callback
        self.running, self.aborted = True, False
        self.pending = b""

    def complete(self, data=b"", status=200, error="", **headers):
        self.running = False
        self.callback(data, error, status, headers)

    def isRunning(self):
        return self.running

    def abort(self):
        self.aborted = True
        self.complete(None, 0, "Cancelled")

    def attribute(self, key):
        return 200

    def bytesAvailable(self):
        return len(self.pending)

    def read(self, size):
        chunk, self.pending = self.pending[:size], self.pending[size:]
        return chunk

    def chunk(self, data, done, total):
        self.pending += data
        self.readyRead.emit()
        self.downloadProgress.emit(done, total)


class ClipDownloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root), XDG_CACHE_HOME=str(self.root))
        )
        self.chosen = Chosen(self)
        self.target = self.root / "one # 50% 🎬.mp4"
        self.other = self.root / "two.mp4"
        self.calls = []
        self.addCleanup(self.calls.clear)
        self.p = Plugin(Mock(my_id="alice", allow_webrtc=False))
        self.configure(self.p)
        self.addCleanup(self.p.reset)

    def configure(self, plugin):
        self.enterContext(patch.object(plugin.api, "request", self.request))
        plugin._access = dict(access="linked", configured=True, contract=4)
        plugin._clips = [dict(id=key, canDownload=True, canVote=True) for key in (A, B)]

    def request(self, method, path, callback, body=None, **options):
        reply = Reply(path, callback)
        self.calls.append(reply)
        return reply

    def save(self, ident, target, plugin=None):
        self.chosen.target = target
        (plugin or self.p).saveClip(ident, False)

    def redeem(self):
        ticket = self.calls[-1]
        self.assertEqual(ticket.path, BASE + "/clips/download-ticket")
        ticket.complete({"url": TICKET})
        redirect = self.calls[-1]
        self.assertEqual(redirect.path, TICKET)
        index = len(self.calls)
        redirect.complete(None, 303, "HTTP 303", location="download?d=clip.3.ac")
        transfer = self.calls[index]
        self.assertEqual(transfer.path, BASE + "/clips/download?d=clip.3.ac")
        return transfer

    def test_serial_ticket_exchange_concurrent_movies_and_duplicate_suppression(self):
        p = self.p
        self.save(A, self.target)
        self.save(A, self.other)
        self.save(B, self.other)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(p.clipDownloads, {A: -1, B: -1})
        a = self.redeem()
        b = self.redeem()
        a.chunk(MP4[:4], 4, len(MP4))
        b.chunk(MP4, len(MP4), -1)
        self.save(A, self.other)
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(p.clipDownloads, {A: 16, B: -1})
        self.assertFalse(self.target.exists() or self.other.exists())
        b.complete()
        self.assertEqual(self.other.read_bytes(), MP4)
        self.assertEqual(p.clipDownloads, {A: 16})
        a.chunk(MP4[4:12], 12, len(MP4))
        self.assertEqual(p.clipDownloads[A], 50)
        a.complete(MP4[12:], **{"content-length": str(len(MP4))})
        self.assertEqual(self.target.read_bytes(), MP4)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(p.downloadResults[A], "Clip saved.")
        self.assertFalse(p.downloading)

    def test_real_transport_keeps_subpath_and_streams_into_private_temporary_file(self):
        server = QTcpServer()
        self.assertTrue(server.listen(QHostAddress.SpecialAddress.LocalHost, 0))
        self.addCleanup(server.close)
        api = self.p.api = Transport()
        api.base = f"http://127.0.0.1:{server.serverPort()}/team"
        api.my_id, api.token = "alice", "synthetic"
        self.addCleanup(api.reset)

        def wait(predicate):
            for _ in range(250):
                if predicate():
                    return
                QTest.qWait(10)
            self.fail("Timed out waiting for the local clip response")

        def request(route, method="GET"):
            wait(server.hasPendingConnections)
            socket = server.nextPendingConnection()
            wait(lambda: b"\r\n\r\n" in bytes(socket.peek(socket.bytesAvailable())))
            raw = bytes(socket.readAll())
            self.assertTrue(raw.startswith(f"{method} /team{BASE}{route} ".encode()))
            self.assertIn(b"authorization: bearer synthetic", raw.lower())
            self.assertEqual(b"x-requested-with:" in raw.lower(), method == "POST")
            return socket

        self.save(A, self.target)
        ticket = request("/clips/download-ticket", "POST")
        body = json.dumps({"url": TICKET}).encode()
        ticket.write(
            f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body
        )
        ticket.disconnectFromHost()
        redirect = request(TICKET[len(BASE) :])
        redirect.write(
            b"HTTP/1.1 303 See Other\r\nLocation: download?d=x.4.s\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        )
        redirect.disconnectFromHost()
        movie = request("/clips/download?d=x.4.s")
        movie.write(b"HTTP/1.1 200 OK\r\nContent-Length: 24\r\nConnection: close\r\n\r\n" + MP4[:12])
        movie.flush()
        wait(lambda: self.p._downloads[A].size == 12)
        self.assertFalse(self.target.exists())
        movie.write(MP4[12:])
        movie.disconnectFromHost()
        wait(lambda: not self.p.downloading)
        self.assertEqual(self.target.read_bytes(), MP4)

    def test_cancel_retry_and_logout_ignore_late_packets_and_discard_partial_files(self):
        p = self.p
        self.target.write_bytes(b"old")
        self.save(A, self.target)
        first = self.redeem()
        first.chunk(MP4[:12], 12, 24)
        p.cancelDownload(A)
        self.assertTrue(first.aborted)
        self.assertIn("cancelled", p.downloadResults[A])
        self.save(A, self.target)
        second = self.redeem()
        first.complete(MP4)
        self.assertEqual(p.clipDownloads, {A: -1})
        second.chunk(MP4[:12], 12, 24)
        self.save(B, self.other)
        ticket = self.calls[-1]
        p.reset()
        self.assertTrue(second.aborted and ticket.aborted)
        ticket.complete({"url": TICKET})
        second.complete(MP4)
        self.assertEqual(self.target.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [self.target])
        self.assertFalse(p.clipDownloads or p.downloadResults)

    def test_rejections_are_clear_retryable_and_never_repeat_server_grants(self):
        self.save(A, self.target)
        self.calls[-1].complete(None, 403, TICKET)
        self.assertIn("no longer allows", self.p.downloadResults[A])
        self.assertNotIn(TICKET, self.p.downloadResults[A])
        for reply in (
            lambda r: r.complete(MP4, 206),
            lambda r: r.complete(MP4, **{"content-length": "123"}),
            lambda r: r.complete(b"not an MP4 file"),
            lambda r: r.downloadProgress.emit(1, CLIP_LIMIT + 1),
        ):
            self.save(A, self.target)
            reply(self.redeem())
            self.assertFalse(self.p.downloading or self.target.exists())
            self.assertTrue(self.p.downloadResults[A])

    def test_a_failed_save_is_reported_and_a_closed_dialog_starts_nothing(self):
        self.chosen.target = None
        self.p.saveClip(A, False)
        self.chosen.target = self.root / "clip.txt"
        self.p.saveClip(A, False)
        self.assertIn(".mp4", self.p.downloadResults[A])
        self.assertTrue(self.chosen.saves[-1].cancelled)
        self.assertFalse(self.calls or self.p.downloading)
        self.save(A, self.target)
        with patch.object(self.chosen.saves[-1], "commit", side_effect=lambda done: done("Disk full")):
            self.redeem().complete(MP4)
        self.assertEqual(self.p.downloadResults[A], "Disk full")
        self.save(A, self.target)
        with patch.object(self.chosen.saves[-1], "write", side_effect=BrokenPipeError):
            self.redeem().complete(MP4)
        self.assertIn("disk space", self.p.downloadResults[A])
        self.assertTrue(self.chosen.saves[-1].cancelled)
        self.assertFalse(self.target.exists())

    def test_the_file_reaches_its_place_after_the_reply_is_gone(self):
        self.save(A, self.target)
        waiting = []
        with patch.object(self.chosen.saves[-1], "commit", side_effect=waiting.append):
            transfer = self.redeem()
            transfer.complete(MP4)
        # Qt deletes the reply before the helper answers.
        transfer.isRunning = Mock(side_effect=RuntimeError("Internal C++ object already deleted"))
        self.p.cancelDownload(A)
        self.assertIn(A, self.p.clipDownloads)
        waiting[0]("")
        self.assertEqual(self.p.downloadResults[A], "Clip saved.")
        self.assertFalse(self.p.downloading)

    def test_parked_account_is_retained_and_only_its_owner_can_see_results(self):
        api = Transport(offline=True)
        client = Client(Config(), api, Plugin(api), Voice(api), Extras(api))
        self.addCleanup(client.disconnectServer)
        accounts = []
        for site in ("https://one.invalid", "https://two.invalid"):
            account = Account(client, site, "synthetic", True)
            account.prepare_panel()
            self.configure(account.plugin)
            account.panel_running = True
            client._accounts[site] = account
            accounts.append(account)
        owner, other = accounts
        client._active = owner
        client._set_panel(owner)
        first = owner.plugin
        self.save(A, self.target, first)
        reply = self.redeem()
        first.park()
        client._active = other
        client._set_panel(other)
        client._trim_panels()
        self.assertTrue(owner.panel_running)
        notices = []
        client.feedback.connect(notices.append)
        reply.chunk(MP4, 24, 24)
        self.assertEqual(first.clipDownloads[A], 99)
        self.assertFalse(client.plugin.clipDownloads)
        reply.complete()
        self.assertEqual(self.target.read_bytes(), MP4)
        self.assertFalse(notices or client.plugin.downloadResults)
        client._trim_panels()
        self.assertFalse(owner.panel_running)
        client._active = owner
        client._set_panel(owner)
        self.configure(first)
        first._read("clips")
        self.calls[-1].complete({"clips": first.clips})
        self.assertEqual(first.downloadResults[A], "Clip saved.")
        owner.panel_running = True
        self.save(B, self.other, first)
        pending = self.redeem()
        pending.chunk(MP4[:12], 12, 24)
        client.signOutServer(owner.site)
        self.assertTrue(pending.aborted)
        pending.complete(MP4)
        self.assertFalse(self.other.exists() or first.clipDownloads or first.downloadResults)

    def test_download_requires_linked_access_and_permission(self):
        self.p._access["access"] = "letIn"
        self.save(A, self.target)
        self.p._access["access"] = "linked"
        self.p._clips[0]["canDownload"] = "true"
        self.save(A, self.target)
        self.assertFalse(self.calls or self.p.downloading or self.chosen.asked)
        self.p._clips[0]["canDownload"] = True
        self.save(A, self.target)
        self.assertEqual(len(self.calls), 1)
        # Not a TV session, so the button on the remote opens the dialog too.
        self.p.saveClip(B, True)
        self.assertEqual(self.chosen.asked, [("clip", f"clip-{A}.mp4"), ("clip", f"clip-{B}.mp4")])

    def test_tv_save_progress_and_cancel_keep_remote_focus(self):
        self.chosen.downloads = self.root / "My Downloads #100%"
        self.chosen.downloads.mkdir()

        def probe(window, client):
            client.demo()
            panel = client.plugin
            self.configure(panel)
            panel._clips[0]["canShare"] = True
            panel._preview = False
            panel._notify()
            window.requestActivate()
            QTest.qWait(240)
            QTest.keyClick(window, Qt.Key_L, Qt.ControlModifier)
            QTest.qWait(170)
            for key in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Down, Qt.Key_Right, Qt.Key_Right):
                QTest.keyClick(window, key)
                QTest.qWait(65)
            button = window.activeFocusItem()
            self.assertEqual(button.objectName(), "clipSave0")
            tile = button
            while tile.objectName() != "pluginCard0":
                tile = tile.parentItem()
            vote = tile.findChild(QObject, "clipVote0")
            share = tile.findChild(QObject, "pluginShare0")
            window.showNormal()
            for screen_width in (960, 1280):
                window.resize(screen_width, screen_width * 9 // 16)
                QTest.qWait(120)
                unit = window.property("scale")
                for action in (vote, button, share):
                    self.assertTrue(action.isVisible() and action.property("mediaFace"))
                    self.assertGreaterEqual(action.height(), 49 * unit)
                    glyph = action.findChild(QObject, "panelGlyph")
                    self.assertTrue(glyph.property("drawing"))
                    self.assertGreaterEqual(glyph.width(), 29 * unit)
                self.assertLessEqual(vote.x() + vote.width() + 6 * unit, button.x())
                self.assertLessEqual(button.x() + button.width() + 6 * unit, share.x())
                self.assertEqual(button, window.activeFocusItem())
            width = button.width()
            QTest.keyClick(window, Qt.Key_Select)
            reply = self.redeem()
            reply.chunk(MP4[:12], 12, 24)
            QTest.qWait(60)
            self.assertEqual(panel.clipDownloads[A], 50)
            self.assertIn("50%", tile.property("downloadStatus"))
            self.assertEqual(button.property("text"), "Cancel")
            self.assertEqual(button.width(), width)
            self.assertEqual(button, window.activeFocusItem())
            QTest.keyClick(window, Qt.Key_Select)
            self.assertTrue(reply.aborted)
            self.assertEqual(button.property("text"), "Save")
            QTest.keyClick(window, Qt.Key_Select)
            self.redeem().complete(MP4)
            self.assertIn("Downloads", panel.downloadResults[A])
            self.assertEqual(tile.property("downloadStatus"), panel.downloadResults[A])
            self.assertEqual(button, window.activeFocusItem())

        self.assertEqual(_window(self.app, Config(), "Bigscreen", probe=probe), 0)
        self.assertFalse(self.chosen.asked)
        self.assertEqual((self.chosen.downloads / f"clip-{A}.mp4").read_bytes(), MP4)
