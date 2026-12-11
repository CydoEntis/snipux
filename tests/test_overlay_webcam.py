"""Webcam, chosen from the chooser: the overlay hands over and closes at once."""

from __future__ import annotations

from snipux.design import tokens
from snipux.overlay import OverlayWindow
from snipux.rail import motion
from tests.overlay_support import make_frame, qapp  # noqa: F401


def test_choosing_webcam_hands_over_and_closes_the_overlay(monkeypatch, qapp):
    monkeypatch.setattr(motion, "ENABLED", False)
    handed_over = []
    window = OverlayWindow(
        make_frame(image_size=(800, 600), logical_size=(800, 600)),
        on_webcam_requested=lambda: handed_over.append(True),
    )
    window.resize(800, 600)
    window.show()

    window.picking.select_mode(tokens.WEBCAM_MODE)

    assert handed_over == [True]
    assert not window.isVisible()
