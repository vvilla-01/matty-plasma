"""Compress recordings to H.264 in MP4, on an available VA-API encoder or in software.

Where no H.264 encoder works, a video becomes VP9 in WebM. Sound alone is Opus.
A file can come from anywhere before it is attached here. FFmpeg reads it in a
helper process, which gets two open files and cannot reach anything else.
"""

import json
import math
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .decoder import helper, start
from .outgoing import IMAGE_BRANDS
from .upload_acceleration import render_nodes
from .upload_limits import DEFAULT_TARGET, MAX_UPLOAD, MIB, size_text

MIN_RECORDING = MIB
ERROR = "Could not compress this recording safely. Try exporting a smaller MP4 or WebM."


class RecordingTooLarge(ValueError):
    def __init__(self, limit):
        super().__init__(
            f"The recording could not fit the {size_text(limit)} upload limit. Trim it and retry."
        )


class TookTooLong(ValueError):
    """The encoder worked, but would not have been done in time."""

    def __init__(self):
        super().__init__(ERROR)


@dataclass(frozen=True)
class Format:
    """A container and the codecs that go into it, by FFmpeg's names."""

    muxer: str
    demuxer: str
    suffix: str
    mime: str
    sound: tuple  # The encoder, and the codec that ffprobe has to find again.
    video: str = ""


MP4 = Format("mp4", "mov", ".mp4", "video/mp4", ("aac", "aac"), "h264")
WEBM = Format("webm", "matroska", ".webm", "video/webm", ("libopus", "opus"), "vp9")
OGG = Format("ogg", "ogg", ".ogg", "audio/ogg", ("libopus", "opus"))


@dataclass(frozen=True)
class Attempt:
    """One way to compress a recording. The step is what the attachment tile shows."""

    step: int  # 0 on the GPU, 1 in software, 2 in software with a smaller picture.
    form: Format
    encoder: str = ""
    device: tuple | None = None

    @property
    def retry(self):
        return self.step == 2


RAW = {"rawvideo", "ffv1", "huffyuv", "utvideo", "qtrle", "png", "prores", "mjpeg", "zmbv", "tscc"}


def container(header):
    # Never auto-detect a demuxer. Playlists, URLs and filename extensions are not inputs.
    if header[4:8] == b"ftyp" and header[8:12] not in IMAGE_BRANDS:
        return "mov"
    if header.startswith(b"\x1aE\xdf\xa3"):
        return "matroska"
    if header.startswith((b"RIFF", b"RF64")):
        return {b"AVI ": "avi", b"WAVE": "wav"}.get(header[8:12])
    if header.startswith(b"fLaC"):
        return "flac"
    if header.startswith(b"OggS"):
        return "ogg"


def memory_file():
    return os.fdopen(os.memfd_create("matty-media"), "w+b", buffering=0)


def _run(program, args, src, dest, cancelled, timeout, limit, report=None, device=None):
    """Run ffmpeg or ffprobe from one open file to another. False if the result is too large."""
    if cancelled.is_set():
        raise ValueError("Cancelled")
    begun = time.monotonic()
    src.seek(0)
    # No source paths, shell, inherited credentials or network protocols.
    if device:
        command, env = helper("matty-plasma-encode", "decode_worker")
        command += ["encode", *device, *args]
    else:
        command, env = helper("matty-plasma-media", "decode_worker")
        command += ["attachment", program, *args]
    with (
        memory_file() as stats,
        start(
            command,
            stdin=src,
            stdout=dest,
            stderr=stats if report else subprocess.DEVNULL,
            env=env,
            cwd="/",
            close_fds=True,
        ) as process,
    ):
        offset = 0
        previous_size = 0
        last_output = begun
        try:
            while process.poll() is None:
                if cancelled.wait(0.1):
                    raise ValueError(ERROR)
                if time.monotonic() - begun > timeout:
                    raise TookTooLong
                if report:
                    block = os.pread(stats.fileno(), 8192, offset)
                    if block:
                        offset += len(block)
                        times = re.findall(rb"^out_time_us=(\d{1,15})$", block, re.MULTILINE)
                        if times:
                            report(int(times[-1]) / 1_000_000)
                size = os.fstat(dest.fileno()).st_size
                if size != previous_size:
                    previous_size, last_output = size, time.monotonic()
                elif device and time.monotonic() - last_output > 20:
                    raise ValueError(ERROR)
                if size > limit:
                    return False
            if process.returncode:
                raise ValueError(ERROR)
            return os.fstat(dest.fileno()).st_size <= limit
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(1)
                except subprocess.TimeoutExpired:
                    process.kill()


