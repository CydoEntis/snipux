"""Looking closer at part of a recording, and what was clicked in it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QPainter

from player_support import (  # noqa: F401 - fixtures
    _a_current_ffmpeg, _FakeExporter, _mark, _picture, _recording, exporting, qapp,
    windows,
)
from snipux.markedit import handles
from snipux.player.closeups import fromtaps
from snipux.player.closeups.filter import view_filter
from snipux.player.closeups.path import Move, ViewPath, fitted
from snipux.player.export import FfmpegExporter, Mp4Exporter
from snipux.player.export.decoded import _close_up
from snipux.player.export.ffmpeg.arguments import LONGEST_GRAPH
from snipux.player.export.ffmpeg.ink import ink_layers
from snipux.player.times import FOREVER_S
from snipux.player.trim import TrimState
from snipux.recording.taps import RememberedTaps, Tap, session_taps
from snipux.shapes import CloseUp, Ellipse, Rectangle, Text, finalize_mark, render

WHOLE = QRect(0, 0, 1000, 500)
ALL = QRectF(WHOLE)


def closer(span=(2.0, 6.0), start=(500, 250), end=(1000, 500)) -> CloseUp:
    return _mark(CloseUp, start, end, span=span)


def path_of(*marks, kept=WHOLE, trim=None) -> ViewPath | None:
    trim = trim or TrimState(duration=10, end=10)
    return ViewPath.of(marks, kept, trim.within)


class TestThePath:
    def test_there_is_none_with_nothing_to_be_closer_to(self):
        assert path_of(_mark(Rectangle)) is None

    def test_in_and_out_again(self):
        path = path_of(closer())

        assert path.at(1.9) == path.at(6.1) == ALL
        assert path.at(4) == QRectF(500, 250, 500, 250)
        assert 500 < path.at(2.3).width() < 1000

    def test_one_after_another_goes_straight_across(self):
        path = path_of(closer(), closer((6.0, 9.0), (0, 0), (500, 250)))

        assert path.at(6.0) == QRectF(500, 250, 500, 250)
        assert path.at(6.3).width() == pytest.approx(500)
        assert path.at(7.0) == QRectF(0, 0, 500, 250)

    def test_one_that_starts_in_another_takes_over(self):
        path = path_of(closer((1.0, 9.0)), closer((4.0, 6.0), (0, 0), (500, 250)))

        assert path.at(5) == QRectF(0, 0, 500, 250)
        assert path.at(7) == ALL

    def test_from_the_first_frame_to_the_last(self):
        path = path_of(closer((0.0, FOREVER_S)))

        assert path.at(0) == path.at(10) == QRectF(500, 250, 500, 250)
        assert path_of(closer(None)).at(5) == QRectF(500, 250, 500, 250)

    def test_what_is_cut_takes_no_time(self):
        trim = TrimState(duration=10, start=1, end=10, cuts=[(3, 5)])
        path = path_of(closer((4.0, 8.0)), trim=trim)

        # From the cut, two seconds into what is kept, to five seconds in.
        assert path.at(2.0) == path.at(5.1) == ALL
        assert path.at(3.5) == QRectF(500, 250, 500, 250)

    def test_one_all_cut_out(self):
        trim = TrimState(duration=10, end=10, cuts=[(1, 7)])

        assert path_of(closer(), trim=trim) is None

    @pytest.mark.parametrize("rect, view", [
        # As wide as it is tall: the picture's own shape round it.
        ((450, 200, 100, 100), (400, 200, 200, 100)),
        # Over the edge, and tiny.
        ((-50, -50, 20, 20), (0, 0, 100, 50)),
        ((-100, -100, 4000, 4000), (0, 0, 1000, 500)),
    ])
    def test_the_view_of_a_frame_that_is_not_its_shape(self, rect, view):
        assert fitted(QRectF(*rect), WHOLE) == QRectF(*view)

    def test_in_a_crop(self):
        kept = QRect(500, 0, 400, 200)

        assert fitted(QRectF(600, 50, 200, 100), kept) == QRectF(100, 50, 200, 100)


class TestTheMark:
    def test_it_paints_nothing(self):
        picture = _picture()

        assert render(picture, [closer(None)]) == picture
        assert ink_layers([closer(None)], picture.size()) == []

    def test_it_is_taken_by_its_edge(self):
        mark = closer()

        assert mark.hit_test(QPointF(500, 300)) and not mark.hit_test(QPointF(700, 400))
        assert len(handles(mark)) == 8
        assert finalize_mark(closer(end=(501, 251))) is None


class TestWhatWasClicked:
    TAPS = [
        Tap(2.0, (0.2, 0.2)), Tap(3.0, (0.25, 0.2)), Tap(3.5, keys="Ctrl+S"),
        Tap(4.0, (0.9, 0.9)), Tap(8.5, (0.9, 0.9)),
    ]

    def test_clicks_near_each_other_are_one(self):
        marks = fromtaps.close_ups(self.TAPS, WHOLE)

        assert [mark.span for mark in marks] == [
            pytest.approx(span) for span in ((1.1, 4.8), (3.1, 5.8), (7.6, 10.3))
        ]
        assert marks[0].rect == QRectF(0, 0, 500, 250)
        assert marks[1].rect == QRectF(500, 250, 500, 250)

    def test_a_ring_round_each(self):
        marks = fromtaps.rings(self.TAPS, WHOLE)

        assert len(marks) == 4
        centre = QRectF(marks[0].start, marks[0].end).center()
        assert (centre.x(), centre.y()) == pytest.approx((200, 100))
        assert marks[0].span == (2.0, 2.5)

    def test_shortcuts_are_where_they_can_be_seen(self):
        (text,) = fromtaps.captions(self.TAPS, WHOLE, path_of(closer((1, 8))), lambda s: s)

        assert text.text == "Ctrl+S"
        assert QRectF(500, 250, 500, 250).contains(text.chip_rect())

    def test_one_shortcut_makes_way_for_the_next(self):
        taps = [Tap(1.0, keys="Ctrl+C"), Tap(1.5, keys="Ctrl+V")]
        first, second = fromtaps.captions(taps, WHOLE, None, lambda s: s)

        assert first.span == (1.0, 1.5) and second.span == (1.5, 2.9)

    def test_they_are_kept_by_file(self, tmp_path):
        kept = RememberedTaps()
        kept.keep(tmp_path / "a.mp4", self.TAPS)

        assert kept.of(tmp_path / "a.mp4") == self.TAPS
        assert kept.of(tmp_path / "b.mp4") == kept.of(None) == []


def evaluated(expression: str, number: int) -> float:
    """As ffmpeg would: `st` and `ld` are its one variable."""
    first, *terms = re.split(r"(?<=[\d)])(?=[+-]\d+\.\d\d\*\(st)", expression)
    total = float(first)
    for term in terms:
        by, rest = term.split("*(st(0,", 1)
        clipped = rest.split(";")[0].removesuffix(")")
        share = eval(clipped, {"clip": lambda v, a, b: max(a, min(b, v)), "in_": number})
        total += float(by) * share * share * (3 - 2 * share)
    return total


class TestWithFfmpeg:
    def filter_of(self, *marks) -> tuple[ViewPath, dict[str, str]]:
        path = path_of(*marks)
        options = dict(re.findall(r"([xy]\d)='([^']*)'", view_filter(path, 30)))
        return path, options

    @pytest.mark.parametrize("seconds", [0, 2.2, 2.5, 4, 5.7, 6.3, 8, 9.9])
    def test_it_is_told_the_same_path(self, seconds):
        path, options = self.filter_of(closer(), closer((6.0, 9.0), (0, 0), (500, 250)))
        number = round(seconds * 30) + 1            # it counts from one
        view = path.at(seconds)
        told = {
            name: evaluated(value.replace("in-1", "in_-1"), number)
            for name, value in options.items()
        }

        assert told["x0"] == told["x2"] == pytest.approx(view.left(), abs=0.1)
        assert told["y1"] == told["y0"] == pytest.approx(view.top(), abs=0.1)
        assert told["x3"] == pytest.approx(view.right(), abs=0.1)
        assert told["y2"] == pytest.approx(view.bottom(), abs=0.1)

    def exporter(self, tmp_path, views, **kwargs) -> FfmpegExporter:
        return FfmpegExporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", TrimState(duration=10, end=10),
            "mp4", muted=True, binary="ffmpeg", fps=30, size=QSize(1000, 500),
            views=views, **kwargs,
        )

    def test_it_is_after_the_ink_and_the_crop(self, tmp_path):
        exporter = self.exporter(
            tmp_path, path_of(closer()), marks=[_mark(Rectangle)], crop=QRect(0, 0, 400, 200)
        )
        args = exporter.arguments()
        graph = args[args.index("-filter_complex") + 1]

        assert graph.index("overlay") < graph.index("crop=") < graph.index("fps=30:")
        assert graph.index("fps=30:") < graph.index("perspective=") < graph.index("trunc(")

    def test_the_recording_as_it_is_is_not_copied(self, tmp_path):
        args = self.exporter(tmp_path, path_of(closer())).arguments()

        assert "copy" not in args

    @pytest.mark.parametrize("version, flag", [
        ("ffmpeg version 7.1", "-/filter_complex"),
        ("ffmpeg version 4.4.2-0ubuntu0.22.04.1", "-filter_complex_script"),
    ])
    def test_a_long_one_goes_in_a_file(self, tmp_path, monkeypatch, version, flag):
        from snipux.player.export import systemffmpeg

        systemffmpeg.graph_file_flag.cache_clear()
        monkeypatch.setattr(systemffmpeg, "ffmpeg_says_it_is", lambda _binary: version)
        moves = [Move(n, n + 1, ALL, ALL.adjusted(n + 1, 0, 0, 0)) for n in range(100)]
        exporter = self.exporter(tmp_path, ViewPath(ALL, moves))
        args = exporter.arguments()
        systemffmpeg.graph_file_flag.cache_clear()
        written = Path(args[args.index(flag) + 1])

        assert sum(map(len, args)) < LONGEST_GRAPH
        assert "perspective=" in written.read_text()
        exporter.cancel()
        assert not written.exists()

    def test_ink_that_comes_and_goes_is_only_as_big_as_it_is(self):
        marks = fromtaps.rings([Tap(1.0, (0.5, 0.5)), Tap(5.0, (0.1, 0.1))], WHOLE)
        one, two = ink_layers(marks, WHOLE.size())

        assert one.picture.width() < 100
        painted = QImage(WHOLE.size(), QImage.Format.Format_ARGB32_Premultiplied)
        painted.fill(Qt.GlobalColor.transparent)
        whole = render(painted.copy(), marks[:1])
        painter = QPainter(painted)
        painter.drawImage(one.at, one.picture)
        painter.end()
        assert painted == whole


class TestWithoutIt:
    def test_a_frame_is_looked_at_closer(self, tmp_path):
        picture = _picture("#ff0000", 1000, 500)
        painter = QPainter(picture)
        painter.fillRect(500, 250, 500, 250, QColor("#0000ff"))
        painter.end()
        exporter = Mp4Exporter(
            tmp_path / "in.mp4", tmp_path / "out.mp4", TrimState(duration=10, end=10),
            muted=True, views=path_of(closer()),
        )

        near = exporter._inked(picture, 4.0)
        assert near.size() == picture.size()
        assert near.pixelColor(20, 20) == QColor("#0000ff")
        assert exporter._inked(picture, 1.0) == picture

    def test_all_of_it_is_the_frame_itself(self):
        picture = _picture()

        assert _close_up(picture, QRectF(picture.rect())) is picture


@pytest.fixture
def window(windows, tmp_path):  # noqa: F811
    recording = _recording(tmp_path)
    session_taps.keep(recording, [
        Tap(1.0, (0.1, 0.1)), Tap(2.0, keys="Ctrl+S"), Tap(90.0, (0.5, 0.5)),
    ])
    window = windows(recording)
    window.state.duration = window.state.end = 10.0
    window.canvas.set_frame(_picture(width=1000, height=500), 5.0)
    window.resize(1000, 800)
    yield window
    session_taps._taps.clear()


class TestInTheWindow:
    def test_the_button_is_there_for_a_recording_they_are_known_of(self, window, windows, tmp_path):  # noqa: F811
        other = windows(_recording(tmp_path, "other.webm"))
        # As a player that can play it says how long it is.
        window.playback.lengthChanged.emit()

        assert not window.panel.clicks_button.isHidden()
        assert other.panel.clicks_button.isHidden()
        window.panel.show_row(marking=True)
        assert window.panel.clicks_button.isHidden()

    def test_clicks_past_the_end_are_not_in_it(self, window):
        assert len(window.close_ups.taps) == 2

    def test_by_hand_from_the_frame_on_screen(self, window):
        window.panel.close_up_button.clicked.emit()
        mark = window.canvas.selected

        assert isinstance(mark, CloseUp)
        assert mark.span == pytest.approx((5.0, 8.0), abs=0.05)
        assert mark.rect.center() == QPointF(QRect(0, 0, 1000, 500).center())
        assert not window.edit.saved
        window.grab()

    def test_round_what_was_just_clicked(self, window):
        window.canvas.set_frame(_picture(width=1000, height=500), 1.2)
        event = QKeyEvent(
            QKeyEvent.Type.KeyPress, Qt.Key.Key_Z, Qt.KeyboardModifier.ShiftModifier
        )
        window.keyPressEvent(event)

        assert window.canvas.selected.rect == QRectF(0, 0, 500, 250)

    @pytest.mark.parametrize("what, kind", [
        ("close-up", CloseUp), ("clicks", Ellipse), ("keys", Text),
    ])
    def test_what_was_clicked_once_and_undone_at_once(self, window, what, kind):
        window.menus._do_with_clicks(what)
        assert [type(mark) for mark in window.edit.store.marks] == [kind]

        window.menus._do_with_clicks(what)
        assert len(window.edit.store.marks) == 1

        window.edit.store.undo()
        assert not window.edit.store

    def test_the_menu_says_what_there_is(self, window):
        assert [row[4] for row in window.menus._clicks_rows()] == ["", "", ""]

        session_taps.keep(window.path, [Tap(1.0, (0.1, 0.1))])
        assert [bool(row[4]) for row in window.menus._clicks_rows()] == [False, False, True]

    def test_it_is_closer_while_it_plays(self, window):
        canvas = window.canvas
        window.edit.store.add(closer((2.0, 9.0)))
        canvas.set_paused(True)
        assert canvas.document_rect() == canvas.picture_rect()

        canvas.set_paused(False)
        shown = canvas.picture_rect()
        assert canvas.document_rect().width() == pytest.approx(2 * shown.width())
        assert canvas.document_rect().bottomRight() == shown.bottomRight()
        # A click is for pausing, then.
        assert canvas.selection.mark_at(QPointF(500, 300)) is None
        canvas.grab()

        canvas.set_paused(True)
        assert canvas.selection.mark_at(QPointF(500, 300)) is not None
        canvas.grab()

    def test_it_is_exported(self, window, exporting):  # noqa: F811
        window.edit.store.add(closer((2.0, 9.0)))
        window.exporting.run()

        assert _FakeExporter.made[0].views.at(5) == QRectF(500, 250, 500, 250)
