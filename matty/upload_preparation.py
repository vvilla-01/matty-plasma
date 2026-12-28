"""Prepare the bytes for one outgoing attachment without using the UI or network."""

import os

from .image_compression import compress_image
from .local_files import input_limit, read_all
from .media_privacy import UNSAFE, clean_recording, private_name, recording_type
from .outgoing import clean_avif, sanitize
from .paste import Attachment
from .recording_compression import compress_recording, memory_file
from .upload_limits import MAX_UPLOAD, over_limit


def _recording(name, src, cancelled, limit, progress):
    kind = recording_type(os.pread(src.fileno(), 16, 0))
    if not kind:
        return None
    converted = compress_recording(name, src, cancelled, limit=limit, progress=progress)
    if converted:
        return converted
    mime, data = clean_recording(src, kind, cancelled, limit)
    return name, mime, data


def _known_picture(mime, data):
    """Whether these are the bytes of a picture that has been through the cleaning above."""
    if mime == "image/avif":
        # Only Matty's own encoder leaves one here. One that a person picks has been decoded and drawn again.
        return clean_avif(data) == data
    return data.startswith((b"\xff\xd8", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a")) or (
        data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    )


def prepare_upload(name, source, cancelled, limit=MAX_UPLOAD, progress=None, compared=None, webp=True):
    """Whether photos may become WebP is up to the server. compared belongs to its AVIF test. See encode_photo."""
    if cancelled.is_set():
        raise ValueError("Cancelled")
    prepared = None
    if isinstance(source, Attachment):
        with source.file.reader(source.expected, input_limit(source.name)) as src:
            prepared = _recording(name, src, cancelled, limit, progress)
            if not prepared:
                data = read_all(src, MAX_UPLOAD)
    else:
        data = source
        if recording_type(data[:16]):
            with memory_file() as src:
                src.write(data)
                prepared = _recording(name, src, cancelled, limit, progress)
    if not prepared:
        name, mime, data = compress_image(
            *sanitize(name, data, compared, webp), photos=webp, compared=compared
        )
        # Never pass unchecked media through based only on the claimed name.
        if mime.startswith(("audio/", "video/")) or (
            mime.startswith("image/") and not _known_picture(mime, data)
        ):
            raise ValueError(UNSAFE)
    else:
        name, mime, data = prepared
    if len(data) > limit:
        raise ValueError(over_limit(limit))
    return private_name(name, mime), mime, data
