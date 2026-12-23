"""Answers in place of the person and the files helper. test_files covers the real helper."""

import os
from pathlib import Path
from unittest.mock import patch

from matty.files import desktop_files
from matty.local_files import local_path, open_chosen


class Saved:
    """A file that appears at its place only when it is complete."""

    def __init__(self, path):
        self.path, self.name = Path(path), Path(path).name
        self.data, self.cancelled = b"", False

    def write(self, data):
        self.data += data

    def commit(self, done):
        with open(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as target:
            target.write(self.data)
        done("")

    def cancel(self):
        self.cancelled = True


class Chosen:
    """paths are opened, target is saved to. None closes the dialog without a choice."""

    def __init__(self, test):
        self.paths, self.target, self.downloads = [], None, None
        self.asked, self.saves, self.styles = [], [], []
        test.enterContext(
            patch.multiple(
                desktop_files,
                argument=lambda path: open_chosen(Path(path)),
                choose=self.choose,
                received=self.received,
                save=self.save,
                keep=self.keep,
                pick=self.pick,
            )
        )

    def choose(self, kind, done, folder=""):
        self.asked.append((kind, folder))
        done([open_chosen(Path(path)) for path in self.paths], "")

    def received(self, key, dropped=False):
        self.asked.append(("received", key))
        if not dropped:
            return [open_chosen(local_path(str(path), clipboard=True)) for path in self.paths], ""
        from matty.files_worker import opened

        answer = opened([Path(path) for path in self.paths])
        return answer["opened"], answer["problem"]

    def _save(self, path):
        self.saves.append(Saved(path))
        return self.saves[-1]

    def save(self, kind, name, done):
        self.asked.append((kind, name))
        done(self._save(self.target) if self.target else None, "")

    def keep(self, name):
        if self.downloads is None:
            raise ValueError("Not a TV")
        return self._save(self.downloads / name)

    def pick(self, style, taken, done):
        self.asked.append(("pick", taken))
        self.styles.append(style)
        done([open_chosen(Path(path)) for path in self.paths], not self.paths, "")
