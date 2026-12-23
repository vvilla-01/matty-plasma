"""One disposable, audio-only WebRTC peer, away from Matty's session and files.

It sends the microphone and plays what others say. It reaches the sound server
and the voice server, but no address, access token, HTTP or desktop bus.
"""

import ipaddress
import json
import os
import re
import sys
import threading

if __package__:
    from . import live_worker
    from .confine import MIB, confine
    from .sdp import answer_lines
else:
    here = os.path.dirname(os.path.abspath(__file__))
    # Not this directory. Its module names must not shadow others.
    sys.path[:] = [os.path.dirname(here), *(p for p in sys.path if p != here)]
    from matty import live_worker
    from matty.confine import MIB, confine
    from matty.sdp import answer_lines

# Nothing else is ever loaded, so no other decoder or source can be reached.
PLUGINS = """
coreelements app webrtc nice dtls srtp sctp rtp rtpmanager udp opus audioconvert audioresample
audiotestsrc audiomixer volume level webrtcdsp pulseaudio
""".split()
NEEDED = """
webrtcbin nicesrc nicesink appsink sctpenc dtlssrtpenc opusenc opusdec rtphdrextclientaudiolevel
webrtcdsp pulsesink pulsesrc
""".split()

# The sound library shares samples in files of up to 64 MiB.
LIMITS = dict(memory=2048 * MIB, output=128 * MIB, files=256, network=True)

# The command pipe is private to the application. Neither the plugin nor the
# remote data channel gets to issue commands, select a device or supply a URI.
_write_lock = threading.Lock()


def send(**event):
    with _write_lock:
        print(json.dumps(event, separators=(",", ":")), flush=True)


def load_gst():
    global Gst, GstWebRTC, GstSdp, GLib
    from gi.repository import GLib

    modules = "Gst", "GstWebRTC", "GstSdp", "GstRtp"
    Gst, GstWebRTC, GstSdp, _ = live_worker.load(PLUGINS, NEEDED, modules)


ELSEWHERE = "This call needs a sound server on this computer. PULSE_SERVER names another one."


def sound_socket(server):
    """The path of the only sound server this process may use."""
    path = server.removeprefix("unix:")
    return path if path.startswith("/") else ""


def voice_offer(text, *, tcp=False):
    """Match the plugin's non-trickled BUNDLE dialect. Keep IPv4 hosts only.

    TCP is offered only to a server that said it takes it, and only as active
    candidates: this computer connects out and never listens (RFC 6544).
    """
    lines = []
    totals = {"UDP": 0, "TCP": 0}
    for line in text.splitlines():
        # libnice and Pion both support BUNDLE. The plugin explicitly rejects
        # port 0 on every section, even GStreamer's bundle-only sections.
        if line in ("a=bundle-only", "a=ice-options:trickle"):
            continue
        if line.startswith("a=candidate:"):
            fields = line.split()
            if len(fields) < 8 or fields[7] != "host":
                continue
            protocol = fields[2].upper()
            if totals.get(protocol, 16) >= 16:
                continue
            if protocol == "TCP" and not (tcp and fields[8:10] == ["tcptype", "active"]):
                continue
            try:
                addr = ipaddress.IPv4Address(fields[4])
            except ValueError:
                continue
            if addr.is_unspecified or addr.is_multicast or addr.is_link_local:
                continue
            totals[protocol] += 1
        lines.append(re.sub(r"^m=(audio|application) 0 ", r"m=\1 9 ", line))
    if not any(totals.values()):
        raise ConnectionError("No IPv4 candidates")
    sdp = "\r\n".join(lines) + "\r\n"
    if (
        lines.count("a=sendonly") != 1
        or lines.count("a=recvonly") != 4
        or sdp.count("m=application ") != 1
        or "opus/48000" not in sdp.lower()
        or "urn:ietf:params:rtp-hdrext:ssrc-audio-level" not in sdp
    ):
        raise ValueError("Invalid voice offer")
    return sdp


