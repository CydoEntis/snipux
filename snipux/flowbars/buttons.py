"""The plain controls of a bar: an icon button, and the rule between groups."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget

from snipux import design
from snipux.design import tokens

from .painting import paint_notch


class _Divider(QWidget):
    """The hairline between a bar's control groups."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        # Hyprland's recording-control placement hook targets this exact
        # frameless window after the fullscreen selection overlay closes.
        # Keep it stable and regex-safe; it is not user-facing chrome.
        self.setWindowTitle("snipux-recording-controls")
        self.setFixedSize(1, tokens.FlowMetric.DIVIDER_H)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # FlowMetric carries DIVIDER_H, not DIVIDER -- the colour lives on
        # FlowColor. `__dict__.get` does not search bases either, so this
        # always fell through to the hardcoded pair and only looked right by
        # coincidence: retune FlowColor.DIVIDER and every other divider in
        # the app would follow except this one.
        colour = design.color("DIVIDER")
        colour.setAlphaF(tokens.Color.DIVIDER_ALPHA)
        painter.fillRect(self.rect(), colour)
        painter.end()


class _IconButton(QWidget):
    """One 28px control: a glyph, a hover wash, and a click.

    Disabled is a *visible* state here rather than a hidden one, because the
    only thing that disables a control in this design is a platform that
    cannot do it -- Linux has no audio route at all -- and the handoff is
    explicit that the reason must be readable rather than the option
    vanishing.
    """

    clicked = pyqtSignal()

    def __init__(self, icon_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        metric = tokens.FlowMetric
        self.setFixedSize(metric.BTN, metric.BTN)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon_name = icon_name
        self._hovered = False
        self._enabled = True
        self._active = False
        self._notch = False
        self._readout = False

    def set_icon(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self.update()

    def set_notch(self, notch: bool) -> None:
        """Mark this as a control that opens a menu, with the stills bar's
        corner notch rather than a chevron: the chevron is a label's, and a
        bare glyph with one beside it is two controls' worth of width.
        """
        self._notch = notch
        self.update()

    def set_readout(self, readout: bool) -> None:
        """Show the glyph as a statement rather than a control: no hover, no
        notch, no click, and not greyed -- nothing is unavailable, there is
        just nothing to do.
        """
        self._readout = readout
        self.setCursor(
            Qt.CursorShape.ArrowCursor if readout else Qt.CursorShape.PointingHandCursor
        )
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        # Accepted even when disabled: this bar sits over a frozen overlay
        # that reads an unhandled press as the start of a drag, so letting
        # one through would start a selection behind the bar the user was
        # actually aiming at.
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if (
            not self._enabled
            or self._readout
            or event.button() != Qt.MouseButton.LeftButton
        ):
            return
        # Pressing a control then sliding off it is how a user says "no".
        if self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = tokens.FlowMetric

        if self._active:
            self._paint_wash(painter, "TOOL_ACTIVE_BG")
        elif self._hovered and self._enabled and not self._readout:
            self._paint_wash(painter, "ROW_HOVER_BG")

        if not self._enabled:
            token = "TOOL_DISABLED_FG"
        elif self._active:
            token = "TOOL_ACTIVE_FG"
        else:
            token = "TOOL_IDLE_FG"
        icon = design.icon(self._icon_name, design.flow_color(token))
        size = metric.ICON
        offset = (metric.BTN - size) / 2
        icon.paint(painter, round(offset), round(offset), size, size)
        if self._notch and not self._readout:
            paint_notch(painter, self.width(), self.height(), enabled=self._enabled)
        painter.end()

    def _paint_wash(self, painter: QPainter, token: str) -> None:
        radius = tokens.FlowMetric.BTN_RADIUS
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.flow_color(token))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
