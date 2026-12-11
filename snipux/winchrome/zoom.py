"""The zoom control over an editor's canvas."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..design import tokens
from ..i18n import tr
from .fonts import mono_font


class _ZoomStep(QLabel):
    """One end of the zoom cluster -- the "−" or the "+" -- as a real hit
    target.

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
        self._enabled_look = True
        self._restyle()

    def set_enabled_look(self, enabled: bool) -> None:
        """Dim at the end of the range, so a click that cannot do anything
        does not look like one that can."""
        if enabled == self._enabled_look:
            return
        self._enabled_look = enabled
        self._restyle()

    def _restyle(self) -> None:
        colour = tokens.Win.TEXT_SECONDARY if self._enabled_look else tokens.Win.TEXT_FAINT
        self.setStyleSheet(f"background: transparent; border: none; color: {colour};")

    def mousePressEvent(self, event) -> None:
        # Emitted even when dimmed: the canvas clamps, and swallowing the
        # click here would mean two places deciding what the limits are.
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            return
        super().mousePressEvent(event)


class ZoomBadge(QWidget):
    """An editor canvas's zoom cluster: minus / percentage / plus,
    `WinMetric.ZOOM_STEPS` (60-160% in steps of 20).

    This was a plain label -- the "−" and "+" were characters inside one
    QLabel's text with nothing behind them. `ImageCanvas.set_zoom()` was
    fully implemented, clamping to the same range and rescaling the marks
    along with the image, and *nothing in the app ever called it*: the
    control the handoff specifies as interactive read "100%" and did
    nothing at any point in the window's life.

    Three children rather than one label hit-tested by x: the glyphs are
    the hit targets, so they may as well *be* the widgets, and a mono
    font's advance width stops being load-bearing for whether a click
    lands.
    """

    zoomChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        low, high, step = tokens.WinMetric.ZOOM_STEPS
        self._low, self._high, self._step = low, high, step
        self._zoom = 100

        # A plain QWidget paints no stylesheet background without this.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setObjectName("zoom")
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(
            "QWidget#zoom { background: #1b1c20; border-radius: 8px;"
            " border: 1px solid rgba(255, 255, 255, 0.09); }"
        )

        self._minus = _ZoomStep("−", self)
        self._minus.setAccessibleName(tr("Zoom out"))
        self._percent = QLabel(self)
        self._percent.setFont(mono_font(11.5))
        self._percent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._percent.setStyleSheet(
            f"background: transparent; border: none; color: {tokens.Win.TEXT_SECONDARY};"
        )
        self._plus = _ZoomStep("+", self)
        self._plus.setAccessibleName(tr("Zoom in"))

        row = QHBoxLayout(self)
        row.setContentsMargins(11, 0, 11, 0)
        row.setSpacing(12)
        row.addWidget(self._minus)
        row.addWidget(self._percent)
        row.addWidget(self._plus)

        self._minus.clicked.connect(lambda: self._nudge(-self._step))
        self._plus.clicked.connect(lambda: self._nudge(self._step))
        self._sync()

    @property
    def zoom(self) -> int:
        return self._zoom

    def set_zoom(self, percent: int) -> None:
        """Adopt `percent` without emitting -- for following the canvas,
        which is the authority on what the zoom actually clamped to."""
        self._zoom = max(self._low, min(percent, self._high))
        self._sync()

    def _nudge(self, delta: int) -> None:
        target = max(self._low, min(self._zoom + delta, self._high))
        if target == self._zoom:
            return
        self._zoom = target
        self._sync()
        self.zoomChanged.emit(target)

    def _sync(self) -> None:
        self._percent.setText(f"{self._zoom}%")
        self._minus.set_enabled_look(self._zoom > self._low)
        self._plus.set_enabled_look(self._zoom < self._high)
        self.adjustSize()