def _input(kind):
    return ["-protocol_whitelist", "fd", "-f", kind, "-i", "fd:"]


def _probe(src, kind, cancelled):
    fields = (
        "stream=codec_type,codec_name,width,height,channels,color_transfer,pix_fmt,avg_frame_rate:"
        "stream_disposition=attached_pic:stream_tags=alpha_mode:format=duration"
    )
    args = [
        "-v",
        "error",
        "-max_alloc",
        "134217728",
        "-show_entries",
        fields,
        "-of",
        "json",
        *_input(kind),
    ]
    with memory_file() as info:
        if not _run("ffprobe", args, src, info, cancelled, 15, 65536):
            raise ValueError(ERROR)
        info.seek(0)
        metadata = json.loads(info.read())
    streams = metadata["streams"]
    if not isinstance(streams, list) or not all(isinstance(s, dict) for s in streams):
        raise ValueError(ERROR)
    duration = float(metadata["format"].get("duration", 0))
    if not math.isfinite(duration) or duration < 0:
        raise ValueError(ERROR)
    return streams, duration


def _test_h264(cancelled):
    """The first software H.264 encoder that really encodes. Being listed proves nothing.

    Fedora ships a stand-in for libopenh264, which fails until the real library
    from Cisco's repository takes its place.
    """
    for encoder in ("libx264", "libopenh264"):
        with memory_file() as src, memory_file() as out:
            src.write(bytes(128 * 128 * 3 // 2 * 2))
            args = ["-nostdin", "-v", "quiet", "-protocol_whitelist", "fd"]
            args += ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-video_size", "128x128", "-i", "fd:"]
            args += ["-c:v", encoder, "-b:v", "400000", "-f", "h264", "fd:"]
            try:
                if _run("ffmpeg", args, src, out, cancelled, 15, MIB) and os.fstat(out.fileno()).st_size:
                    return encoder
            except (OSError, ValueError):
                if cancelled.is_set():
                    raise
    return ""


_software_encoder = None


def software_h264(cancelled):
    """Asked once, for the first video that the GPU doesn't take."""
    global _software_encoder
    if _software_encoder is None:
        _software_encoder = _test_h264(cancelled)
    return _software_encoder


def _attempts(video, device, failed, cancelled):
    """The ways to try, best first. An encoder in failed is not tried a second time."""
    if not video:
        yield Attempt(1, OGG)
        yield Attempt(2, OGG)
        return
    if device:
        yield Attempt(0, MP4, "h264_vaapi", device)
    encoder = software_h264(cancelled)
    if encoder:
        yield Attempt(1, MP4, encoder)
        if encoder not in failed:
            yield Attempt(2, MP4, encoder)
    if not encoder or encoder in failed:
        yield Attempt(1, WEBM, "libvpx-vp9")
    # Also the last chance for a video that H.264 could not bring below the upload limit.
    yield Attempt(2, WEBM, "libvpx-vp9")


def _h264(encoder, bitrate, scale, retry):
    # Phones and other clients play this without reordering frames.
    # Where the size decides, a short clip must not spend a long buffer on top of its rate.
    # x264 below aims at a quality, so for a busy video its peak is what it spends all the time.
    peak = bitrate if retry or encoder == "libx264" else bitrate * 6 // 5
    buffer = bitrate if retry else 2 * bitrate
    caps = ["-c:v", encoder, "-b:v", str(bitrate), "-maxrate", str(peak)]
    caps += ["-bufsize", str(buffer), "-g", "60"]
    if encoder == "h264_vaapi":
        return ["-vf", scale + ",format=nv12,hwupload", *caps, "-bf", "0", "-sei", "0"]
    args = ["-vf", scale, "-pix_fmt", "yuv420p", *caps, "-profile:v", "high", "-threads:v", "3"]
    if encoder == "libopenh264":
        # Its own default aims at a quality and ignores the rate. It can also exceed this one twofold
        # on a busy screen, unless it may leave out frames. Allow that only where the size decides.
        return [*args, "-rc_mode", "bitrate", "-allow_skip_frames", "1" if retry else "0"]
    # x264 needs no more than this quality takes. It also writes its settings and any captions as SEI.
    return [*args, "-preset", "veryfast", "-crf", "23", "-bf", "0", "-bsf:v", "filter_units=remove_types=6"]


def _vp9(encoder, bitrate, scale, retry):
    args = ["-vf", scale, "-pix_fmt", "yuv420p", "-c:v", encoder, "-b:v", str(bitrate)]
    args += ["-deadline", "realtime", "-cpu-used", "5", "-tune-content", "screen"]
    args += ["-row-mt", "1", "-threads:v", "3"]
    if retry and bitrate:
        rate = str(bitrate)
        return [*args, "-minrate", rate, "-maxrate", rate, "-bufsize", str(2 * bitrate)]
    return [*args, "-crf", "35" if retry else "30"]


def _encode(src, kind, video, bitrate, dest, cancelled, *, limit, audio_rate, attempt, report):
    args = [
        "-nostdin",
        "-v",
        "quiet",
        "-nostats",
        "-progress",
        "pipe:2",
        "-xerror",
        "-max_alloc",
        "134217728",
        "-filter_threads",
        "1",
        "-threads",
        "2",
    ]
    if attempt.device:
        args += ["-vaapi_device", attempt.device[0]]
    if video:
        # Keep decoding, rotation and scaling identical across all paths.
        args += ["-hwaccel", "none"]
    args += _input(kind)
    if video:
        # Apply the phone rotation first. Avoid upscaling or duplicating slow captures.
        long, short, fps = (1280, 720, 24) if attempt.retry else (1920, 1080, 30)
        scale = (
            f"scale=w='min(iw,if(gte(iw,ih),{long},{short}))':h='min(ih,if(gte(iw,ih),{short},{long}))':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
        )
        num, den = map(int, video.get("avg_frame_rate", "0/0").split("/"))
        if den > 0 and num > fps * den:
            scale = f"fps={fps}," + scale
        args += ["-map", "0:V:0", "-fpsmax", str(fps)]
        if attempt.form is MP4:
            args += _h264(attempt.encoder, bitrate, scale, attempt.retry)
        else:
            args += _vp9(attempt.encoder, bitrate, scale, attempt.retry)
    args += [
        "-map",
        "0:a?",
        "-sn",
        "-dn",
        "-map_metadata",
        "-1",
        "-map_metadata:s",
        "-1",
        "-bitexact",
        "-map_chapters",
        "-1",
        "-c:a",
        attempt.form.sound[0],
        "-b:a",
        str(audio_rate),
        "-threads:a",
        "1",
        # -fs can return success on a partial file. Keep its threshold above our acceptance limit.
        "-fs",
        str(limit + MIB),
        "-f",
        attempt.form.muxer,
        "fd:",
    ]
    return _run("ffmpeg", args, src, dest, cancelled, 900, limit, report, attempt.device)


def _rates(size, limit, duration, audio_count, retry):
    # Budget for all tracks and the container's overhead. A generous server limit must not
    # inflate a recording or prevent a large but already encoded capture shrinking.
    target = min(limit, DEFAULT_TARGET, size)
    if not duration:
        return 0, 64000 if retry else 112000
    total = int(8 * target * (0.73 if retry else 0.88) / duration)
    audio_rate = min(64000 if retry else 112000, max(24000, total // max(1, audio_count)))
    if not retry and duration <= 60 and size <= limit:
        return 0, audio_rate
    return max(120000, min(1600000 if retry else 3000000, total - audio_count * audio_rate)), audio_rate


def _h264_rates(size, limit, duration, audio_count, retry, pixels):
    """H.264 encoders here need a rate, also where VP9 only aims at a quality. 0 if it would look poor."""
    bitrate, audio_rate = _rates(size, limit, duration, audio_count, retry)
    if retry:
        # Always below the first attempt, which has at least 400 kbit/s and two bits per pixel.
        return min(bitrate or 1600000, max(300000, min(pixels, 1280 * 720) * 3 // 2)), audio_rate
    # Reserve headroom for rate-control variation and all audio tracks.
    bitrate = max(600000, min(5000000, pixels * 2))
    if duration:
        budget = int(8 * min(limit * 0.84, DEFAULT_TARGET * 0.84, size * 0.64) / duration)
        bitrate = min(bitrate, budget - audio_rate * audio_count)
    return bitrate if bitrate >= 400000 else 0, audio_rate


def compress_recording(name, src, cancelled, limit=MAX_UPLOAD, progress=None):
    """Return a smaller complete recording, or None to use the ordinary sanitizer."""
    if cancelled.is_set():
        raise ValueError("Cancelled")
    size = os.fstat(src.fileno()).st_size
    if size < MIN_RECORDING and size <= limit:
        return None
    kind = container(os.pread(src.fileno(), 16, 0))
    if not kind:
        return None
    try:
        streams, duration = _probe(src, kind, cancelled)
        videos = [s for s in streams if s["codec_type"] == "video"]
        audio = [s for s in streams if s["codec_type"] == "audio"]
        # Editing projects, captions, HDR and alpha need a different export workflow.
        if (
            len(videos) > 1
            or len(audio) > 4
            or any(s["codec_type"] == "subtitle" for s in streams)
            or any(s.get("channels", 0) not in (1, 2) for s in audio)
        ):
            return None
        if videos:
            video = videos[0]
            if any(not 0 < video[key] <= 8192 for key in ("width", "height")):
                raise ValueError(ERROR)
            pixels = video["width"] * video["height"]
            if (
                video["disposition"].get("attached_pic")
                or video.get("color_transfer") in ("smpte2084", "arib-std-b67")
                or any(k.lower() == "alpha_mode" and v == "1" for k, v in video.get("tags", {}).items())
                or video.get("pix_fmt", "").startswith(
                    ("yuva", "rgba", "bgra", "argb", "abgr", "gbrap", "ya", "ayuv")
                )
            ):
                return None
            if pixels > 35_000_000:
                raise ValueError(ERROR)
            raw = video.get("codec_name") in RAW
            # Leave already efficient streams alone. Resolution matters more than file size alone.
            floor = max(768000, min(5000000, pixels * 2.5)) + len(audio) * 112000
            if not raw and size <= min(limit, 32 * MIB) and size * 8 <= duration * floor:
                return None
        else:
            video = None
            if len(audio) != 1:
                return None
            raw = audio[0].get("codec_name", "").startswith(("pcm_", "flac", "alac"))
            if not raw and size <= limit:
                return None

        # GPU initialization costs more than it saves on small clips. Try one
        # available render node, then software at both quality levels.
        device = next(render_nodes(), None) if video and (pixels >= 1280 * 720 or size >= 8 * MIB) else None
        failed = set()
        for attempt in _attempts(video, device, failed, cancelled):
            if cancelled.is_set():
                raise ValueError("Cancelled")
            if attempt.retry and not raw and size <= limit:
                # It fits as it is. A smaller picture is only for what could not be sent otherwise.
                return None
            form = attempt.form
            budget = size, limit, duration, len(audio), attempt.retry
            if form is MP4:
                bitrate, audio_rate = _h264_rates(*budget, pixels)
                if not bitrate:
                    continue
            else:
                bitrate, audio_rate = _rates(*budget)
            last = -2

            def report(seconds):
                nonlocal last
                percent = min(99, int(seconds * 100 / duration)) if duration else -1
                if progress and percent > last:
                    last = percent
                    progress(attempt.step, percent)

            report(0)
            try:
                # Each attempt has its own output. Never reuse data left by a failed driver.
                with memory_file() as out:
                    fits = _encode(
                        src,
                        kind,
                        video,
                        bitrate,
                        out,
                        cancelled,
                        limit=limit,
                        audio_rate=audio_rate,
                        attempt=attempt,
                        report=report if progress else None,
                    )
                    size_out = os.fstat(out.fileno()).st_size
                    if not fits or not 0 < size_out <= limit or (size <= limit and size_out * 8 > size * 7):
                        if attempt.device or raw or size > limit:
                            continue
                        return None
                    codecs = [form.video] * bool(video) + [form.sound[1]] * len(audio)
                    result, length = _probe(out, form.demuxer, cancelled)
                    if (
                        cancelled.is_set()
                        or length <= 0
                        or (duration and abs(duration - length) > 0.25)
                        or [s.get("codec_name") for s in result] != codecs
                    ):
                        raise ValueError(ERROR)
                    out.seek(0)
                    return Path(name).stem + form.suffix, form.mime, out.read()
            except (OSError, ValueError, TypeError, KeyError) as exc:
                # Something else can still take over from an H.264 encoder that fails. After one
                # that is only too slow, that is the software for the GPU. VP9 is slower still.
                late = isinstance(exc, TookTooLong) and not attempt.device
                if form is not MP4 or late or cancelled.is_set():
                    raise
                failed.add(attempt.encoder)
        raise RecordingTooLarge(limit)
    except RecordingTooLarge:
        raise
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(ERROR) from exc
