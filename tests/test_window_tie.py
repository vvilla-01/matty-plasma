"""The window tie on libwayland's real wire, against a made-up compositor. No desktop is required."""

import ctypes
import socket
import struct
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from matty import window_tie
from matty.window_tie import _Library, lower, upper

NAME = "0a1b2c3d-made-up-name"


class Compositor(threading.Thread):
    """Answers the few requests that a tie makes and writes down what it was asked."""

    def __init__(self, link, offered, name=NAME):
        super().__init__(daemon=True)
        self.link, self.offered, self.name = link, offered, name
        self.objects = {1: "wl_display"}
        self.asked = []

    def send(self, target, event, *values):
        body = b""
        for value in values:
            if isinstance(value, int):
                body += struct.pack("=I", value)
            else:
                text = value.encode() + b"\0"
                body += struct.pack("=I", len(text)) + text + bytes(-len(text) % 4)
        self.link.sendall(struct.pack("=II", target, (8 + len(body)) << 16 | event) + body)

    def run(self):
        data = b""
        while part := self.link.recv(4096):
            data += part
            while len(data) >= 8:
                target, word = struct.unpack("=II", data[:8])
                if len(data) < word >> 16:
                    break
                body, data = data[8 : word >> 16], data[word >> 16 :]
                self.handle(target, word & 0xFFFF, body)

    def handle(self, target, request, body):
        kind = self.objects[target]
        numbers = struct.unpack(f"={len(body) // 4}I", body)
        if kind == "wl_display":
            self.objects[numbers[0]] = "wl_registry"
            if request:
                for number, name in enumerate(self.offered, 7):
                    self.send(numbers[0], 0, number, name, 3)
            else:
                self.send(numbers[0], 0, 0)
                self.send(1, 1, numbers[0])
        elif kind == "wl_registry":
            self.objects[numbers[-1]] = self.offered[numbers[0] - 7]
        else:
            self.asked.append((kind, request))
            if (kind, request) == ("zxdg_exporter_v2", 1):
                self.objects[numbers[0]] = "exported"
                self.surface = numbers[1]
                self.send(numbers[0], 0, self.name)
            elif (kind, request) == ("zxdg_importer_v2", 1):
                self.objects[numbers[0]] = "imported"
                self.imported = numbers[0]
                self.asked[-1] += (body[8:].partition(b"\0")[0].decode(),)
            elif (kind, request) == ("imported", 1):
                self.asked[-1] += (numbers[0],)
            elif not request:
                self.send(1, 1, target)


class WindowTie(unittest.TestCase):
    def connect(self, offered=("wl_compositor", "zxdg_exporter_v2", "zxdg_importer_v2"), **options):
        """A window whose surface lives on a connection to a compositor of our own."""
        ours, theirs = socket.socketpair()
        self.compositor = Compositor(theirs, offered, **options)
        self.compositor.start()
        wl = ctypes.CDLL("libwayland-client.so.0")
        for name in ("wl_display_connect_to_fd", "wl_proxy_create"):
            getattr(wl, name).restype = ctypes.c_void_p
        display = wl.wl_display_connect_to_fd(ours.detach())
        window_tie._library = window_tie._library or _Library()
        interface = ctypes.byref(ctypes.c_char.in_dll(wl, "wl_surface_interface"))
        surface = wl.wl_proxy_create(ctypes.c_void_p(display), interface)
        self.number = wl.wl_proxy_get_id(ctypes.c_void_p(surface))

        def disconnect():
            wl.wl_proxy_destroy(ctypes.c_void_p(surface))
            wl.wl_display_disconnect(ctypes.c_void_p(display))
            self.compositor.join(5)
            theirs.close()

        self.addCleanup(disconnect)
        app = SimpleNamespace(
            platformName=lambda: "wayland",
            nativeInterface=lambda: SimpleNamespace(display=lambda: display),
        )
        self.enterContext(
            patch.object(window_tie, "QGuiApplication", SimpleNamespace(instance=lambda: app))
        )
        self.app, self.sync = app, lambda: wl.wl_display_roundtrip(ctypes.c_void_p(display))
        return SimpleNamespace(isVisible=lambda: True, winId=lambda: surface)

    def test_lower_window_gets_a_name_until_it_is_closed(self):
        tie = lower(self.connect())
        self.assertEqual(tie.name, NAME)
        self.assertEqual(self.compositor.surface, self.number)
        self.assertEqual(self.compositor.asked, [("zxdg_exporter_v2", 1)])
        tie.close()
        tie.close()
        self.sync()
        self.assertEqual(self.compositor.asked[1:], [("exported", 0), ("zxdg_exporter_v2", 0)])

    def test_upper_window_names_its_parent_and_learns_when_that_ends(self):
        tie = upper(self.connect(), NAME)
        self.assertEqual(
            self.compositor.asked, [("zxdg_importer_v2", 1, NAME), ("imported", 1, self.number)]
        )
        self.assertTrue(tie.holds())
        self.compositor.send(self.compositor.imported, 0)
        self.sync()
        self.assertFalse(tie.holds())
        tie.close()
        self.assertFalse(tie.holds())
        self.sync()
        self.assertEqual(self.compositor.asked[2:], [("imported", 0), ("zxdg_importer_v2", 0)])

    def test_windows_stay_independent_where_it_is_not_possible(self):
        window = self.connect(offered=("wl_compositor",))
        self.assertIsNone(lower(window))
        self.assertIsNone(upper(window, NAME))
        self.assertIsNone(lower(None))
        window.winId = lambda: 3
        self.assertIsNone(lower(window), "A number is not an address")
        window.isVisible = lambda: False
        self.assertIsNone(lower(window))
        self.app.platformName = lambda: "xcb"
        window.isVisible = lambda: True
        self.assertIsNone(lower(window))

    def test_odd_names_are_refused_both_ways(self):
        window = self.connect(name="a b")
        self.assertIsNone(lower(window))
        for name in ("", "a b", "x" * 65, "ä", "a\n"):
            self.assertIsNone(upper(window, name))
        self.assertEqual({row[0] for row in self.compositor.asked if row[0] == "imported"}, set())


if __name__ == "__main__":
    unittest.main()
