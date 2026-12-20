"""Detect lost headphone routes without changing the desktop's audio settings."""

import json
import os
import re
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Slot
from PySide6.QtMultimedia import QMediaDevices


def route_text_is_private(*labels):
    return any(
        re.search(
            r"head[ _-]?(?:phones?|sets?)|ear[ _-]?(?:phones?|buds?)|airpods|in[ _-]?ear|bluez[._-]|bluetooth|a2dp|hands[ _-]?free",
            str(name),
            re.I,
        )
        for name in labels
    )


def is_headset(device):
    return route_text_is_private(bytes(device.id()).decode(errors="replace"), device.description())


def device_key(device):
    return bytes(device.id()).hex() if device and not device.isNull() else ""


def pulse_routes(rows):
    """Match the in-use port, never the mere presence of a headphone socket."""
    result = {}
    for sink in rows:
        name = sink["name"]
        props = sink.get("properties") or {}
        port = sink.get("active_port") or ""
        ports = sink.get("ports") or []
        if isinstance(ports, dict):
            ports = ports.values()
        active = next((p for p in ports if p.get("name") == port), {})
        private = route_text_is_private(port, active.get("description"), active.get("type"))
        if not private and not re.search("speaker|lineout|hdmi", port, re.I):
            private = route_text_is_private(
                name,
                sink.get("description"),
                props.get("device.form_factor"),
                props.get("device.icon_name"),
                props.get("device.bus"),
            )
        if active.get("availability") in ("not available", "no", "unavailable"):
            private = False
        aliases = {name, sink.get("description"), props.get("node.name"), props.get("object.serial")}
        result[name] = (private, {str(v) for v in aliases if v})
    return result


def matches(device, aliases):
    return bytes(device.id()).decode(errors="replace") in aliases or device.description() in aliases


class PortWatcher(QObject):
    """Listen to PipeWire-Pulse for jack changes invisible to QMediaDevices."""

    def __init__(self, parent):
        super().__init__(parent)
        self.monitor = None
        self.pending = {}
        self.dirty = False
        self.retry = QTimer(self, singleShot=True, interval=3000)
        self.retry.timeout.connect(self.start)
        self.deadline = QTimer(self, singleShot=True, interval=2000)
        self.deadline.timeout.connect(self.abort)
        self.batch = QTimer(self, singleShot=True, interval=20)
        self.batch.timeout.connect(self.refresh)
        self.enabled = False

    def process(self, args):
        job = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        env.insert("PULSE_SERVER", "unix:" + str(self.socket))
        job.setProcessEnvironment(env)
        job.setProgram("/usr/bin/pactl")
        job.setArguments(args)
        job.setStandardErrorFile(QProcess.nullDevice())
        return job

    def start(self):
        self.enabled = True
        if self.monitor is not None:
            return
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime or not Path("/usr/bin/pactl").is_file():
            return
        self.socket = Path(runtime) / "pulse/native"
        if os.environ.get("PULSE_SERVER") not in (None, "", "unix:" + str(self.socket), str(self.socket)):
            return
        if not self.socket.is_socket():
            self.retry.start()
            return
        self.monitor = job = self.process(["subscribe"])
        job.started.connect(self.refresh)
        job.readyReadStandardOutput.connect(self.events)
        job.finished.connect(lambda: self.disconnected(job))
        job.errorOccurred.connect(lambda: self.disconnected(job))
        job.start()

    def events(self):
        while self.monitor and self.monitor.canReadLine():
            line = bytes(self.monitor.readLine())
            if re.search(rb" on (sink|server|card) #", line) and not self.batch.isActive():
                self.batch.start()

    def disconnected(self, job):
        if job is not self.monitor:
            return
        self.monitor = None
        job.deleteLater()
        self.abort()
        self.parent().ports("", {})
        if self.enabled:
            self.retry.start()

    def refresh(self):
        if not self.monitor:
            return
        if self.pending:
            self.dirty = True
            return
        self.dirty = False
        self.data = {}
        self.deadline.start()
        for key, args in (("default", ["get-default-sink"]), ("sinks", ["--format=json", "list", "sinks"])):
            job = self.pending[key] = self.process(args)
            job.finished.connect(lambda code, status, k=key, j=job: self.finish(k, j, code))
            job.errorOccurred.connect(lambda error, k=key, j=job: self.finish(k, j, 1))
            job.start()

    def finish(self, key, job, code):
        if self.pending.get(key) is not job:
            return
        self.pending.pop(key)
        if code == 0:
            self.data[key] = bytes(job.readAllStandardOutput())
        job.deleteLater()
        if self.pending:
            return
        self.deadline.stop()
        try:
            default = self.data["default"].decode().strip()
            routes = pulse_routes(json.loads(self.data["sinks"]))
        except (ValueError, TypeError, KeyError, AttributeError):
            if self.monitor:
                self.parent().ports("", {})
        else:
            self.parent().ports(default, routes)
        if self.dirty:
            self.refresh()

    def abort(self):
        self.deadline.stop()
        self.batch.stop()
        pending, self.pending = self.pending, {}
        for job in pending.values():
            job.kill()
            job.waitForFinished(200)
            job.deleteLater()
        if self.enabled and pending:
            self.parent().ports("", {})

    def stop(self):
        self.enabled = False
        self.retry.stop()
        self.abort()
        if self.monitor:
            job, self.monitor = self.monitor, None
            job.kill()
            job.waitForFinished(300)
            job.deleteLater()


