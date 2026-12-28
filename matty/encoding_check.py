"""One local, offline upload preparation through the normal confined encoder."""

import sys
import time
from threading import Event

from .files import desktop_files
from .paste import Attachment
from .recording_compression import software_h264
from .selinux_smoke import _check_domain
from .upload_limits import MIB, size_text
from .upload_preparation import prepare_upload

NO_ENCODER = "No software H.264 encoder works here, so videos become VP9. Installing openh264 changes that."


def check_encoding(filename):
    # No application, wallet, network transport, persistent output or playback.
    # Require the production domain even if invoked from a source checkout.
    try:
        _check_domain()
        file = desktop_files.argument(filename)
        original = file.identity()
        if not original[2]:
            raise ValueError
    except (OSError, ValueError, RuntimeError) as exc:
        print(
            str(exc) if isinstance(exc, RuntimeError) else "Choose a regular recording.",
            file=sys.stderr,
        )
        return 1

    attempts = []

    def report(attempt, percent):
        if not attempts or attempts[-1] != attempt:
            attempts.append(attempt)
            print(
                ("Trying VA-API H.264", "Trying software compression", "Retrying at reduced size")[attempt],
                flush=True,
            )

    started = time.monotonic()
    try:
        _, mime, result = prepare_upload(
            file.name, Attachment(file.name, file, original), Event(), progress=report
        )
        elapsed = time.monotonic() - started
        if original != file.identity():
            raise ValueError
        size = len(result)
        del result
        _check_domain()
    except (OSError, ValueError, RuntimeError):
        print("Recording check failed. Verify the file, codecs and SELinux audit log.", file=sys.stderr)
        return 1

    print(
        f"{size_text(original[2])} to {size / MIB:.2f} MiB in {elapsed:.2f} s ({mime}). Output discarded. No upload."
    )
    # Software writes H.264 in MP4 as well, but only the VA-API encoder does it on
    # attempt 0. A failed driver, software, or a metadata-only remux must never count as a pass.
    if attempts == [0] and mime == "video/mp4":
        print("PASS GPU encoding with h264_vaapi under matty_plasma_t")
        return 0
    if not attempts or mime.startswith("audio/"):
        print("No GPU test. Choose a large, high-bitrate SDR screen recording.")
        return 2
    # What came out does not say which encoder works: the file may have been kept as it was.
    encoder = software_h264(Event())
    print("No GPU result.", f"In software, H.264 works with {encoder}." if encoder else NO_ENCODER)
    return 2
