"""Keep a window of one process above a window of another on Wayland.

Qt has no call for this. The compositor's xdg-foreign protocol does it: the lower window gets a
name, which the other process then gives as the parent of its own window. The requests go through
libwayland on Qt's own connection, with a queue of their own so that Qt never sees the answers.
"""

import ctypes as C
import re

from PySide6.QtGui import QGuiApplication

NAME = re.compile(r"[A-Za-z0-9-]{1,64}")
DESTROY = 1  # WL_MARSHAL_FLAG_DESTROY
# ctypes raises MemoryError where the system refuses a program the memory for callbacks.
FAILURES = (
    AttributeError,
    C.ArgumentError,
    MemoryError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)


class _Interface(C.Structure):
    pass


class _Message(C.Structure):
    _fields_ = [
        ("name", C.c_char_p),
        ("signature", C.c_char_p),
        ("types", C.POINTER(C.POINTER(_Interface))),
    ]


_Interface._fields_ = [
    ("name", C.c_char_p),
    ("version", C.c_int),
    ("method_count", C.c_int),
    ("methods", C.POINTER(_Message)),
    ("event_count", C.c_int),
    ("events", C.POINTER(_Message)),
]

GLOBAL = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32, C.c_char_p, C.c_uint32)
GLOBAL_REMOVE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32)
HANDLE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_char_p)
DESTROYED = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p)


def _messages(*rows):
    """Each row is a name, a signature and one interface or None for every argument."""
    if not rows:
        return None
    table = (_Message * len(rows))()
    for message, (name, signature, *types) in zip(table, rows, strict=True):
        assert len(types) == len(signature)
        pointers = (C.POINTER(_Interface) * max(1, len(types)))(
            *(C.pointer(kind) if kind is not None else None for kind in types)
        )
        message.name, message.signature = name, signature
        message.types = C.cast(pointers, C.POINTER(C.POINTER(_Interface)))
    return table


class _Library:
    def __init__(self):
        self.wl = wl = C.CDLL("libwayland-client.so.0")
        ptr = C.c_void_p
        for name, result, *arguments in (
            ("wl_display_create_queue", ptr, ptr),
            ("wl_display_roundtrip_queue", C.c_int, ptr, ptr),
            ("wl_display_dispatch_queue_pending", C.c_int, ptr, ptr),
            ("wl_event_queue_destroy", None, ptr),
            ("wl_proxy_create_wrapper", ptr, ptr),
            ("wl_proxy_wrapper_destroy", None, ptr),
            ("wl_proxy_set_queue", None, ptr, ptr),
            ("wl_proxy_add_listener", C.c_int, ptr, ptr, ptr),
            ("wl_proxy_get_class", C.c_char_p, ptr),
            ("wl_proxy_destroy", None, ptr),
        ):
            function = getattr(wl, name)
            function.restype, function.argtypes = result, arguments
        # Its further arguments depend on the request.
        wl.wl_proxy_marshal_flags.restype = ptr
        wl.wl_proxy_marshal_flags.argtypes = [
            ptr,
            C.c_uint32,
            C.POINTER(_Interface),
            C.c_uint32,
            C.c_uint32,
        ]
        self.registry = _Interface.in_dll(wl, "wl_registry_interface")
        surface = _Interface.in_dll(wl, "wl_surface_interface")
        end = (b"destroy", b"")
        self.exported = self._interface(b"zxdg_exported_v2", (end,), ((b"handle", b"s", None),))
        self.exporter = self._interface(
            b"zxdg_exporter_v2", (end, (b"export_toplevel", b"no", self.exported, surface))
        )
        self.imported = self._interface(
            b"zxdg_imported_v2", (end, (b"set_parent_of", b"o", surface)), ((b"destroyed", b""),)
        )
        self.importer = self._interface(
            b"zxdg_importer_v2", (end, (b"import_toplevel", b"ns", self.imported, None))
        )

    @staticmethod
    def _interface(name, methods, events=()):
        return _Interface(name, 1, len(methods), _messages(*methods), len(events), _messages(*events))


_library = None


