"""Private upload names and metadata removal for recordings that need no lossy conversion."""

import secrets

from .recording_compression import _input, _probe, _run, container, memory_file
from .upload_limits import MIB, over_limit

UNSAFE = "Matty couldn't remove metadata from this media format. Export it in a supported format first."
EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/avif": "avif",
    "image/gif": "gif",
    "video/mp4": "mp4",
    "audio/mp4": "m4a",
    "video/quicktime": "mov",
    "video/webm": "webm",
    "audio/webm": "webm",
    "video/x-matroska": "mkv",
    "audio/x-matroska": "mka",
    "video/x-msvideo": "avi",
    "audio/mpeg": "mp3",
    "audio/flac": "flac",
    "audio/wav": "wav",
    "audio/ogg": "ogg",
    "video/ogg": "ogv",
    "audio/aac": "aac",
    "audio/aiff": "aiff",
}


def private_name(name, mime):
    if not mime.startswith(("audio/", "video/", "image/")):
        return name
    suffix = EXTENSIONS.get(mime)
    if not suffix:
        raise ValueError(UNSAFE)
    # Match Matty Android MediaNames.kt. Never reuse the multipart boundary.
    return secrets.token_hex(16) + "." + suffix


def recording_type(header):
    kind = container(header)
    if kind:
        return kind
    if header.startswith(b"FORM") and header[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 255 and header[1] & 0xE6 == 0xE2):
        return "mp3"
    if len(header) >= 2 and header[0] == 255 and header[1] & 0xF6 == 0xF0:
        return "aac"


def _output(kind, video, audio):
    if kind == "matroska":
        webm = all(c in ("vp8", "vp9", "av1") for c in video) and all(
            c in ("opus", "vorbis") for c in audio
        )
        if webm:
            return "webm", "video/webm" if video else "audio/webm"
        return "matroska", "video/x-matroska" if video else "audio/x-matroska"
    return {
        "mov": ("mp4", "video/mp4" if video else "audio/mp4"),
        "avi": ("avi", "video/x-msvideo"),
        "wav": ("wav", "audio/wav"),
        "ogg": ("ogg", "video/ogg" if video else "audio/ogg"),
        "mp3": ("mp3", "audio/mpeg"),
        "aac": ("adts", "audio/aac"),
        "flac": ("flac", "audio/flac"),
        "aiff": ("aiff", "audio/aiff"),
    }[kind]


def clean_recording(src, kind, cancelled, limit):
    """Remux the selected A/V tracks only. Discard cover art, tags, attachments and timed GPS tracks."""
    try:
        streams, duration = _probe(src, kind, cancelled)
        video = [
            s["codec_name"]
            for s in streams
            if s["codec_type"] == "video" and not s["disposition"].get("attached_pic")
        ]
        audio = [s["codec_name"] for s in streams if s["codec_type"] == "audio"]
        if not (video or audio) or any(s["codec_type"] == "subtitle" for s in streams):
            raise ValueError(UNSAFE)
        mux, mime = _output(kind, video, audio)
        cmd = [
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-max_alloc",
            "134217728",
            *_input(kind),
            "-map",
            "0:V?",
            "-map",
            "0:a?",
            "-c",
            "copy",
            "-map_metadata",
            "-1",
            "-map_metadata:s",
            "-1",
            "-map_chapters",
            "-1",
            "-bitexact",
        ]
        # Stream copy can otherwise keep private supplemental user data inside
        # H.264 and HEVC packets even after all container tags have been removed.
        for index, codec in enumerate(video):
            units = {"h264": "6", "hevc": "39|40"}.get(codec)
            if units:
                cmd += [f"-bsf:v:{index}", f"filter_units=remove_types={units}"]
        if kind == "mp3":
            cmd += ["-id3v2_version", "0", "-write_id3v1", "0"]
        with memory_file() as out:
            args = [*cmd, "-fs", str(limit + MIB), "-f", mux, "fd:"]
            ok = _run("ffmpeg", args, src, out, cancelled, 90, limit)
            if ok:
                result, seconds = _probe(out, kind, cancelled)
                if [s.get("codec_name") for s in result] != video + audio or (
                    duration and abs(duration - seconds) > 0.25
                ):
                    raise ValueError(UNSAFE)
                out.seek(0)
                return mime, out.read()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError(UNSAFE) from exc
    raise ValueError(over_limit(limit))
