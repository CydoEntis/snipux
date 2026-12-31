"""The result cards themselves, and the stack they are shown in."""

import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QEnterEvent, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.rail import motion
from snipux.resultcard import Answer, CardAction, CardContent, ResultCards, look
from snipux.resultcard.card import AFTER_DONE_MS, SHOWN_MS, ResultCard
from snipux.resultcard.deck import EDGE, STACK_GAP, Deck
from snipux.resultcard.life import LEAST_MS
from app_support import qapp  # noqa: F401

_SCREEN = QRectF(0, 30, 1200, 770)


def until(condition, seconds=5.0):
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture
def can_show(monkeypatch):
    excluded = []
    monkeypatch.setattr(platform.current, "shows_result_card", lambda: True, raising=False)
    monkeypatch.setattr(
        platform.current, "exclude_from_capture", excluded.append, raising=False
    )
    return excluded


@pytest.fixture
def slot(can_show):
    found = ResultCards(lambda near: _SCREEN)
    yield found
    found.close()


def picture():
    image = QImage(256, 160, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


def content(**more):
    actions = (
        CardAction("save", "Save", lambda card: card.done("Saved", "save"), done="Saved"),
        CardAction("edit", "Edit", lambda card: card.close()),
    )
    return CardContent("Copied to clipboard", picture(), actions=actions, **more)


def on_desk(card):
    return card.geometry().translated(card.parentWidget().placed.topLeft())


def hover(card):
    at = QPointF(5, 5)
    QApplication.sendEvent(card, QEnterEvent(at, at, at))


def leave(card):
    QApplication.sendEvent(card, QEvent(QEvent.Type.Leave))


@pytest.mark.parametrize("corner", setup_desktop.CARD_CORNERS)
def test_it_sits_in_from_the_corner_asked_for_inside_the_usable_area(slot, corner):
    setup_desktop.save_card_corner(corner)

    card = slot.show(content())

    where = on_desk(card)
    down, across = corner.split("_")
    assert where.width() == look.WIDTH
    if down == "top":
        assert where.top() - 30 == EDGE
    else:
        assert 800 - where.bottom() - 1 == EDGE
    if across == "left":
        assert where.left() == EDGE
    elif across == "right":
        assert 1200 - where.right() - 1 == EDGE
    else:
        assert abs(where.center().x() - 600) <= 1
    assert _SCREEN.toRect().contains(slot.deck.placed)


@pytest.mark.parametrize("corner, away", [("bottom_right", -1), ("top_left", 1)])
def test_new_ones_stack_with_the_newest_by_the_edge(slot, corner, away):
    setup_desktop.save_card_corner(corner)

    first, second = slot.show(content()), slot.show(content())

    assert first.y() - second.y() == away * (look.height() + STACK_GAP)
    assert slot.cards == [first, second]


def test_a_fourth_takes_the_oldest_off(slot):
    first, *rest = [slot.show(content()) for _ in range(4)]

    assert slot.cards[:2] == rest[:2] and len(slot.cards) == 3
    assert not first.isVisible() and not first.life.timer.isActive()


def test_one_window_holds_them_and_takes_clicks_only_on_them(slot, can_show):
    first = slot.show(content())
    deck = slot.deck
    second = slot.show(content())

    assert slot.deck is deck and can_show == [deck]
    mask = deck.windowHandle().mask()
    assert mask.contains(first.geometry().center())
    assert mask.contains(second.geometry().center())
    assert not mask.contains(QPoint(deck.width() // 2, 5))


def test_it_never_takes_the_keyboard(slot):
    card = slot.show(content())

    assert slot.deck.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert slot.deck.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert all(
        button.focusPolicy() == Qt.FocusPolicy.NoFocus
        for button in [*card.buttons, card.dismiss, card.thumbnail]
    )


def test_it_goes_after_five_seconds_and_waits_while_hovered(slot):
    card = slot.show(content())
    assert card.life.timer.isActive() and card.life.timer.interval() == SHOWN_MS

    hover(card)
    assert not card.life.timer.isActive()

    leave(card)
    assert LEAST_MS <= card.life.timer.interval() <= SHOWN_MS


def test_leaving_one_about_to_go_gives_it_a_moment(slot):
    card = slot.show(content())
    card.life.start(50)

    hover(card)
    leave(card)

    assert card.life.timer.interval() == LEAST_MS


def test_each_has_its_own_time(slot):
    first, second = slot.show(content()), slot.show(content())

    hover(first)

    assert not first.life.timer.isActive() and second.life.timer.isActive()


def test_the_cross_shows_only_while_hovered_and_dismisses(slot):
    card = slot.show(content())
    assert not card.dismiss.isVisible()

    hover(card)
    assert card.dismiss.isVisible()
    card.dismiss.click()

    assert slot.card is None and not slot.on_screen


def test_new_content_takes_its_place_for_a_full_life(slot):
    card = slot.show(content())
    card.life.start(100)

    card.show_content(CardContent("Copied and saved", detail="~/a.png"))

    assert card.title.text == "Copied and saved" and card.detail.text == "~/a.png"
    assert card.buttons == [] and card.life.timer.interval() == SHOWN_MS


def test_done_says_so_and_goes_sooner(slot):
    card = slot.show(content())

    card.buttons[0].click()

    assert card.title.text == "Saved" and card.content is None
    assert [button.word for button in card.buttons] == ["Saved", "Edit"]
    assert not card.buttons[1].isEnabled()
    assert card.life.timer.interval() == AFTER_DONE_MS


def test_the_thumbnail_opens_it_and_the_card_goes(slot):
    opened = []
    card = slot.show(content(on_open=lambda: opened.append(True)))

    card.thumbnail.click()

    assert opened == [True] and card.buttons[1].answer is Answer.BUSY
    until(lambda: slot.card is None)


def test_an_answer_keeps_the_button_and_its_size(slot):
    pressed = []
    copy = CardAction("copy", "Copy", pressed.append, done="Copied to it")
    card = slot.show(CardContent("Saved", actions=(copy,)))
    button = card.buttons[0]
    wide = button.width()

    button.click()
    card.answer("copy", Answer.DONE)
    button.click()

    assert card.buttons == [button] and button.width() == wide
    assert button.accessibleName() == "Copied to it" and pressed == [card]
    assert card.life.timer.interval() == AFTER_DONE_MS


def test_one_that_did_not_work_can_be_pressed_again(slot):
    pressed = []
    save = CardAction("save", "Save", pressed.append, answer=Answer.FAILED)
    card = slot.show(CardContent("Could not save", actions=(save,), failed=True))

    card.buttons[0].click()

    assert card.failed and pressed == [card]


def test_the_others_move_up_when_one_goes(slot, monkeypatch):
    monkeypatch.setattr(motion, "ENABLED", True)
    first, second = slot.show(content()), slot.show(content())
    until(lambda: first.y() != second.y())
    before, to = first.y(), second.y()

    second.close()

    assert first.y() == before
    assert slot.deck.windowHandle().mask().contains(first.rect().center() + QPoint(EDGE, to))
    until(lambda: first.y() == to)


@pytest.mark.parametrize(
    "corner, dx, dy",
    [("top_right", 1, 0), ("bottom_left", -1, 0), ("top_center", 0, -1), ("bottom_center", 0, 1)],
)
def test_it_comes_and_goes_by_the_edge_it_sits_at(qapp, corner, dx, dy):
    deck = Deck(corner)

    for move in (deck.entrance(), deck.exit()):
        assert (move.dx, move.dy) == (dx * EDGE, dy * EDGE)


def test_pulling_the_thumbnail_drags_it_and_does_not_open_it(slot):
    dragged, opened = [], []
    card = slot.show(content(on_open=lambda: opened.append(True), drag=dragged.append))
    thumb = card.thumbnail

    for kind, at in (
        (QEvent.Type.MouseButtonPress, QPointF(20, 20)),
        (QEvent.Type.MouseMove, QPointF(80, 60)),
        (QEvent.Type.MouseButtonRelease, QPointF(80, 60)),
    ):
        QApplication.sendEvent(thumb, QMouseEvent(
            kind, at, at, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        ))

    assert dragged == [thumb] and opened == []


def test_labels_give_way_to_icons_rather_than_overflow(slot):
    long = "A label far too long to share a row"
    card = slot.show(CardContent("Saved", actions=(
        CardAction("save", "Save", lambda card: None),
        CardAction("edit", long, lambda card: None),
        CardAction("trash", "Discard", lambda card: None, icon_only=True),
    )))

    assert [button.labelled for button in card.buttons] == [True, False, False]
    assert card.buttons[1].tip_text == long
    assert sum(button.width() for button in card.buttons) < look.BODY_W


def test_tucked_away_they_come_back_under_the_next(slot):
    first = slot.show(content())

    slot.tuck()
    assert not slot.on_screen and not first.isVisible()
    assert first.life.timer.isActive()

    second = slot.show(content())
    assert first.isVisible() and slot.cards == [first, second]


def test_one_that_runs_out_while_tucked_away_is_gone(slot):
    first = slot.show(content())
    slot.tuck()

    first.life.expired.emit()

    assert slot.cards == []


def test_a_card_that_has_gone_can_still_be_spoken_to(slot):
    card = slot.show(content())
    card.close()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    card.show_content(CardContent("Copied and saved"))

    assert slot.cards == []


def test_moving_the_corner_moves_the_stack(slot, can_show):
    first = slot.show(content())
    setup_desktop.save_card_corner("top_left")

    slot.show(content())

    assert len(can_show) == 2 and first.parentWidget() is slot.deck
    assert on_desk(first).left() == EDGE


@pytest.mark.parametrize("why", ["cannot", "switched off", "filming"])
def test_where_there_is_to_be_no_card(qapp, can_show, monkeypatch, why):
    if why == "cannot":
        monkeypatch.setattr(platform.current, "shows_result_card", lambda: False)
    if why == "switched off":
        monkeypatch.setattr(setup_desktop, "load_confirmations", lambda cd=None: False)
    slot = ResultCards(lambda near: _SCREEN, lambda: why == "filming")

    assert slot.show(content()) is None


def test_a_desktop_that_will_not_place_it_shows_none(slot, monkeypatch):
    monkeypatch.setattr(
        platform.current, "show_result_card", lambda widget, rect: False, raising=False
    )

    assert slot.show(content()) is None
    assert slot.cards == []


def test_a_recording_has_its_length_on_the_thumbnail(qapp):
    plain = ResultCard(CardContent("Saved", picture()))
    video = ResultCard(CardContent("Saved", picture(), duration="00:12"))

    assert plain.thumbnail.grab().toImage() != video.thumbnail.grab().toImage()