def check_answer(text, *, allow_loopback=False, tcp=False):
    """The plugin advertises only literal IPv4 host candidates on its voice port.

    Returns the checked lines, so that GStreamer reads nothing but these.
    """
    candidates = 0
    lines = answer_lines(text)
    for line in lines:
        if line.startswith("m=") and not line.startswith(("m=audio ", "m=application ")):
            raise ValueError("Unexpected media")
        if line.lower().startswith("a=candidate:"):
            fields = line.split()
            if (
                len(fields) < 8
                or not (
                    fields[2].upper() == "UDP"
                    or (tcp and fields[2].upper() == "TCP" and fields[8:10] == ["tcptype", "passive"])
                )
                or fields[6:8] != ["typ", "host"]
                or not 1024 <= int(fields[5]) <= 65535
            ):
                raise ValueError("Invalid voice endpoint")
            addr = ipaddress.IPv4Address(fields[4])
            if (
                addr.is_unspecified
                or addr.is_multicast
                or addr.is_link_local
                or addr.is_reserved
                or (addr.is_loopback and not allow_loopback)
            ):
                raise ValueError("Invalid voice address")
            candidates += 1
    if not 0 < candidates <= 128:
        raise ValueError("Missing or excessive candidates")
    return "\r\n".join(lines) + "\r\n"


# The two audio generators carry digital silence only. The first sustains the
# sending track while the real microphone is in NULL. The second keeps the
# echo cancellation reference clock running between speakers.
PIPELINE = """
    webrtcbin name=peer bundle-policy=max-bundle latency=70
    audiotestsrc is-live=true samplesperbuffer=960 wave=silence
    ! audio/x-raw,rate=48000,channels=1,format=S16LE
    ! input-selector name=selector sync-streams=true sync-mode=clock drop-backwards=true
    ! level audio-level-meta=true post-messages=false
    ! opusenc audio-type=voice frame-size=20 bitrate=40000 inband-fec=true
    ! rtpopuspay pt=111 name=pay
    ! application/x-rtp,media=audio,encoding-name=OPUS,clock-rate=48000,payload=111
    ! peer.
    pulsesrc name=mic client-name=Matty provide-clock=false
    ! audioconvert ! audioresample
    ! audio/x-raw,rate=48000,channels=1,format=S16LE
    ! webrtcdsp probe=echo ! selector.
    audiotestsrc is-live=true samplesperbuffer=960 wave=silence
    ! audio/x-raw,rate=48000,channels=1,format=S16LE
    ! audiomixer name=mixer ignore-inactive-pads=true
    ! audio/x-raw,rate=48000,channels=1,format=S16LE
    ! volume name=output mute=true ! webrtcechoprobe name=echo ! audioconvert ! audioresample
    ! pulsesink name=receiver client-name=Matty buffer-time=60000 latency-time=10000 async=false
"""


