"""The press-swallowing base every piece of the overlay's chrome is built on."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from snipux import glass


class BarChrome(QWidget):
    """A chrome widget that sits over the frame and swallows its own presses.

    A Qt widget that leaves a mouse press unaccepted hands it to its
    parent, and every class below is a child of `OverlayWindow` -- whose
    press handler reads a press as ink, a resize, or the start of a fresh
    region drag, depending on where it lands, and closes any menu that is
    open. A click that missed a tool button by a pixel and hit the bar's own
    background therefore threw away the selection the user had just dragged
    out and started a new one under the bar; a press reaching it from a menu
    row would tear the menu down before the row's click landed, so every row
    would look dead. Chrome is opaque: a press that lands on it stops there.

    Only the containers need this. The dividers, pills and separators they
    hold are children of a container that consumes, so their presses stop
    at the same place. The cost is that a solid strip of chrome -- the top
    HUD, when hints are on -- can no longer be dragged through, which is
    how a toolbar behaves everywhere else.

    `chooser._Surface` is this same fix on the pre-snip chooser (SNX-108);
    together they are the whole of the overlay's own chrome.

    Each also carries its `glass` (`snipux.glass`): the blurred crop of the
    frozen frame behind it, which a surface paints under its fill by
    calling `self.glass.paint` from its `paintEvent`. It lives here so that
    chrome built on this class has it without asking.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.glass = glass.Glass(self)

    def mousePressEvent(self, event) -> None:
        event.accept()
