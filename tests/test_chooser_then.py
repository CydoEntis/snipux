"""The capture dropdown's Then column: what happens once a region is let go of."""

from __future__ import annotations

import pytest

from tests.chooser_support import click, hosted_chooser, open_menu
# Fixtures: pytest finds them by name in the module that uses them.
from tests.chooser_support import _no_windows_left_behind, qapp  # noqa: F401


def test_a_screenshot_offers_the_three_steps_in_order():
    _host, chooser = hosted_chooser()

    assert list(open_menu(chooser).step_rows) == ["instant", "annotate", "review"]


def test_a_recording_offers_none():
    _host, chooser = hosted_chooser()
    chooser.set_kind("record")

    assert open_menu(chooser).step_rows == {}


@pytest.mark.parametrize(
    ("after", "ticked"),
    [("instant", "instant"), ("edit", "annotate"), ("save", "annotate"), ("review", "review")],
)
def test_the_step_the_destination_is_is_ticked(after, ticked):
    _host, chooser = hosted_chooser()
    chooser.set_after(after)

    rows = open_menu(chooser).step_rows

    assert [step for step, row in rows.items() if row.is_checked] == [ticked]


def test_a_pick_is_announced_and_closes_the_menu():
    _host, chooser = hosted_chooser()
    picked = []
    chooser.stepPicked.connect(picked.append)

    click(open_menu(chooser).step_rows["instant"])

    assert picked == ["instant"]
    assert chooser.menu is None


def test_the_bar_says_instant_when_letting_go_finishes_the_snip():
    _host, chooser = hosted_chooser()

    chooser.set_after("instant")

    assert chooser.row.area.label.endswith("· Instant")


@pytest.mark.parametrize("after", ["edit", "save", "review"])
def test_and_nothing_extra_otherwise(after):
    _host, chooser = hosted_chooser()

    chooser.set_after(after)

    assert "Instant" not in chooser.row.area.label


def test_nor_on_the_record_side():
    _host, chooser = hosted_chooser()
    chooser.set_kind("record")

    chooser.set_after("instant")

    assert "Instant" not in chooser.row.area.label
