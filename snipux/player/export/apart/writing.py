"""The other process: it writes one file, says how far it is, and ends."""

from __future__ import annotations

import json
import sys

from PySide6.QtGui import QGuiApplication

from ....i18n import set_language
from .job import Job


def run() -> int:
    job = Job.unpacked(sys.stdin.buffer.read())
    set_language(job.language)
    app = QGuiApplication(sys.argv[:1])
    exporter = job.exporter(app)
    # Held here: Qt keeps no hold on whose method it calls.
    progress = _Progress()
    exporter.progressed.connect(progress.say)
    exporter.finished.connect(lambda written: _end(app, 0, written=written))
    exporter.failed.connect(lambda why: _end(app, 1, failed=why))
    exporter.start()
    return app.exec()


class _Progress:
    """Once for every percent, not once for every frame."""

    def __init__(self):
        self._said = -1

    def say(self, fraction: float) -> None:
        percent = int(fraction * 100)
        if percent > self._said:
            self._said = percent
            _say(progress=fraction)


def _say(**what) -> None:
    sys.stdout.buffer.write(json.dumps(what).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def _end(app: QGuiApplication, code: int, **what) -> None:
    _say(**what)
    app.exit(code)
