"""Prepare the bytes for one outgoing attachment without using the UI or network."""

from .image_compression import compress_image
from .outgoing import sanitize
from .paste import MAX_BYTES, Attachment, checked_file, input_limit, read_snapshot
from .recording_compression import MIN_RECORDING, compress_recording, container, memory_file


def prepare_upload(name, source, cancelled):
    if cancelled.is_set():
        raise ValueError("Cancelled")
    if isinstance(source, Attachment):
        with checked_file(source.path, source.expected, input_limit(source.path)) as src:
            converted = compress_recording(name, src, cancelled)
            if converted:
                return converted
            data = read_snapshot(src)
    else:
        data = source
        if len(data) >= MIN_RECORDING and container(data[:16]):
            with memory_file() as src:
                src.write(data)
                converted = compress_recording(name, src, cancelled)
                if converted:
                    return converted
    prepared = compress_image(*sanitize(name, data))
    if len(prepared[2]) > MAX_BYTES:
        raise ValueError("This file is larger than 64 MiB after compression.")
    return prepared
