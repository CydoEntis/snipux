"""A pick from the capture dropdown's Then column, on the overlay: it is
this snip's ending and, written back to Settings, the next one's."""

import pytest
from PySide6.QtCore import QRect

from snipux import setup_desktop
from snipux.overlay import OverlayWindow

from overlay_support import _close_stray_toplevel_windows, make_frame, qapp  # noqa: F401


@pytest.fixture(autouse=True)
def _clean_slate():
    yield
    _close_stray_toplevel_windows()


def _overlay() -> OverlayWindow:
    return OverlayWindow(make_frame(image_size=(400, 300), logical_size=(400, 300)))


@pytest.mark.parametrize("step", ["instant", "review"])
def test_the_pick_is_this_snips_ending_and_the_stored_one(step):
    overlay = _overlay()

    overlay.chooser.stepPicked.emit(step)

    assert overlay.outcome == step
    assert setup_desktop.load_after_capture() == step


def test_annotating_keeps_copy_waiting_on_the_bar():
    setup_desktop.save_after_capture("instant")
    overlay = _overlay()

    overlay.chooser.stepPicked.emit("annotate")

    assert overlay.outcome == "edit"
    assert setup_desktop.load_after_capture() == "edit"


@pytest.mark.parametrize("stored", ["save", "instant"])
def test_or_save_where_settings_finishes_by_saving(stored):
    setup_desktop.save_after_capture(stored)
    setup_desktop.save_instant_saves(True)
    overlay = _overlay()

    overlay.chooser.stepPicked.emit("annotate")

    assert overlay.outcome == "save"


def test_instant_over_no_region_waits_for_the_drag(monkeypatch):
    overlay = _overlay()
    finished = []
    monkeypatch.setattr(overlay.delivery, "finish_instantly", lambda: finished.append(1))

    overlay.chooser.stepPicked.emit("instant")

    assert finished == []


def test_instant_over_a_framed_region_finishes_it(monkeypatch):
    overlay = _overlay()
    overlay.set_selection(QRect(20, 20, 200, 150))
    finished = []
    monkeypatch.setattr(overlay.delivery, "finish_instantly", lambda: finished.append(1))

    overlay.chooser.stepPicked.emit("instant")

    assert finished == [1]
