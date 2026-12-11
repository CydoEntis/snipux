"""The countdown lives in Settings: each snip starts from the stored value."""

from __future__ import annotations

from snipux import setup_desktop
from snipux.config import capture
from snipux.design import tokens
from snipux.overlay import OverlayWindow
from snipux.rail import motion
from tests.overlay_support import make_frame, qapp  # noqa: F401


def test_the_countdown_is_off_until_it_is_set(tmp_path):
    assert capture.load_capture_delay(tmp_path) == tokens.DELAYS[0]


def test_the_countdown_is_kept_between_runs(tmp_path):
    capture.save_capture_delay("5s", tmp_path)

    assert capture.load_capture_delay(tmp_path) == "5s"


def test_a_value_that_is_not_a_delay_falls_back_to_off(tmp_path):
    capture.save_capture_delay("forever", tmp_path)

    assert capture.load_capture_delay(tmp_path) == tokens.DELAYS[0]


def test_a_new_snip_starts_with_the_stored_countdown(monkeypatch, qapp):  # noqa: F811
    monkeypatch.setattr(motion, "ENABLED", False)
    monkeypatch.setattr(setup_desktop, "load_capture_delay", lambda *_: "10s")

    window = OverlayWindow(make_frame(image_size=(800, 600), logical_size=(800, 600)))

    assert window.chooser.delay == "10s"
    assert window.delayed.delay == "10s"
    window.close()
