"""What an open Recents shows once something on it is copied, saved or
deleted: only what is deleted falls, and the rest stay where they are."""

from __future__ import annotations

import time

import pytest
from PySide6.QtWidgets import QApplication

from app_support import (
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    make_controller,
    make_image,
    make_transport_state,
    qapp,
)
from snipux import output, setup_desktop
from snipux.capture import BackendRegistry
from snipux.history import Action


@pytest.fixture(autouse=True)
def _no_wl_copy(monkeypatch):
    monkeypatch.setattr(output.wlcopy.shutil, "which", lambda name: None)


@pytest.fixture
def overlay(make_controller, tmp_path):
    """Three copies, the picture in the middle and selected."""
    controller = make_controller(
        BackendRegistry(), FakeTransport(make_transport_state()), monitor_geometries=[]
    )
    setup_desktop.save_save_folder(tmp_path)
    output.copy_text_to_clipboard("oldest")
    _let_the_clock_move()
    output.copy_image_to_clipboard(make_image())
    _let_the_clock_move()
    output.copy_text_to_clipboard("newest")
    controller.open_history()
    overlay = controller.history.overlay
    # Nothing falls while they are still dropping onto the line.
    overlay.rail._dropping.stop()
    overlay.select(_picture())
    yield overlay
    controller.history.close()


def _let_the_clock_move() -> None:
    """Windows' clock moves every 16 ms, and copies of one moment have no
    order of their own."""
    time.sleep(0.02)


def _picture() -> output.CopiedItem:
    return next(item for item in output.copy_history() if item.kind == "image")


def _hung(overlay) -> list:
    return [card.entry for card in overlay.rail.cards]


def _save(overlay) -> None:
    overlay.act(Action.SAVE)
    while output.saves_in_flight():
        QApplication.processEvents()


def test_a_copy_leaves_every_card_where_it_was(overlay, qapp):
    before, picture = _hung(overlay), _picture()

    overlay.act(Action.COPY)

    assert qapp.clipboard().image() == picture.value
    assert _hung(overlay) == before and overlay.rail.selected is picture
    assert overlay.rail._falling.count == 0
    assert overlay.toast.text == "Copied"


def test_a_copy_from_the_preview_goes_on_showing_it(overlay):
    picture = _picture()
    overlay.look_at(picture)

    overlay.act(Action.COPY)

    assert overlay.viewer.entry is picture


def test_the_listener_hears_of_a_copy_made_again_once(overlay):
    heard = []
    output.set_copy_history_listener(lambda: heard.append(output.copy_history()[0]))
    picture = _picture()

    output.recopy(picture)

    assert heard == [picture]


@pytest.mark.parametrize("looking", [False, True])
def test_a_save_drops_nothing_and_stays_on_the_picture(overlay, looking):
    if looking:
        overlay.look_at(_picture())

    _save(overlay)

    path = _picture().saved_as
    assert path.exists() and path in _hung(overlay) and len(_hung(overlay)) == 3
    assert overlay.rail._falling.count == 0
    assert overlay.rail.selected == path
    assert overlay.is_looking is looking
    assert not looking or overlay.viewer.entry == path
    assert overlay.toast.text.startswith("Saved to")


def test_a_pinned_picture_that_is_saved_stays_selected(overlay):
    overlay.act(Action.PIN)

    _save(overlay)

    assert overlay.rail.selected in _hung(overlay)
    assert overlay.rail.selected.suffix == ".png"
    assert overlay.rail._falling.count == 0


def test_a_delete_still_falls(overlay):
    overlay.act(Action.DELETE)

    assert len(_hung(overlay)) == 2
    assert overlay.rail._falling.count == 1