class _Tie:
    """One object of the protocol, for as long as the windows belong together."""

    def __init__(self, window):
        global _library
        app = QGuiApplication.instance()
        if app.platformName() not in ("wayland", "wayland-egl") or not window.isVisible():
            raise ValueError("Not a window on Wayland")
        _library = _library or _Library()
        self.wl = _library.wl
        self.display = app.nativeInterface().display()
        # On Wayland this is the address of the window's surface. A Qt that only counts its
        # windows would answer with a small number.
        self.surface = window.winId()
        if not self.display or self.surface < 1 << 16:
            raise ValueError("No Wayland surface")
        if self.wl.wl_proxy_get_class(self.surface) != b"wl_surface":
            raise ValueError("No Wayland surface")
        self.kept = []  # What the library calls or reads must outlive it.
        self.proxies = []
        self.queue = self.wl.wl_display_create_queue(self.display)
        if not self.queue:
            raise OSError("No Wayland queue")

    def _call(self, proxy, request, interface=None, *arguments):
        made = self.wl.wl_proxy_marshal_flags(
            proxy, request, C.byref(interface) if interface else None, 1, 0, *arguments
        )
        if interface:
            if not made:
                raise OSError("Wayland request failed")
            self.proxies.append((made, interface is not _library.registry))
        return made

    def _listen(self, proxy, *callbacks):
        table = (C.c_void_p * len(callbacks))(*(C.cast(call, C.c_void_p) for call in callbacks))
        self.kept += [*callbacks, table]
        if self.wl.wl_proxy_add_listener(proxy, C.cast(table, C.c_void_p), None):
            raise OSError("Wayland listener failed")

    def _wait(self):
        if self.wl.wl_display_roundtrip_queue(self.display, self.queue) < 0:
            raise OSError("Wayland connection failed")

    def _bind(self, interface):
        """The compositor's global object of this kind."""
        found = []

        def seen(data, registry, number, name, version):
            if name == interface.name:
                found.append(number)

        display = self.wl.wl_proxy_create_wrapper(self.display)
        if not display:
            raise OSError("Wayland request failed")
        try:
            self.wl.wl_proxy_set_queue(display, self.queue)
            registry = self._call(display, 1, _library.registry, None)
        finally:
            self.wl.wl_proxy_wrapper_destroy(display)
        self._listen(registry, GLOBAL(seen), GLOBAL_REMOVE(lambda *_: None))
        self._wait()
        if not found:
            raise OSError("The compositor cannot do this")
        return self._call(
            registry, 0, interface, C.c_uint32(found[0]), C.c_char_p(interface.name), C.c_uint32(1), None
        )

    def close(self):
        proxies, self.proxies = self.proxies, []
        for proxy, destructor in reversed(proxies):
            if destructor:  # Request 0 of all four interfaces.
                self.wl.wl_proxy_marshal_flags(proxy, 0, None, 1, DESTROY)
            else:
                self.wl.wl_proxy_destroy(proxy)
        queue, self.queue = self.queue, None
        if queue:
            self.wl.wl_event_queue_destroy(queue)
        self.kept = []


class Lower(_Tie):
    """The window that stays below. Only somebody who knows the name can put a window above it."""

    def __init__(self, window):
        super().__init__(window)
        self.name = ""
        try:
            exporter = self._bind(_library.exporter)
            exported = self._call(exporter, 1, _library.exported, None, C.c_void_p(self.surface))
            names = []
            self._listen(exported, HANDLE(lambda data, proxy, name: names.append(name)))
            self._wait()
            name = names[0].decode("ascii") if names else ""
            if not NAME.fullmatch(name):
                raise ValueError("Invalid window name")
            self.name = name
        except BaseException:
            self.close()
            raise


class Upper(_Tie):
    """The window that stays above. It has to be on screen, and to be tied again after it was hidden."""

    def __init__(self, window, name):
        super().__init__(window)
        self.gone = False
        try:
            if not NAME.fullmatch(name):
                raise ValueError("Invalid window name")
            importer = self._bind(_library.importer)
            imported = self._call(importer, 1, _library.imported, None, C.c_char_p(name.encode("ascii")))

            def ended(data, proxy):
                self.gone = True

            self._listen(imported, DESTROYED(ended))
            self._call(imported, 1, None, C.c_void_p(self.surface))
            self._wait()
        except BaseException:
            self.close()
            raise

    def holds(self):
        """The lower window may have closed or been hidden since."""
        if self.queue and not self.gone:
            self.wl.wl_display_dispatch_queue_pending(self.display, self.queue)
        return bool(self.queue) and not self.gone


def lower(window):
    """None where this is not possible. The windows are then independent, as anywhere else."""
    try:
        return Lower(window)
    except FAILURES:
        return None


def upper(window, name):
    try:
        return Upper(window, name)
    except FAILURES:
        return None
