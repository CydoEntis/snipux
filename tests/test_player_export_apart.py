"""An export in a process of its own, and what its window hears of it."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from player_support import qapp  # noqa: F401 - a fixture

from snipux.player import TrimState
from snipux.player.export import ApartExport, Job
from snipux.player.pace import Pace, in_words
from snipux.shapes import Rectangle


def _job(tmp_path, **more) -> Job:
    return Job(
        tmp_path / "in.mp4", tmp_path / "out.mp4", TrimState(duration=9.0, end=9.0), "mp4", **more
    )


def _said(export) -> list:
    said = []
    export.progressed.connect(lambda far: said.append(far))
    export.finished.connect(lambda path: said.append(("finished", path)))
    export.failed.connect(lambda why: said.append(("failed", why)))
    return said


class TestAnExportApart:
    def test_the_edit_goes_over_whole(self, qapp, tmp_path):  # noqa: F811
        mark = Rectangle(
            colour=QColor("#ff8800"), stroke_width=4,
            start=QPointF(1, 2), end=QPointF(30, 40), span=(1.0, 2.0),
        )
        sent = _job(tmp_path, edit={"marks": [mark], "crop": QRect(1, 2, 30, 40), "views": None})

        got = Job.unpacked(sent.packed())

        assert got == sent
        assert got.exporter()._marks == [mark]

    def test_what_is_changed_afterwards_is_not_in_it(self, qapp, tmp_path):  # noqa: F811
        job = _job(tmp_path)
        export = ApartExport(job)

        job.state.end = 1.0

        assert Job.unpacked(export._job).state.end == 9.0

    def test_it_repeats_what_the_other_process_says(self, qapp, tmp_path):  # noqa: F811
        export = ApartExport(_job(tmp_path))
        said = _said(export)

        export._hear({"progress": 0.5})
        export._hear({"written": "/there/out.mp4"})
        export._on_error(None)

        assert said == [0.5, ("finished", "/there/out.mp4")]

    def test_a_recording_that_cannot_be_read_is_said(self, qapp, tmp_path):  # noqa: F811
        (tmp_path / "in.mp4").write_bytes(b"not a recording")
        export = ApartExport(_job(tmp_path))
        said = _said(export)

        export.start()
        until = time.monotonic() + 30
        while not said and time.monotonic() < until:
            QApplication.processEvents()
            time.sleep(0.01)

        assert [what[0] for what in said] == ["failed"]
        assert not list(tmp_path.glob("out*"))


class TestHowLongItWillTake:
    def test_nothing_is_guessed_at_first(self):
        now = [0.0]
        pace = Pace(clock=lambda: now[0])

        now[0] = 1.0
        assert pace.left(0.5) == ""
        now[0] = 10.0
        assert pace.left(0.5) == "About 10 seconds left"

    def test_the_same_percent_is_news_only_after_a_second(self):
        now = [0.0]
        pace = Pace(clock=lambda: now[0])
        assert pace.is_news(0)
        pace.left(0.0)

        assert not pace.is_news(0)
        assert pace.is_news(1)
        now[0] = 1.0
        assert pace.is_news(0)

    @pytest.mark.parametrize("seconds, said", [
        (0.2, "About 1 second left"), (7.4, "About 7 seconds left"),
        (43, "About 45 seconds left"), (130, "About 2 minutes left"),
    ])
    def test_in_words(self, seconds, said):
        assert in_words(seconds) == said