class Peer:
    def __init__(self, tcp=False):
        self.tcp = tcp
        self.loop = GLib.MainLoop()
        self.pending = b""
        self.offered = False
        self.answered = False
        self.recording = False
        self.pipeline = Gst.parse_launch(PIPELINE)
        get = self.pipeline.get_by_name
        self.peer = get("peer")
        self.selector = get("selector")
        self.mic = get("mic")
        self.mic.set_locked_state(True)
        self.selector.set_property("active-pad", self.selector.get_static_pad("sink_0"))

        self.ice = self.peer.get_property("ice-agent")
        self.ice.set_property("ice-tcp", tcp)
        self.ice.get_property("agent").set_property("upnp", False)
        ext = Gst.ElementFactory.make("rtphdrextclientaudiolevel")
        ext.set_id(1)
        get("pay").emit("add-extension", ext)
        direction = GstWebRTC.WebRTCRTPTransceiverDirection
        self.outgoing = self.peer.get_static_pad("sink_0")
        self.outgoing.get_property("transceiver").set_property("direction", direction.SENDONLY)
        opus = Gst.Caps.from_string(
            "application/x-rtp,media=audio,encoding-name=OPUS,"
            "clock-rate=48000,payload=111,encoding-params=(string)2"
        )
        for _ in range(4):
            self.peer.emit("add-transceiver", direction.RECVONLY, opus)
        # Prepare branches on this thread. Incoming RTP pads can appear on
        # four different streaming threads at once.
        self.speakers = []
        for _ in range(4):
            branch = Gst.parse_bin_from_description(
                "queue ! rtpopusdepay ! opusdec plc=true use-inband-fec=true "
                "! audioconvert ! audioresample",
                True,
            )
            self.pipeline.add(branch)
            mixer_pad = get("mixer").request_pad_simple("sink_%u")
            if branch.get_static_pad("src").link(mixer_pad) != Gst.PadLinkReturn.OK:
                raise RuntimeError("Cannot connect voice mixer")
            self.speakers.append(branch.get_static_pad("sink"))
        self.peer.connect("pad-added", self._speaker)
        self.peer.connect("notify::connection-state", self._connection)
        self.peer.connect("notify::ice-gathering-state", self._gathered)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self._audio_error)
        bus.connect("message::latency", lambda *_: self.pipeline.recalculate_latency())

    def run(self):
        try:
            self.pipeline.set_state(Gst.State.READY)
            self.data = self.peer.emit("create-data-channel", "voice", None)
            self.data.connect("on-message-string", self._signal)
            self.data.connect("on-close", lambda *_: send(lost=True))
            self.pipeline.set_state(Gst.State.PLAYING)
            GLib.timeout_add(25, self._create_offer)
            GLib.io_add_watch(0, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, self._command)
            self.loop.run()
        finally:
            self.mic.set_state(Gst.State.NULL)
            self.pipeline.set_state(Gst.State.NULL)

    def _create_offer(self):
        # The payloader advertises the audio-level extension once caps arrive.
        if not self.outgoing.get_current_caps():
            return True
        promise = Gst.Promise.new()
        self.peer.emit("create-offer", None, promise)
        promise.wait()
        # Keep the owning GstStructure alive while PyGObject uses its boxed value.
        reply = promise.get_reply()
        offer = reply.get_value("offer")
        if not offer:
            send(error="GStreamer could not create the voice connection.")
            self.loop.quit()
        else:
            self.peer.emit("set-local-description", offer, Gst.Promise.new())
        return False

    def _gathered(self, peer, *_):
        if self.offered or peer.get_property("ice-gathering-state").value_nick != "complete":
            return
        self.offered = True
        description = peer.get_property("local-description")
        try:
            send(offer=voice_offer(description.sdp.as_text(), tcp=self.tcp))
        except ConnectionError:
            send(error="Voice needs an IPv4 network connection.")
        except ValueError:
            send(error="GStreamer could not offer four voice tracks with audio levels.")

    def _apply(self, text, allow_loopback):
        text = check_answer(text, allow_loopback=allow_loopback, tcp=self.tcp)
        result, sdp = GstSdp.SDPMessage.new()
        if (
            result != GstSdp.SDPResult.OK
            or GstSdp.sdp_message_parse_buffer(text.encode(), sdp) != GstSdp.SDPResult.OK
        ):
            raise ValueError("Invalid answer")
        answer = GstWebRTC.WebRTCSessionDescription.new(GstWebRTC.WebRTCSDPType.ANSWER, sdp)
        self.peer.emit("set-remote-description", answer, Gst.Promise.new())
        self.answered = True

    def _speaker(self, peer, pad):
        if pad.get_direction() != Gst.PadDirection.SRC:
            return
        try:
            sink = self.speakers.pop()
        except IndexError:
            send(error="The server sent too many voice tracks.")
            return
        if pad.link(sink) != Gst.PadLinkReturn.OK:
            send(error="Cannot connect an incoming voice track.")

    def _record(self, enable, source=""):
        if self.recording == enable:
            return
        if enable:
            # pulsesrc is locked out of the pipeline's state changes. Set its
            # device before opening it, clearing any previous explicit source.
            if (
                not isinstance(source, str)
                or len(source) > 512
                or "\x00" in source
                or self.mic.get_state(0)[1] != Gst.State.NULL
            ):
                self.mic.set_state(Gst.State.NULL)
                send(micError=True)
                return
            self.mic.set_property("device", source or None)
            if self.mic.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                self.mic.set_state(Gst.State.NULL)
                send(micError=True)
                return
            self.selector.set_property("active-pad", self.selector.get_static_pad("sink_1"))
        else:
            self.selector.set_property("active-pad", self.selector.get_static_pad("sink_0"))
            self.mic.set_state(Gst.State.NULL)
        self.recording = enable

    def _recheck_output(self, name):
        # A session manager move may finish after our first request. Check
        # the actual stream once, without overriding a later user choice.
        if self._output_name == name:
            receiver = self.pipeline.get_by_name("receiver")
            current = receiver.get_property("current-device")
            if current and current != name:
                receiver.set_property("device", name)
        return False

    def _bye(self):
        """Tell the server this is a departure, not a lost network, then close."""
        self._record(False)
        self.pipeline.get_by_name("output").set_property("mute", True)
        self.data.emit("send-string", '{"type":"bye"}')
        # Leave the data channel a moment to send it.
        GLib.timeout_add(250, self.loop.quit)

    def _command(self, *_):
        chunk = os.read(0, 65536)
        if not chunk:
            self.loop.quit()
            return False
        self.pending += chunk
        while b"\n" in self.pending:
            line, self.pending = self.pending.split(b"\n", 1)
            try:
                msg = json.loads(line)
                if "answer" in msg and not self.answered:
                    self._apply(msg["answer"], msg.get("local") is True)
                elif msg.get("bye") is True:
                    self._bye()
                elif "output" in msg:
                    name = msg["output"]
                    if not isinstance(name, str) or not name or len(name) > 512 or "\x00" in name:
                        raise ValueError
                    self._output_name = name
                    self.pipeline.get_by_name("receiver").set_property("device", name)
                    GLib.timeout_add(300, self._recheck_output, name)
                elif "mic" in msg:
                    deaf = bool(msg.get("deaf"))
                    self.pipeline.get_by_name("output").set_property("mute", deaf)
                    self._record(self.answered and msg["mic"] is True and not deaf, msg.get("source", ""))
            except Exception:
                send(error="The voice server sent an invalid connection description.")
                self.loop.quit()
                return False
        return True

    def _signal(self, channel, message):
        if len(message) <= 8192:
            send(signal=message)

    def _connection(self, peer, *_):
        if peer.get_property("connection-state").value_nick in ("failed", "closed", "disconnected"):
            send(lost=True)

    def _audio_error(self, bus, message):
        if message.src == self.mic:
            self._record(False)
            send(micError=True)
        else:
            send(error="Voice audio failed. Check your Plasma sound settings and audio devices.")
            self.loop.quit()


def main(args, read=()):
    try:
        load_gst()
        tcp = args == ["--tcp"]
        server = os.environ.get("PULSE_SERVER", "")
        sound = sound_socket(server)
        if server and not sound:
            send(error=ELSEWHERE)
            return 0
        confine(read=read, tcp=tcp, sound=sound, **LIMITS)
        Peer(tcp=tcp).run()
    except (ImportError, ValueError):
        send(error="Install PyGObject, GStreamer WebRTC, Opus and libnice-gstreamer1 to use voice.")
    except Exception:
        send(error="Unable to start the GStreamer voice connection.")
    return 0


if __name__ == "__main__":
    # A private runtime of a user install lies outside the system directories.
    main(sys.argv[1:], [p for p in sys.path if p.startswith("/")])
    # Skip destructors. A stuck network thread must not keep this process alive.
    os._exit(0)
