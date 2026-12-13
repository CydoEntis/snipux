"""The zoom control over an editor's canvas."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..design import tokens
from ..i18n import tr
from .fonts import mono_font



class _ZoomStep(QLabel):
    """A part of the zoom cluster that does something when clicked -- the
    "−", the percentage, the "+" and "Fit".

    A QLabel rather than a QPushButton so the cluster keeps the badge's
    flat look with no per-button chrome to override; the interactivity it
    was missing is the `clicked` signal and the pointing-hand cursor, not
    a frame.
    """

    clicked = Signal()

    def __init__(self, glyph: str, parent: QWidget | None = None):
        super().__init__(glyph, parent)
        self.setFont(mono_font(11.5))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._colour = ""
        self.set_enabled_look(True)

    @property
    def _enabled_look(self) -> bool:
        return self._colour != tokens.Win.TEXT_FAINT

    def set_enabled_look(self, enabled: bool) -> None:
        """Dim at the end of the range, so a click that cannot do anything
        does not look like one that can."""
        self._show_in(tokens.Win.TEXT_SECONDARY if enabled else tokens.Win.TEXT_FAINT)

    def set_on_look(self, on: bool) -> None:
        """In the accent while it is what the canvas is doing."""
        self._show_in(tokens.Color.ACCENT if on else tokens.Win.TEXT_SECONDARY)

    def _show_in(self, colour: str) -> None:
        if colour == self._colour:
            return
        self._colour = colour
        self.setStyleSheet(f"background: transparent; border: none; color: {colour};")

    def mousePressEvent(self, event) -> None:
        # Emitted even when dimmed: the canvas clamps, and swallowing the
        # click here would mean two places deciding what the limits are.
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            return
        super().mousePressEvent(event)


class ZoomBadge(QWidget):
    """An editor canvas's zoom cluster: minus / percentage / plus / Fit.

    The percentage is the real one -- 100% is one of the picture's pixels
    to one logical pixel -- fitted or not, so a fitted picture says how
    big it really is. The minus and the plus go to the next of
    `WinMetric.ZOOM_STOPS`, which has 100% among them. A click on the
    percentage goes to 100% from the fit, and back to the fit from any
    zoom chosen by hand.

    The badge decides nothing: it asks (`zoomChanged`, `fitRequested`), and
    shows what the canvas did (`show_zoom`), the canvas being the authority
    on what a zoom clamped to and on what fitting means at its size.
    """

    # A zoom chosen by hand, in percent.
    zoomChanged = Signal(int)
    fitRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._stops = tokens.WinMetric.ZOOM_STOPS
        self._zoom = 100
        self._fitted = True

        # A plain QWidget paints no stylesheet background without this.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setObjectName("zoom")
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(
            "QWidget#zoom { background: #1b1c20; border-radius: 8px;"
            " border: 1px solid rgba(255, 255, 255, 0.09); }"
        )
        self._build_parts()
        self._sync()

    def _build_parts(self) -> None:
        self._minus = _ZoomStep("−", self)
        self._minus.setAccessibleName(tr("Zoom out"))
        self._percent = _ZoomStep("", self)
        self._plus = _ZoomStep("+", self)
        self._plus.setAccessibleName(tr("Zoom in"))
        self._fit = _ZoomStep(tr("Fit"), self)
        self._fit.setToolTip(_fit_tip())
        self._fit.setAccessibleName(_fit_tip())

        row = QHBoxLayout(self)
        row.setContentsMargins(11, 0, 11, 0)
        row.setSpacing(12)
        for part in (self._minus, self._percent, self._plus, self._fit):
            row.addWidget(part)

        self._minus.clicked.connect(lambda: self._step(-1))
        self._plus.clicked.connect(lambda: self._step(1))
        self._percent.clicked.connect(self._toggle_actual_size)
        self._fit.clicked.connect(self.fitRequested)

    @property
    def zoom(self) -> int:
        return self._zoom

    @property
    def fitted(self) -> bool:
        return self._fitted

    def show_zoom(self, percent: int, fitted: bool) -> None:
        """Follow the canvas, without asking it for anything."""
        self._zoom, self._fitted = percent, fitted
        self._sync()

    def _step(self, direction: int) -> None:
        if direction > 0:
            further = [stop for stop in self._stops if stop > self._zoom]
        else:
            further = [stop for stop in reversed(self._stops) if stop < self._zoom]
        if further:
            self.zoomChanged.emit(further[0])

    def _toggle_actual_size(self) -> None:
        if self._fitted:
            self.zoomChanged.emit(100)
        else:
            self.fitRequested.emit()

    def _sync(self) -> None:
        self._percent.setText(f"{self._zoom}%")
        self._percent.setToolTip(tr("Actual size (Ctrl+1)") if self._fitted else _fit_tip())
        self._minus.set_enabled_look(self._zoom > self._stops[0])
        self._plus.set_enabled_look(self._zoom < self._stops[-1])
        self._fit.set_on_look(self._fitted)
        self.adjustSize()


def _fit_tip() -> str:
    return tr("Fit to the window (Ctrl+0)")
