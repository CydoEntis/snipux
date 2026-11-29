"""The row's controls: the kind pair, the mode chip and the destination, with
the well and the rule that group them."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLayout, QWidget

from snipux import design
from snipux.design import tokens

from .painting import chooser_font, draw_icon, text_advance
from .surface import _Surface


class _KindButton(_Surface):
    """One side of the stills/record pair.

    The two are a pair of buttons in a well rather than a switch, because a
    switch's knob says on/off and not on/off *what*. Both are glyphs of the
    thing they make -- a camera and a camcorder -- rather than the handoff's
    filled circle for record: a dot beside a camera says "on", not "a video"
    (bars/divergences.md 25).
    """

    picked = pyqtSignal(str)

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._active = False
        self.setFixedSize(tokens.BarMetric.BTN, tokens.BarMetric.BTN)
        self.setToolTip(tokens.KIND_TOOLTIP[kind])
        # What the hint pill shows beside the tooltip's words.
        self.hint_glyph = "record" if kind == "record" else "camera"

    def is_active(self) -> bool:
        return self._active

    def set_active(self, active: bool) -> None:
        self._active = bool(active)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._released_inside(event):
            self.picked.emit(self.kind)

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        recording = self.kind == "record"
        if self._active:
            fill = design.bar_color("REC_ON_BG" if recording else "KIND_ON_BG")
            foreground = design.bar_color("REC_ON_FG" if recording else "KIND_ON_FG")
        else:
            fill = design.bar_color("KIND_HOVER_BG") if self._hovered else None
            foreground = design.bar_color("FLAG_OFF_FG")
        rect = QRectF(self.rect())
        if fill is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, metric.WELL_BTN_RADIUS, metric.WELL_BTN_RADIUS)
        offset = (metric.BTN - metric.ICON) / 2
        draw_icon(
            painter,
            "camcorder" if recording else "camera",
            foreground,
            offset,
            offset,
            metric.ICON,
        )
        painter.end()


class _Well(QWidget):
    """A recessed group: the kind pair, and the two flags.

    Deliberate, per the handoff: inside a well an unlit icon reads as off,
    where a bare unlit icon reads as a button nobody has pressed yet.
    Presses on its padding are not swallowed here; they reach the row, which
    swallows them.
    """

    def __init__(self, *children: QWidget, parent=None):
        super().__init__(parent)
        metric = tokens.BarMetric
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.WELL_PAD, metric.WELL_PAD, metric.WELL_PAD, metric.WELL_PAD
        )
        layout.setSpacing(metric.WELL_GAP)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        for child in children:
            layout.addWidget(child)

    def paintEvent(self, event) -> None:
        radius = tokens.BarMetric.WELL_RADIUS
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(design.bar_color("WELL_BG"))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        painter.end()


class _ModeChip(_Surface):
    """Mode: the row's only labelled control, because it is the only
    decision re-made every snip. The active mode's glyph in the soft
    accent, its name, and a chevron for the menu it opens.
    """

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._glyph = "crop"
        self._label = ""
        self._open = False
        self.setFixedHeight(tokens.BarMetric.BTN)
        self.setToolTip(tokens.MODE_CHIP_TOOLTIP)

    @property
    def label(self) -> str:
        return self._label

    @property
    def glyph(self) -> str:
        return self._glyph

    def set_content(self, glyph: str, label: str) -> None:
        metric = tokens.BarMetric
        self._glyph, self._label = glyph, label
        self.setFixedWidth(
            2 * metric.BORDER + metric.CHIP_PAD_L + metric.CHIP_ICON + metric.CHIP_GAP
            + text_advance(label, tokens.BarFont.CHIP)
            + metric.CHIP_GAP + metric.CHEVRON + metric.CHIP_PAD_R
        )
        self.update()

    def is_open(self) -> bool:
        return self._open

    def set_open(self, is_open: bool) -> None:
        self._open = bool(is_open)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._released_inside(event):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._open or self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(design.bar_color("ROW_HOVER_BG"))
            painter.drawRoundedRect(rect, metric.BTN_RADIUS, metric.BTN_RADIUS)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # The open chip is visibly the source of the menu under it.
        painter.setPen(design.bar_color("CHIP_BORDER_OPEN" if self._open else "BAR_BORDER"))
        painter.drawRoundedRect(rect, metric.BTN_RADIUS, metric.BTN_RADIUS)

        self._paint_content(painter)
        painter.end()

    def _paint_content(self, painter: QPainter) -> None:
        metric = tokens.BarMetric
        x = metric.BORDER + metric.CHIP_PAD_L
        draw_icon(
            painter, self._glyph, design.bar_color("ACCENT_SOFT"),
            x, (self.height() - metric.CHIP_ICON) / 2, metric.CHIP_ICON,
        )
        x += metric.CHIP_ICON + metric.CHIP_GAP
        painter.setFont(chooser_font(tokens.BarFont.CHIP))
        painter.setPen(design.bar_color("CHIP_FG"))
        painter.drawText(
            QRectF(x, 0, self.width() - x, self.height()),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._label,
        )
        draw_icon(
            painter, "chevron", design.bar_color("ROW_NOTE_FG"),
            self.width() - metric.BORDER - metric.CHIP_PAD_R - metric.CHEVRON,
            (self.height() - metric.CHEVRON) / 2, metric.CHEVRON,
        )


class _Divider(QWidget):
    """The rule between what to capture and what happens to it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        metric = tokens.BarMetric
        self.setFixedSize(2 * metric.DIVIDER_MARGIN + 1, metric.BTN)

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.fillRect(
            QRectF(
                metric.DIVIDER_MARGIN, (self.height() - metric.DIVIDER_H) / 2, 1, metric.DIVIDER_H
            ),
            design.bar_color("DIVIDER"),
        )
        painter.end()


class _DestinationButton(_Surface):
    """What happens after the capture: an icon, no label. A click cycles to
    the next destination and the tooltip names the current one. The stills
    bar's split button restates it a moment later, so the row need not.
    """

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._glyph = "copy"
        self.setFixedSize(tokens.BarMetric.BTN, tokens.BarMetric.BTN)

    @property
    def glyph(self) -> str:
        return self._glyph

    @property
    def hint_glyph(self) -> str:
        return self._glyph

    def set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._released_inside(event):
            self.clicked.emit()

    def paintEvent(self, event) -> None:
        metric = tokens.BarMetric
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(design.bar_color("CONTROL_HOVER_BG"))
            painter.drawRoundedRect(rect, metric.BTN_RADIUS, metric.BTN_RADIUS)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.bar_color("BAR_BORDER"))
        painter.drawRoundedRect(rect, metric.BTN_RADIUS, metric.BTN_RADIUS)
        offset = (metric.BTN - metric.ICON) / 2
        draw_icon(
            painter, self._glyph,
            design.bar_color("CONTROL_HOVER_FG" if self._hovered else "TOOL_IDLE_FG"),
            offset, offset, metric.ICON,
        )
        painter.end()
