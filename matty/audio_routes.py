"""Detect lost headphone routes without changing the desktop's audio settings."""

import json
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import Property, QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot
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
        elif not port and not private:
            # A USB adapter may expose a generic Pulse name and only give
            # Qt the headset label. A known speaker port must still win.
            private = None
        aliases = {name, sink.get("description"), props.get("node.name"), props.get("object.serial")}
        result[name] = (private, {str(v) for v in aliases if v})
    return result


def sink_for_device(device, sinks):
    """Prefer the backend ID. Multiple devices can have the same display name."""
    if not device or device.isNull():
        return ""
    ident = bytes(device.id()).decode(errors="replace")
    if ident in sinks:
        return ident
    for label in (ident, device.description()):
        candidates = [name for name, (_, aliases) in sinks.items() if label and label in aliases]
        if candidates:
            return candidates[0] if len(candidates) == 1 else ""
    return ""


def device_for_sink(name, sinks, devices):
    if not name or name not in sinks:
        return None
    matches = []
    for d in devices:
        if bytes(d.id()).decode(errors="replace") == name:
            return d
        if sink_for_device(d, sinks) == name:
            matches.append(d)
    return matches[0] if len(matches) == 1 else None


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
        self.settle = QTimer(self, singleShot=True, interval=300)
        self.settle.timeout.connect(self.refresh)
        self.rechecking = False
        self.enabled = False

    def process(self, args):
        job = QProcess(self)
        flags = QProcess.UnixProcessFlag
        job.setUnixProcessParameters(flags.CloseFileDescriptors | flags.DisableCoreDumps)
        env = QProcessEnvironment()
        source = QProcessEnvironment.systemEnvironment()
        for key in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "PULSE_COOKIE"):
            if source.contains(key):
                env.insert(key, source.value(key))
        env.insert("PATH", "/usr/bin:/bin")
        env.insert("LC_ALL", "C")
        env.insert("PULSE_SERVER", "unix:" + str(self.socket))
        job.setProcessEnvironment(env)
        if args == ["subscribe"]:
            job.setProgram(sys.executable)
            job.setArguments(["-IB", str(Path(__file__).with_name("port_monitor.py")), str(os.getpid())])
        else:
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
        server = os.environ.get("PULSE_SERVER") or runtime + "/pulse/native"
        self.socket = Path(server.removeprefix("unix:"))
        if not self.socket.is_absolute():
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
            if re.search(rb" on (sink|server|card) #", line):
                self.resample()

    def resample(self):
        if not self.monitor:
            return
        # A burst of changes can straddle the two asynchronous pactl replies.
        # React promptly, then recheck once the routing manager settles.
        if self.pending:
            self.dirty = True
        elif not self.batch.isActive():
            self.batch.start()
        self.settle.start()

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
            if default not in routes:
                # The default and device list describe different generations.
                default = ""
                if routes and not self.rechecking:
                    self.rechecking = True
                    self.settle.start()
            else:
                self.rechecking = False
        except (ValueError, TypeError, KeyError, AttributeError):
            if self.monitor:
                self.parent().ports("", {})
        else:
            self.parent().ports(default, routes)
        if self.dirty:
            self.batch.start()

    def abort(self):
        self.deadline.stop()
        self.batch.stop()
        self.settle.stop()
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
    outputsChanged = Signal()
    outputOptions = Property("QVariantList", lambda self: self._options, notify=outputsChanged)
    selectedOutput = Property(str, lambda self: self._selected, notify=outputsChanged)
    outputName = Property(str, lambda self: self._label, notify=outputsChanged)

    def __init__(self, client, routing, inactive=False):
        super().__init__(client)
        self.client, self.routing = client, routing
        self.inactive = inactive or client.template
        self.devices = self.default = None
        self.sinks, self.sink = {}, ""
        self._selected = self._label = ""
        self._bridge = None
        self._bridge_device = None
        self._options = []
        self.ports_monitor = PortWatcher(self)
        routing.mumble.privateOutput = self.private
        routing.mumble.resolveDefault = self.resolve_default
        if hasattr(routing, "changed"):
            routing.changed.connect(self.sync_bridge)

    def sync_bridge(self):
        call = self.routing.call
        current = call if self.devices and call is not self.routing.mumble and call.active else None
        if current is not self._bridge:
            self._bridge = current
            self._bridge_device = None
            self._selected = ""
            self.refresh_bridge()

    def refresh_bridge(self, *, reapply=False):
        # A bridge uses a Pulse sink name, never a Qt description or a server value.
        options, label = [], ""
        if self._bridge and self.devices:
            devices = self.devices.audioOutputs()
            outputs = {
                name: d for d in devices if (name := sink_for_device(d, self.sinks)) and not d.isNull()
            }
            target = self._selected or self.sink
            default = outputs.get(self.sink)
            if self.sink and outputs:
                options = [{"key": "", "name": default.description() if default else self.sink}]
                options.extend({"key": key, "name": d.description()} for key, d in outputs.items())
            self._bridge_device = output = outputs.get(target)
            if target and target in self.sinks:
                self._bridge.set_output(target, output, reapply=reapply)
            label = output.description() if output else target
        if self._options != options or self._label != label:
            self._options, self._label = options, label
            self.outputsChanged.emit()

    @Slot(str)
    def chooseOutput(self, name):
        if (
            self._bridge
            and self._bridge is self.routing.call
            and self._bridge.connected
            and any(row["key"] == name for row in self._options)
        ):
            self._selected = name
            self.refresh_bridge()
            self.outputsChanged.emit()

    def resolve_default(self, devices, fallback):
        """Qt may keep reporting the previous default long after a rapid A/B/A."""
        resolved = device_for_sink(self.sink, self.sinks, devices)
        if resolved is not None:
            return resolved
        return next((d for d in devices if device_key(d) == device_key(fallback)), None)

    def private(self, device):
        name = sink_for_device(device, self.sinks)
        if name:
            return self.sinks[name][0]
        return is_headset(device)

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
        self.sync_bridge()

    def outputs(self):
        if not self.devices:
            return
        self.ports_monitor.resample()
        previous = self.default
        devices = self.devices.audioOutputs()
        # A quick detach and return can fit entirely between Pulse samples.
        # Check the old call device before refreshing its cue/output mapping.
        selected = self._bridge_device
        if (
            self._bridge
            and self._selected
            and selected
            and self.private(selected)
            and all(device_key(d) != device_key(selected) for d in devices)
        ):
            self._protect_bridge()
        self.refresh_bridge()
        self.default = self.resolve_default(devices, self.devices.defaultAudioOutput())
        if previous and not previous.isNull() and self.private(previous):
            if (
                not self.default
                or not self.private(self.default)
                or (
                    device_key(previous) != device_key(self.default)
                    and not any(device_key(d) == device_key(previous) for d in devices)
                )
            ):
                self.protect()

    def _protect_bridge(self):
        if self._bridge.protectOutput():
            self.client.feedback.emit("Headphones disconnected. Voice and microphone are off.")

    def ports(self, default, sinks):
        if not self.devices:
            return
        devices = self.devices.audioOutputs()
        classified = {}
        for name, (private, aliases) in sinks.items():
            if private is None:
                device = device_for_sink(name, sinks, devices)
                private = is_headset(device) if device else self.sinks.get(name, (False,))[0]
            classified[name] = (private, aliases)
        sinks = classified
        # A partial snapshot can still signal a real removal. Retain the last
        # confirmed default only while that same device is still present.
        if default not in sinks:
            default = self.sink if self.sink in sinks else ""
        old, self.sinks = self.sinks, sinks
        previous, self.sink = self.sink, default
        if self._bridge and self._selected:
            selected = self._selected
            if old.get(selected, (False,))[0] and not sinks.get(selected, (False,))[0]:
                self._protect_bridge()
            if selected not in sinks:
                self._selected = ""
                self.outputsChanged.emit()
        for name, (private, _) in old.items():
            if not private:
                continue
            lost = name not in sinks or not sinks[name][0]
            direct = self.routing.mumble
            if lost and direct.active and direct.selectedOutput:
                # Qt can remove the device before delivering audioOutputsChanged.
                if sink_for_device(direct._output, old) == name:
                    self.protect(direct.selectedOutput)
            if name == previous and (lost or not sinks.get(default, (False,))[0]):
                self.protect()
        if old != sinks or previous != default:
            if default:
                device = device_for_sink(default, sinks, devices)
                if device is not None:
                    self.default = device
            self.routing.mumble.refresh_outputs()
            # PipeWire can move a playing Pulse stream off an explicitly
            # selected device when that device used to be the default.
            self.refresh_bridge(reapply=bool(self._selected and previous != default))

    def protect(self, key=""):
        call = self.routing.call
        if key:
            affected = self.routing.mumble.protectOutput(key)
            media = False
        else:
            affected = (
                call.active and not (self._selected and call is self._bridge) and call.protectOutput()
            )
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