class AudioRoutes(QObject):
    def __init__(self, client, routing, inactive=False):
        super().__init__(client)
        self.client, self.routing = client, routing
        self.inactive = inactive or client.template
        self.devices = self.default = None
        self.sinks, self.sink = {}, ""
        self.ports_monitor = PortWatcher(self)
        routing.mumble.privateOutput = self.private

    def private(self, device):
        return is_headset(device) or any(
            private and matches(device, aliases) for private, aliases in self.sinks.values()
        )

    @Slot(bool)
    def watch(self, enabled):
        if self.inactive or self.client.isDemo:
            enabled = False
        if enabled and self.devices is None:
            self.devices = QMediaDevices(self)
            self.default = self.devices.defaultAudioOutput()
            self.devices.audioOutputsChanged.connect(self.outputs)
            self.ports_monitor.start()
        elif not enabled and self.devices is not None:
            self.devices.audioOutputsChanged.disconnect(self.outputs)
            self.devices.deleteLater()
            self.devices = self.default = None
            self.sinks, self.sink = {}, ""
            self.ports_monitor.stop()

    def outputs(self):
        if not self.devices:
            return
        previous, self.default = self.default, self.devices.defaultAudioOutput()
        if previous and not previous.isNull() and self.private(previous):
            if (
                self.default.isNull()
                or not self.private(self.default)
                or (
                    device_key(previous) != device_key(self.default)
                    and not any(device_key(d) == device_key(previous) for d in self.devices.audioOutputs())
                )
            ):
                self.protect()

    def ports(self, default, sinks):
        old, self.sinks = self.sinks, sinks
        previous, self.sink = self.sink, default
        if not self.devices:
            return
        for name, (private, aliases) in old.items():
            if not private:
                continue
            lost = name not in sinks or not sinks[name][0]
            direct = self.routing.mumble
            if lost and direct.active and direct.selectedOutput:
                # Qt can remove the device before delivering audioOutputsChanged.
                if direct._output and matches(direct._output, aliases):
                    self.protect(direct.selectedOutput)
            if name == previous and (lost or not sinks.get(default, (False,))[0]):
                self.protect()

    def protect(self, key=""):
        call = self.routing.call
        if key:
            affected = self.routing.mumble.protectOutput(key)
            media = False
        else:
            affected = call.active and call.protectOutput()
            # Evaluate all three, even when the first already muted.
            media = self.client.playback.protectOutput()
            media |= self.client.twitch.protectOutput()
            window = getattr(self.client, "window", None)
            if window:
                media |= bool(window.protectAttachment())
        if affected or media:
            text = "Headphones disconnected. "
            if affected and media:
                text += "Media, voice and microphone are off."
            elif affected:
                text += "Voice and microphone are off."
            else:
                text += "Media muted."
            self.client.feedback.emit(text)
