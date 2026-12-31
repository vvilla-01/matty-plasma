"""Opus voice through libopus. Packets from other people are decoded in a process of their own."""

import ctypes as C
import socket
import struct
import subprocess
import time
from itertools import count

HEADER = struct.Struct("<II")  # Number of the request, or 0 to forget a speaker, and the speaker.
PACKET = 8192
SPEAKERS = 32
MISSES = 10  # Packets in a row without an answer, half a second, until the helper is replaced.


class Opus:
    """One encoder for local PCM or one decoder for a remote speaker."""

    def __init__(self, encode=False):
        lib = C.CDLL("libopus.so.0")
        error = C.c_int()
        self.encode = encode
        create = lib.opus_encoder_create if encode else lib.opus_decoder_create
        create.restype = C.c_void_p
        self.destroy = lib.opus_encoder_destroy if encode else lib.opus_decoder_destroy
        self.destroy.argtypes = [C.c_void_p]
        self.destroy.restype = None
        self.fn = lib.opus_encode if encode else lib.opus_decode
        ptr, num = C.c_void_p, C.c_int
        self.fn.argtypes = [ptr, ptr, num, ptr, num] if encode else [ptr, ptr, num, ptr, num, num]
        self.fn.restype = num
        self.ptr = create(48000, 1, *([2048] if encode else []), C.byref(error))
        if not self.ptr or error.value:
            raise RuntimeError("Cannot create Opus codec")
        if encode:
            lib.opus_encoder_ctl(C.c_void_p(self.ptr), 4002, 32000)

    def convert(self, data):
        if self.encode:
            if len(data) != 1920:
                raise ValueError("Expected 20 ms of 48 kHz mono PCM")
            buff = C.create_string_buffer(1275)
            n = self.fn(self.ptr, data, 960, buff, len(buff))
        else:
            buff = C.create_string_buffer(11520)
            n = 2 * self.fn(self.ptr, data, len(data), buff, 5760, 0)
        return buff.raw[:n] if n > 0 else b""

    def __del__(self):
        if getattr(self, "ptr", None):
            self.destroy(self.ptr)


class Voices:
    """The process that decodes the speakers of a call, without the login, files or connections."""

    def __init__(self):
        self.link = self.process = None
        self.number = self.missed = 0
        # A busy computer drops a packet instead of delaying the window.
        self.wait = 0.05
        self.started = -60.0
        self.ids = count(1)

    def start(self):
        """Ready before the first packet, which would otherwise get lost."""
        if self.link is not None or time.monotonic() - self.started < 1:
            return
        from .decoder import helper, start

        self.started = time.monotonic()
        command, env = helper("matty-plasma-media", "decode_worker")
        ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with theirs:
            try:
                self.process = start(
                    [*command, "voices"],
                    stdin=theirs,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    cwd="/",
                )
            except OSError:
                ours.close()
                return
        self.link, self.ready, self.missed = ours, False, 0

    def stop(self):
        if self.link is not None:
            self.link.close()
            self.link = None
            self.process.kill()
            self.process.wait()

    def _ask(self, speaker, packet):
        self.start()
        if self.link is None or len(packet) > PACKET:
            return b""
        try:
            if not self.ready:
                self.link.setblocking(False)
                try:
                    self.ready = self.link.recv(1) == b"!"
                except BlockingIOError:
                    return b""
            until = time.monotonic() + self.wait
            self.link.settimeout(self.wait)
            self.number = self.number % 0xFFFFFFFF + 1
            self.link.send(HEADER.pack(self.number, speaker) + packet)
            number = None
            # Skip the answer to a packet that took too long. All of them share one deadline.
            while number != self.number:
                if number is not None and time.monotonic() >= until:
                    raise TimeoutError
                # An answer that is already there counts, however late this process looks.
                self.link.settimeout(max(0.001, until - time.monotonic()))
                answer = self.link.recv(HEADER.size + 11520)
                number, _ = HEADER.unpack_from(answer)
            self.missed = 0
            return answer[HEADER.size :] if len(answer) % 2 == 0 else b""
        except TimeoutError:
            self.missed += 1
            if self.missed >= MISSES:
                self.stop()  # It hangs, and is replaced as well.
            return b""
        except (OSError, struct.error):
            self.stop()  # A broken helper is replaced with the next packet.
            return b""

    def forget(self, speaker):
        if self.link is not None:
            try:
                self.link.send(HEADER.pack(0, speaker), socket.MSG_DONTWAIT)
            except OSError:
                pass


voices = Voices()


class Voice:
    """One remote speaker, decoded by the helper."""

    def __init__(self, voices=voices):
        self.voices, self.id = voices, next(voices.ids)

    def convert(self, packet):
        return self.voices._ask(self.id, packet)

    def __del__(self):
        self.voices.forget(self.id)


def serve(read=()):
    """The helper's side."""
    import os

    from .confine import MIB, confine

    decoders = {}
    with socket.socket(fileno=os.dup(0)) as link:
        Opus()  # Loads the library.
        confine(read=read, memory=1024 * MIB, output=MIB)
        link.send(b"!")
        while message := link.recv(HEADER.size + PACKET):
            number, speaker = HEADER.unpack_from(message)
            if not number:
                decoders.pop(speaker, None)
                continue
            # The longest known speaker makes room, should the application ever forget to.
            decoder = decoders.pop(speaker, None) or Opus()
            decoders[speaker] = decoder
            if len(decoders) > SPEAKERS:
                del decoders[next(iter(decoders))]
            link.send(HEADER.pack(number, speaker) + decoder.convert(message[HEADER.size :]))
    return 0
