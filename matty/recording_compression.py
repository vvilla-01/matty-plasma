"""Transcode local screen recordings with Fedora's software codecs, one file at a time."""

import json
import math
import os
import subprocess
import time
from pathlib import Path

from .outgoing import IMAGE_BRANDS
from .paste import MAX_BYTES

MIN_RECORDING = 1024 * 1024
ERROR = "Could not compress this recording safely. Try exporting a smaller WebM or MP4."
TOO_BIG = "This recording still exceeds 64 MiB. Trim it or export a smaller copy."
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


def _run(command, src, dest, cancelled, timeout, limit):
    if cancelled.is_set():
        raise ValueError("Cancelled")
    start = time.monotonic()
    src.seek(0)
    # No paths, shell, ambient credentials, FFREPORT, GPU or network protocols.
    with subprocess.Popen(
        command, stdin=src, stdout=dest, stderr=subprocess.DEVNULL, env={"LC_ALL": "C"}, close_fds=True
    ) as process:
        try:
            while process.poll() is None:
                if cancelled.wait(0.1) or time.monotonic() - start > timeout:
                    raise ValueError(ERROR)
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


def _encode(src, kind, video, bitrate, dest, cancelled):
    command = [
        "/usr/bin/ffmpeg",
        "-nostdin",
        "-v",
        "error",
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
        # Apply the phone rotation first. Bound both axes without enlarging small recordings.
        scale = (
            "scale=w='min(iw,if(gte(iw,ih),1920,1080))':h='min(ih,if(gte(iw,ih),1080,1920))':"
            "force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
        )
        num, den = map(int, video.get("avg_frame_rate", "0/0").split("/"))
        if den > 0 and num > 30 * den:
            scale = "fps=30," + scale
        command += [
            "-map",
            "0:V:0",
            "-vf",
            scale,
            "-fpsmax",
            "30",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libvpx-vp9",
            "-b:v",
            str(bitrate),
            "-crf",
            "30",
            "-deadline",
            "realtime",
            "-cpu-used",
            "5",
            "-tune-content",
            "screen",
            "-row-mt",
            "1",
            "-threads:v",
            "2",
        ]
    command += [
        "-map",
        "0:a?",
        "-sn",
        "-dn",
        "-map_metadata",
        "-1",
        "-map_metadata:s",
        "-1",
        "-map_chapters",
        "-1",
        "-c:a",
        "libopus",
        "-b:a",
        "112k",
        "-threads:a",
        "1",
        # Never accept a stream cut short by -fs. The guard lies beyond the acceptance limit.
        "-fs",
        str(MAX_BYTES + MIN_RECORDING),
        "-f",
        "webm" if video else "ogg",
        "fd:",
    ]
    return _run(command, src, dest, cancelled, 900, MAX_BYTES)


def compress_recording(name, src, cancelled):
    """Return a smaller complete recording, or None to use the ordinary sanitizer."""
    if cancelled.is_set():
        raise ValueError("Cancelled")
    size = os.fstat(src.fileno()).st_size
    if size < MIN_RECORDING:
        return None
    kind = container(os.pread(src.fileno(), 16, 0))
    if not kind:
        return None
    try:
        streams, duration = _probe(src, kind, cancelled)
        videos = [s for s in streams if s["codec_type"] == "video"]
        audio = [s for s in streams if s["codec_type"] == "audio"]
        bitrate = 0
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
            if not raw and size <= MAX_BYTES and size * 8 <= duration * floor:
                return None
            # Keep short clips at constant quality. For longer recordings leave room for
            # audio, variable bit rate peaks and container overhead under the upload cap.
            if duration > 60:
                bitrate = max(400000, int(MAX_BYTES * 8 * 0.88 / duration) - 128000 * len(audio))
        else:
            video = None
            if len(audio) != 1:
                return None
            raw = audio[0].get("codec_name", "").startswith(("pcm_", "flac", "alac"))
            if not raw and size <= MAX_BYTES:
                return None

        with memory_file() as out:
            fits = _encode(src, kind, video, bitrate, out, cancelled)
            if not fits and (raw or size > MAX_BYTES):
                raise ValueError(TOO_BIG)
            if size <= MAX_BYTES and (not fits or os.fstat(out.fileno()).st_size * 8 > size * 7):
                if raw:
                    raise ValueError(ERROR)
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
    except (OSError, KeyError, TypeError, ValueError) as exc:
        if str(exc) == TOO_BIG:
            raise
        raise ValueError(ERROR) from exc
