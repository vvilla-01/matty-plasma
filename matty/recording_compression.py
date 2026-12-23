"""Compress recordings on an available VA-API encoder or in software.

A file can come from anywhere before it is attached here. FFmpeg reads it in a
helper process, which gets two open files and cannot reach anything else.
"""

import json
import math
import os
import re
import subprocess
import time
from pathlib import Path

from .decoder import helper, start
from .outgoing import IMAGE_BRANDS
from .upload_acceleration import render_nodes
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
                if cancelled.wait(0.1) or time.monotonic() - begun > timeout:
                    raise ValueError(ERROR)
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


def _encode(src, kind, video, bitrate, dest, cancelled, *, limit, audio_rate, retry, report, device=None):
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
    if device:
        args += ["-vaapi_device", device[0]]
    if video:
        # Keep decoding, rotation and scaling identical across both paths.
        args += ["-hwaccel", "none"]
    args += _input(kind)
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
        args += ["-map", "0:V:0", "-fpsmax", str(fps)]
        if device:
            args += [
                "-vf",
                scale + ",format=nv12,hwupload",
                "-c:v",
                "h264_vaapi",
                "-b:v",
                str(bitrate),
                "-maxrate",
                str(bitrate * 6 // 5),
                "-bufsize",
                str(2 * bitrate),
                "-g",
                "60",
                "-bf",
                "0",
                "-sei",
                "0",
            ]
        else:
            args += [
                "-vf",
                scale,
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
                args += [
                    "-minrate",
                    str(bitrate),
                    "-maxrate",
                    str(bitrate),
                    "-bufsize",
                    str(2 * bitrate),
                ]
            else:
                args += ["-crf", "35" if retry else "30"]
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
        "aac" if device else "libopus",
        "-b:a",
        str(audio_rate),
        "-threads:a",
        "1",
        # -fs can return success on a partial file. Keep its threshold above our acceptance limit.
        "-fs",
        str(limit + MIB),
        "-f",
        "mp4" if device else "webm" if video else "ogg",
        "fd:",
    ]
    return _run("ffmpeg", args, src, dest, cancelled, 900, limit, report, device)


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
        # available render node, then both existing software quality levels.
        device = next(render_nodes(), None) if video and (pixels >= 1280 * 720 or size >= 8 * MIB) else None
        for attempt in (0, 1, 2) if device else (1, 2):
            if cancelled.is_set():
                raise ValueError("Cancelled")
            gpu = attempt == 0
            retry = attempt == 2
            bitrate, audio_rate = _rates(size, limit, duration, len(audio), retry)
            if gpu:
                # Reserve headroom for rate-control variation and all audio tracks.
                bitrate = max(600000, min(5000000, pixels * 2))
                if duration:
                    budget = int(8 * min(limit * 0.84, DEFAULT_TARGET * 0.84, size * 0.64) / duration)
                    bitrate = min(bitrate, budget - audio_rate * len(audio))
                    if bitrate < 400000:
                        continue
            last = -2

            def report(seconds):
                nonlocal last
                percent = min(99, int(seconds * 100 / duration)) if duration else -1
                if progress and percent > last:
                    last = percent
                    progress(attempt, percent)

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
                        retry=retry,
                        report=report if progress else None,
                        device=device if gpu else None,
                    )
                    size_out = os.fstat(out.fileno()).st_size
                    if not fits or not 0 < size_out <= limit or (size <= limit and size_out * 8 > size * 7):
                        if gpu or raw or size > limit:
                            continue
                        return None
                    if gpu:
                        demux, codecs, suffix, mime = (
                            "mov",
                            ["h264"] + ["aac"] * len(audio),
                            ".mp4",
                            "video/mp4",
                        )
                    elif video:
                        demux, codecs, suffix, mime = (
                            "matroska",
                            ["vp9"] + ["opus"] * len(audio),
                            ".webm",
                            "video/webm",
                        )
                    else:
                        demux, codecs, suffix, mime = "ogg", ["opus"], ".ogg", "audio/ogg"
                    result, length = _probe(out, demux, cancelled)
                    if (
                        cancelled.is_set()
                        or length <= 0
                        or (duration and abs(duration - length) > 0.25)
                        or [s.get("codec_name") for s in result] != codecs
                    ):
                        raise ValueError(ERROR)
                    out.seek(0)
                    return Path(name).stem + suffix, mime, out.read()
            except (OSError, ValueError, TypeError, KeyError):
                if not gpu or cancelled.is_set():
                    raise
        raise RecordingTooLarge(limit)
    except RecordingTooLarge:
        raise
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(ERROR) from exc
