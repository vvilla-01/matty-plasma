"""One local, offline upload preparation through the normal confined encoder."""

import sys
import time
from pathlib import Path
from threading import Event

from .paste import Attachment, local_path, snapshot
from .selinux_smoke import _check_domain
from .upload_limits import MIB, size_text
from .upload_preparation import prepare_upload


def check_encoding(filename):
    # No application, wallet, network transport, persistent output or playback.
    # Require the production domain even if invoked from a source checkout.
    try:
        _check_domain()
        path = local_path(str(Path(filename).absolute()))
        if not path.is_relative_to(Path.home()):
            raise ValueError
        original = snapshot(path)
        if not original[2]:
            raise ValueError
    except (OSError, ValueError, RuntimeError) as exc:
        print(
            str(exc)
            if isinstance(exc, RuntimeError)
            else "Choose a regular recording in your home folder.",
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
            path.name, Attachment(path.name, path, original), Event(), progress=report
        )
        elapsed = time.monotonic() - started
        if original != snapshot(path):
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
    # Only the VA-API encoder returns a validated MP4 on attempt 0. A failed
    # driver, software retry, or metadata-only remux must never count as a pass.
    if attempts == [0] and mime == "video/mp4":
        print("PASS GPU encoding with h264_vaapi under matty_plasma_t")
        return 0
    if not attempts:
        print("No GPU test. Choose a large, high-bitrate SDR screen recording.")
    else:
        print("No GPU result. Matty used the software path.")
    return 2
