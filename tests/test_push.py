"""Independently exercise the plugin handshake, authenticated payload and privacy defaults."""

import base64
import os
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from cryptography.exceptions import InvalidTag
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from matty import webpush
from matty.config import Config
from matty.push import Push, endpoint, packet
from matty.push_bus import provider


class Delivery(unittest.TestCase):
    def test_rfc8291_section_five(self):
        # Published interoperability vector from https://www.rfc-editor.org/rfc/rfc8291#section-5
        keys = dict(
            private="q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
            p256dh="BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
            auth="BTBZMqHH6r4Tts7J_aSIgg",
        )
        record = base64.urlsafe_b64decode(
            "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
            "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
            "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN=="
        )
        self.assertEqual(webpush.open_record(keys, record), b"When I grow up, I want to be a watermelon")
        for value in (
            record[:-1],
            bytes(4100),
            bytes(100),
            record[:-1] + b"!",
            record[:20] + b"@" + record[21:],
        ):
            with self.assertRaises((InvalidTag, ValueError)):
                webpush.open_record(keys, value)

    def test_validation(self):
        self.assertTrue(endpoint("https://ntfy.example/push?id=800"))
        for bad in (
            "http://insecure/x",
            "https://example.org\\@else",
            "https://a:b@host/t",
            "https://host:99999/",
            "file:///a",
            "https://a#b",
            [],
        ):
            self.assertFalse(endpoint(bad))
        self.assertTrue(provider("org.unifiedpush.Distributor.example_app"))
        self.assertFalse(provider("org.unifiedpush.DistributorX.attack"))
        self.assertFalse(provider("org.freedesktop.Notifications"))

    def test_expired_or_wrong_user(self):
        for body in (
            b'{"v":1,"type":"message","user":"else"}',
            b'{"v":1,"type":"test","user":"me","at":1}',
            b"null",
            b"[]",
            b"{}",
        ):
            with patch.object(webpush, "open_record", return_value=body), self.assertRaises(ValueError):
                packet({"uid": "me"}, b"")

    def test_registration_reply_must_belong_to_current_request_and_session(self):
        self.application = QCoreApplication.instance() or QApplication([])
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root))
        vault = self.enterContext(patch("matty.push.Wallet")).return_value
        self.enterContext(patch("matty.push.Connector"))
        site = "https://chat.example"
        cfg = Config()
        cfg.settings.update(remember=True, notifications=True)
        p = Push(cfg)
        self.addCleanup(p.close)
        a = Mock(site=site, closed=False, cached=True)
        a.api.epoch = 1
        dist = "org.unifiedpush.Distributor.Mock"
        p.subscribe(a, dist)
        late = a.api.request.call_args.args[2]
        p.remove(site)
        p.subscribe(a, dist)
        current = a.api.request.call_args.args[2]
        reply = {"push": {"state": "on", "key": webpush.new_keys()["p256dh"]}}
        late(reply, "")
        self.assertIn(site, p.pending)
        vault.get.assert_not_called()
        a.api.epoch += 1
        current(reply, "")
        for key in ("remember", "notifications"):
            p.subscribe(a, dist)
            cfg.settings[key] = False
            a.api.request.call_args.args[2](reply, "")
            cfg.settings[key] = True
        p.subscribe(a, dist)
        p.retire()
        with patch.object(p, "marker") as marker, patch("matty.push.Transport") as transport:
            self.assertFalse(p.handle("late", lambda _: True, "Message", {"message": [1]}))
            p.send(site, "late", "POST", "/confirm", {}, {})
            marker.assert_not_called()
            transport.assert_not_called()
        p.close()
        a.api.request.call_args.args[2](reply, "")
        vault.get.assert_not_called()
        vault.save.assert_not_called()

    def test_push_flow(self):
        self.application = QCoreApplication.instance() or QApplication([])
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=root))
        vault = self.enterContext(patch("matty.push.Wallet")).return_value
        self.enterContext(patch("matty.push.Connector"))
        site = "https://chat.example/instance"
        data = {site: {"uid": "me", "token": "session"}}
        vault.get.side_effect = data.__getitem__
        vault.save.side_effect = data.__setitem__
        vault.forget.side_effect = data.pop
        cfg = Config()
        cfg.settings.update(remember=True, notifications=True, previews=False)
        cfg.servers = [dict(url=site, name="My server")]
        p = Push(cfg)
        self.addCleanup(p.close)
        self.enterContext(patch.object(p, "send"))
        a = Mock(site=site, closed=False, cached=True)
        a.api.token = "session"
        a.api.my_id = "me"
        dist = "org.unifiedpush.Distributor.Mock"
        p.subscribe(a, dist)
        key = webpush.new_keys()["p256dh"]
        a.api.request.call_args.args[2]({"push": {"state": "on", "key": key}}, "")
        reg = p.bus.request.call_args.args
        self.assertEqual(reg[0:2], (dist, "Register"))
        self.assertEqual(reg[2]["vapid"], key)
        token = reg[2]["token"]
        self.assertNotIn(token, p.path(site).read_text())
        self.assertNotIn("private", p.path(site).read_text())

        def owner(name):
            return name == dist

        fields = {"endpoint": "https://up.example/secret"}
        self.assertFalse(p.handle(token, lambda _: False, "NewEndpoint", fields))
        self.assertFalse(p.handle("other", owner, "NewEndpoint", fields))
        self.assertTrue(p.handle(token, owner, "NewEndpoint", fields))
        args = p.send.call_args.args
        self.assertEqual(args[:4], (site, "session", "PUT", ""))
        self.assertEqual(set(args[4]), {"endpoint", "p256dh", "auth", "key"})
        import json

        hello = dict(type="hello", nonce="a" * 21 + "A", user="me", at=int(time.time() * 1000), v=1)
        with patch.object(webpush, "open_record", return_value=json.dumps(hello)):
            self.assertTrue(p.handle(token, owner, "Message", {"message": [3]}))
        self.assertEqual(p.send.call_args.args[2:5], ("POST", "/confirm", {"nonce": hello["nonce"]}))
        msg = hello | dict(type="message", text="private", post="pid", channel="cid", root="")
        with patch.object(webpush, "open_record", return_value=json.dumps(msg)):
            for _ in range(2):
                p.handle(token, owner, "Message", {"message": [3]})
        p.bus.notify.assert_called_once_with("Matty", "New message")
        p.remove(site)
        self.assertFalse(p.path(site).exists())
        self.assertFalse(p.handle(token, owner, "NewEndpoint", fields))
        self.assertEqual(set(data), {site})
        self.assertEqual(p.send.call_args.args[2], "DELETE")
