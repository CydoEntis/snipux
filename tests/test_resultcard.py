"""The result card itself, and the slot it is shown in."""

import pytest
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QImage
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.resultcard import CardAction, CardContent, ResultCards
from snipux.resultcard.card import AFTER_ACTION_MS, SHOWN_MS, ResultCard
from app_support import qapp  # noqa: F401

_SCREEN = QRectF(0, 0, 800, 600)


@pytest.fixture
def can_show(monkeypatch):
    excluded = []
    monkeypatch.setattr(platform.current, "shows_result_card", lambda: True, raising=False)
    monkeypatch.setattr(
        platform.current, "exclude_from_capture", excluded.append, raising=False
    )
    return excluded


def picture():
    image = QImage(256, 160, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


def content(*ran, **more):
    actions = (
        CardAction("save", "Save a copy", lambda card: card.done("Saved")),
        CardAction("edit", "Edit", lambda card: ran and ran[0].append("edit")),
    )
    return CardContent("Copied", picture(), actions=actions, **more)


def cards(blocked=lambda: False):
    return ResultCards(lambda near: _SCREEN, blocked)


def test_it_sits_twenty_pixels_in_from_the_bottom_right(qapp, can_show):
    card = cards().show(content())

    surface = card.surface.geometry().translated(card.pos())
    assert (800 - surface.right() - 1, 600 - surface.bottom() - 1) == (20, 20)
    card.close()


def test_it_never_takes_the_keyboard_and_is_kept_out_of_captures(qapp, can_show):
    card = cards().show(content())

    assert card.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert card.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert can_show == [card]
    card.close()


def test_it_goes_after_five_seconds_and_waits_while_hovered(qapp, can_show):
    card = cards().show(content())
    assert card.timer.isActive() and card.timer.interval() == SHOWN_MS

    at = card.rect().center().toPointF()
    QApplication.sendEvent(card, QEnterEvent(at, at, at))
    assert not card.timer.isActive()

    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))
    assert card.timer.isActive() and card.timer.interval() <= SHOWN_MS
    card.close()


def test_after_an_action_it_says_so_and_goes_sooner(qapp, can_show):
    card = cards().show(content())

    card.buttons[0].click()

    assert card.title.text == "Saved"
    assert card.buttons == []
    assert card.timer.interval() == AFTER_ACTION_MS
    # Still against the same corner, narrower.
    assert card.surface.geometry().right() < card.width() - 1
    card.close()


def test_the_thumbnail_opens_it_and_the_card_goes(qapp, can_show):
    opened = []
    slot = cards()
    card = slot.show(content(on_open=lambda: opened.append(True)))

    card.thumbnail.click()

    assert opened == [True] and slot.card is None


def test_dismiss_closes_it(qapp, can_show):
    slot = cards()
    slot.show(content()).dismiss.click()

    assert slot.card is None


def test_a_new_one_replaces_the_last(qapp, can_show):
    slot = cards()
    first = slot.show(content())
    second = slot.show(content())

    assert not first.isVisible() and slot.card is second
    slot.close()
    assert slot.card is None


@pytest.mark.parametrize("why", ["cannot", "switched off", "filming"])
def test_where_there_is_to_be_no_card(qapp, can_show, monkeypatch, why):
    if why == "cannot":
        monkeypatch.setattr(platform.current, "shows_result_card", lambda: False)
    if why == "switched off":
        monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
    slot = cards(lambda: why == "filming")

    assert slot.show(content()) is None


def test_a_desktop_that_will_not_place_it_shows_none(qapp, can_show, monkeypatch):
    monkeypatch.setattr(
        platform.current, "show_result_card", lambda widget, rect: False, raising=False
    )

    assert cards().show(content()) is None


def test_a_recording_has_its_length_on_the_thumbnail(qapp):
    plain = ResultCard(CardContent("Saved", picture()))
    video = ResultCard(CardContent("Saved", picture(), duration="00:12"))

    assert plain.thumbnail.grab().toImage() != video.thumbnail.grab().toImage()
