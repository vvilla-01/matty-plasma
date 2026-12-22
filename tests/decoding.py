"""Helpers for tests that wait for the separate picture process."""

import time

from PySide6.QtTest import QTest


def settle(media, timeout=8):
    """Wait until every registered picture has been decoded or given up on."""
    until = time.monotonic() + timeout
    QTest.qWait(0)
    while media.previews and (media.previews.loading or media.previews.sources):
        if time.monotonic() > until:
            raise AssertionError("The picture process did not answer")
        QTest.qWait(5)
    QTest.qWait(0)
