"""The recents as a grid: its days, its filters and getting about it."""

from __future__ import annotations

import datetime

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output, setup_desktop
from snipux.history import RecentsOverlay, loading
from snipux.history.describing import age_of, section_of
from snipux.history.grid import Grid
from snipux.history.grid.layout import columns_for
from snipux.history.line import Line
from snipux.history.stack import Stack
from test_clothesline import make_image, saved

_NOW = datetime.datetime(2026, 1, 15, 12, 0)    # a Thursday


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def ago(**how_long) -> output.CopiedItem:
    return output.CopiedItem(
        "image", make_image(), datetime.datetime.now() - datetime.timedelta(**how_long)
    )


@pytest.fixture
def put_up():
    open_ones = []

    def make(copies=(), saves=(), style="grid", **more):
        overlay = RecentsOverlay(list(copies), list(saves), style, **more)
        overlay.resize(1280, 800)
        overlay.show()
        open_ones.append(overlay)
        return overlay

    yield make
    for overlay in open_ones:
        if not overlay.is_gone():
            overlay.close()


class TestDays:
    @pytest.mark.parametrize("days, section", [
        (0, "Today"), (1, "Yesterday"), (3, "Earlier this week"), (30, "Older"),
    ])
    def test_each_goes_under_its_day(self, days, section):
        assert section_of(_NOW - datetime.timedelta(days=days), _NOW) == section

    @pytest.mark.parametrize("ago_by, age", [
        (datetime.timedelta(seconds=5), "now"),
        (datetime.timedelta(minutes=2), "2m"),
        (datetime.timedelta(hours=1), "1h"),
        (datetime.timedelta(days=1), "yesterday"),
        (datetime.timedelta(days=3), "3d"),
    ])
    def test_how_old_it_says_it_is(self, ago_by, age):
        assert age_of(_NOW - ago_by, _NOW) == age


class TestTheGrid:
    def test_nothing_old_is_left_out(self, put_up):
        overlay = put_up([ago(minutes=1), ago(days=1), ago(days=400)])

        assert len(overlay.rail.cards) == 3
        assert [text for _top, text in overlay.rail.placed.headings][-1] == "Older"
        assert not overlay.grab().isNull()

    def test_as_many_columns_as_fit(self):
        assert columns_for(1440) == 5
        assert columns_for(300) == 1

    def test_down_goes_to_the_row_below(self, put_up):
        copies = [ago(seconds=n) for n in range(12)]
        overlay = put_up(copies)
        columns = overlay.rail.columns

        QTest.keyClick(overlay, Qt.Key.Key_Right)
        QTest.keyClick(overlay, Qt.Key.Key_Down)
        assert overlay.rail.selected is copies[1 + columns]
        QTest.keyClick(overlay, Qt.Key.Key_Up)

        assert overlay.rail.selected is copies[1]

    def test_the_filters_count_and_keep_only_their_own(self, put_up, tmp_path):
        clip = tmp_path / "clip.webm"
        clip.write_bytes(b"x")
        pin = output.PinnedCopy("p", "text", _NOW, text="kept")
        overlay = put_up([ago(minutes=1)], [clip], pinned=[pin])
        chips = overlay.rail.chips

        assert [button.text() for button in chips.buttons.values()] == [
            "All  3", "Screenshots  1", "Recordings  1", "Pinned  1"
        ]
        chips.buttons["recordings"].click()
        assert [card.entry for card in overlay.rail.cards] == [clip]
        chips.buttons["pinned"].click()

        assert [card.entry for card in overlay.rail.cards] == [pin]


class TestSwitching:
    def test_g_goes_to_the_grid_and_back(self, put_up):
        copies = [ago(minutes=n) for n in range(3)]
        overlay = put_up(copies, style="clothesline")
        QTest.keyClick(overlay, Qt.Key.Key_Right)

        QTest.keyClick(overlay, Qt.Key.Key_G)
        assert isinstance(overlay.rail, Grid) and overlay.rail.selected is copies[1]
        QTest.keyClick(overlay, Qt.Key.Key_G)

        assert isinstance(overlay.rail, Line) and overlay.rail.selected is copies[1]

    def test_a_stack_comes_back_as_a_stack(self, put_up):
        overlay = put_up([ago()], style="stack")

        overlay.switch_view()
        overlay.switch_view()

        assert isinstance(overlay.rail, Stack)
        assert overlay.search.isVisible()

    def test_the_buttons_in_the_bar_switch_too(self, put_up):
        overlay = put_up([ago()], style="clothesline")

        overlay.topbar.switch.buttons["grid"].click()

        assert isinstance(overlay.rail, Grid)

    def test_the_grid_can_be_what_it_opens_as(self, tmp_path):
        setup_desktop.save_recents_style("grid", tmp_path)

        assert setup_desktop.load_recents_style(tmp_path) == "grid"


class TestAHundred:
    @pytest.mark.parametrize("style", ["clothesline", "grid", "stack"])
    def test_only_what_can_be_seen_has_its_picture_read(
        self, put_up, tmp_path, monkeypatch, style
    ):
        read = []
        monkeypatch.setattr(loading, "_read", lambda entry: read.append(entry))
        files = [saved(tmp_path / f"{n}.png", minutes=-n) for n in range(100)]

        overlay = put_up([], files, style=style)
        overlay.grab()
        QTest.qWait(100)

        assert len(overlay.rail.cards) == 100
        assert 0 < len(read) < 40
