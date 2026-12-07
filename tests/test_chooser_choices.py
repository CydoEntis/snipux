"""What the chooser's choices answer with nothing drawn."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSizeF

from snipux.chooser.choices import Choices
from snipux.design import tokens


def test_last_region_can_be_picked_only_with_something_to_restore():
    choices = Choices()
    assert choices.unavailable_reason(tokens.LAST_REGION_MODE) == tokens.LAST_REGION_NONE

    choices.set_last_region(QSizeF(640, 480), "")

    assert choices.can_pick(tokens.LAST_REGION_MODE)


def test_losing_the_last_region_while_on_it_falls_back_to_the_first_mode():
    choices = Choices()
    choices.set_last_region(QSizeF(640, 480), "")
    choices.open_on_last_region()
    assert choices.is_last_region

    choices.set_last_region(None, tokens.LAST_REGION_OFF_DESK)

    assert choices.mode == tokens.CAPTURE_MODES[0][0]


def test_a_mode_nobody_knows_cannot_be_picked():
    assert not Choices().can_pick("Telepathy")


@pytest.mark.parametrize("mode", sorted(tokens.IMMEDIATE_MODES))
def test_nothing_fires_on_the_pick_on_the_record_side(mode):
    choices = Choices()
    choices.flip_to("record")

    assert not choices.fires_immediately(mode)


def test_flipping_there_and_back_keeps_each_sides_destination():
    choices = Choices()
    choices.after = "edit"

    choices.flip_to("record")
    choices.after = "gif"
    choices.flip_to("stills")
    assert choices.after == "edit"

    choices.flip_to("record")
    assert choices.after == "gif"


def test_the_delay_wraps_back_to_none():
    choices = Choices()

    for _ in tokens.DELAYS:
        choices.delay = choices.next_delay()

    assert choices.delay == tokens.DELAY_DEFAULT
