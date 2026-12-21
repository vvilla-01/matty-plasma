"""Transcode local screen recordings with Fedora's software codecs, one file at a time."""

import json
import math
import os
import re
import subprocess
import time
from pathlib import Path

from .outgoing import IMAGE_BRANDS
from .upload_limits import DEFAULT_TARGET, MAX_UPLOAD, MIB, size_text

MIN_RECORDING = MIB
ERROR = "Could not compress this recording safely. Try exporting a smaller WebM or MP4."


class RecordingTooLarge(ValueError):
    def __init__(self, limit):
        super().__init__(
            f"The recording could not fit the {size_text(limit)} upload limit. Trim it and retry."
        )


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


def _run(command, src, dest, cancelled, timeout, limit, report=None):
    if cancelled.is_set():
        raise ValueError("Cancelled")
    start = time.monotonic()
    src.seek(0)
    # No paths, shell, ambient credentials, FFREPORT, GPU or network protocols.
    with (
        memory_file() as stats,
        subprocess.Popen(
            command,
            stdin=src,
            stdout=dest,
            stderr=stats if report else subprocess.DEVNULL,
            env={"LC_ALL": "C"},
            close_fds=True,
        ) as process,
    ):
        offset = 0
        try:
            while process.poll() is None:
                if cancelled.wait(0.1) or time.monotonic() - start > timeout:
                    raise ValueError(ERROR)
                if report:
                    block = os.pread(stats.fileno(), 8192, offset)
                    if block:
                        offset += len(block)
                        times = re.findall(rb"^out_time_us=(\d{1,15})$", block, re.MULTILINE)
                        if times:
                            report(int(times[-1]) / 1_000_000)
                if os.fstat(dest.fileno()).st_size > limit:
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
    command = [
        "/usr/bin/ffprobe",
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
        if not _run(command, src, info, cancelled, 15, 65536):
            raise ValueError(ERROR)
        info.seek(0)
        metadata = json.loads(info.read())
    streams = metadata["streams"]
    duration = float(metadata["format"].get("duration", 0))
    if not math.isfinite(duration) or duration < 0:
        raise ValueError(ERROR)
    return streams, duration


def _encode(src, kind, video, bitrate, dest, cancelled, *, limit, audio_rate, retry, report):
    command = [
        "/usr/bin/ffmpeg",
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
    if video:
        command += ["-hwaccel", "none"]
    command += _input(kind)
    if video:
        # Apply the phone rotation first. Avoid upscaling or duplicating slow captures.
        long, short, fps = (1280, 720, 24) if retry else (1920, 1080, 30)
        scale = (
            f"scale=w='min(iw,if(gte(iw,ih),{long},{short}))':h='min(ih,if(gte(iw,ih),{short},{long}))':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
        )
        num, den = map(int, video.get("avg_frame_rate", "0/0").split("/"))
        if den > 0 and num > fps * den:
            scale = f"fps={fps}," + scale
        command += [
            "-map",
            "0:V:0",
            "-vf",
            scale,
            "-fpsmax",
            str(fps),
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libvpx-vp9",
            "-b:v",
            str(bitrate),
            "-deadline",
            "realtime",
            "-cpu-used",
            "5",
            "-tune-content",
            "screen",
            "-row-mt",
            "1",
            "-threads:v",
            "3",
        ]
        if retry and bitrate:
            # Switch from constrained quality to rate control after a real overshoot.
            command += ["-minrate", str(bitrate), "-maxrate", str(bitrate), "-bufsize", str(2 * bitrate)]
        else:
            command += ["-crf", "35" if retry else "30"]
    command += [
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
        "libopus",
        "-b:a",
        str(audio_rate),
        "-threads:a",
        "1",
        # -fs can return success on a partial file. Keep its threshold above our acceptance limit.
        "-fs",
        str(limit + MIB),
        "-f",
        "webm" if video else "ogg",
        "fd:",
    ]
    return _run(command, src, dest, cancelled, 900, limit, report)


def _rates(size, limit, duration, audio_count, retry):
    # Budget for all tracks and WebM overhead. A generous server limit must not
    # inflate a recording or prevent a large but already encoded capture shrinking.
    target = min(limit, DEFAULT_TARGET, size)
    if not duration:
        return 0, 64000 if retry else 112000
    total = int(8 * target * (0.73 if retry else 0.88) / duration)
    audio_rate = min(64000 if retry else 112000, max(24000, total // max(1, audio_count)))
    if not retry and duration <= 60 and size <= limit:
        return 0, audio_rate
    return max(120000, min(1600000 if retry else 3000000, total - audio_count * audio_rate)), audio_rate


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
            if not 0 < pixels <= 35_000_000 or max(video["width"], video["height"]) > 8192:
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

        for attempt in (1, 2):
            if cancelled.is_set():
                raise ValueError("Cancelled")
            retry = attempt == 2
            bitrate, audio_rate = _rates(size, limit, duration, len(audio), retry)
            last = -2

            def report(seconds):
                nonlocal last
                percent = min(99, int(seconds * 100 / duration)) if duration else -1
                if progress and percent > last:
                    last = percent
                    progress(attempt, percent)

            report(0)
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
                    retry=retry,
                    report=report if progress else None,
                )
                output_size = os.fstat(out.fileno()).st_size
                if not fits or output_size > limit:
                    if not raw and size <= limit:
                        return None
                    continue
                if size <= limit and output_size * 8 > size * 7:
                    if raw:
                        continue
                    return None
                result, length = _probe(out, "matroska" if videos else "ogg", cancelled)
                codecs = [s.get("codec_name") for s in result]
                if (
                    length <= 0
                    or (duration and abs(duration - length) > 0.25)
                    or codecs != ["vp9"] * len(videos) + ["opus"] * len(audio)
                ):
                    raise ValueError(ERROR)
                out.seek(0)
                suffix, mime = (".webm", "video/webm") if videos else (".ogg", "audio/ogg")
                return Path(name).stem + suffix, mime, out.read()
        raise RecordingTooLarge(limit)
    except RecordingTooLarge:
        raise
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(ERROR) from exc
