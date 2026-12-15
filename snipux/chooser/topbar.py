"""The bar itself: the Screenshot/Record switch, the capture dropdown's
button and Close."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.rail import RailButton, Surface, motion, style

_TRACK_PAD = 2
_TRACK_RADIUS = 10
_THUMB_RADIUS = 8
_SLIDE_MS = 220
_CLOSE_GAP = 6


class _KindButton(RailButton):
    """One side of the switch. No ground of its own: the highlight under it
    is the switch's, and slides."""

    def __init__(self, kind: str, icon: str, tip: str, key: str, parent=None):
        super().__init__(icon, tip, key, parent=parent)
        self.kind = kind

    def set_chosen(self, chosen: bool) -> None:
        self.set_on(chosen)
        # Red, so a recording is obvious before anything is dragged.
        red = chosen and self.kind == "record"
        lit = style.colour("icon_hover") if chosen else None
        self.set_icon(self.icon_name, style.colour("record_icon") if red else lit)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_content(painter, QRectF(self.rect()), self.content_colour())
        painter.end()


class KindSwitch(QWidget):
    """Screenshot or Record, on a dark track."""

    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stills = _KindButton("stills", "shot", tr("Screenshot"), "S", self)
        self.record = _KindButton("record", "video", tr("Record"), "R", self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(_TRACK_PAD, _TRACK_PAD, _TRACK_PAD, _TRACK_PAD)
        layout.setSpacing(0)
        for button in (self.stills, self.record):
            layout.addWidget(button)
            button.clicked.connect(self._on_clicked)
        self.setFixedSize(layout.sizeHint())
        # How far the highlight has got: 0 under Screenshot, 1 under Record.
        self.position = 0.0
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(_SLIDE_MS)
        self._slide.valueChanged.connect(self._move_thumb)

    def set_kind(self, kind: str) -> None:
        self.stills.set_chosen(kind == "stills")
        self.record.set_chosen(kind == "record")
        end = 1.0 if kind == "record" else 0.0
        if not self.isVisible():
            self._slide.stop()
            self._move_thumb(end)
        elif end != self.position:
            motion.run(self._slide, self.position, end)

    def _on_clicked(self) -> None:
        self.picked.emit(self.sender().kind)

    def _move_thumb(self, position: float) -> None:
        self.position = position
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.colour("track"))
        painter.drawRoundedRect(QRectF(self.rect()), _TRACK_RADIUS, _TRACK_RADIUS)
        thumb = QRectF(self.stills.geometry())
        thumb.translate(self.position * (self.record.x() - self.stills.x()), 0)
        painter.setBrush(style.colour("button_on"))
        painter.drawRoundedRect(thumb, _THUMB_RADIUS, _THUMB_RADIUS)
        painter.end()


class ChooserRow(Surface):
    """The top bar: kind, what to capture, Close."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tip_side = "below"
        self.kind_switch = self.add(KindSwitch(self))
        self.add_gap()
        self.area = self.add(
            RailButton("region", tr("What to capture"), label=" ", chevron="down", parent=self)
        )
        self.area.icon_colour = style.colour("label")
        self.hide_button = self.add(RailButton("hide", tr("Hide sensitive"), parent=self))
        self.add_gap(_CLOSE_GAP)
        self.close_button = self.add(RailButton("close", tr("Close"), "Esc", parent=self))
        self.hide()

    @property
    def stills(self) -> RailButton:
        return self.kind_switch.stills

    @property
    def record(self) -> RailButton:
        return self.kind_switch.record

    def show_choices(
        self, kind: str, glyph: str, mode: str, delay: str, *, instant: bool = False,
    ) -> None:
        self.kind_switch.set_kind(kind)
        label = tokens.mode_label(mode)
        if delay != tokens.DELAY_DEFAULT:
            # The delay lives in Settings, and one that is set has to be
            # seen without opening it.
            label = f"{label} · {delay}"
        if instant:
            # Letting go finishes the snip, which is no surprise if it says so.
            label = f"{label} · {tr('Instant')}"
        self.area.set_icon(glyph, style.colour("label"))
        self.area.set_label(label)
        self.fit()

    def show_hide_sensitive(self, on: bool, tip: str, reason: str | None) -> None:
        """Greyed with `reason` where it cannot apply, rather than hidden, so a
        missing feature is not taken for a broken one."""
        self.hide_button.set_on(on)
        self.hide_button.setEnabled(reason is None)
        self.hide_button.set_tip(reason or tip)

    def fit(self) -> None:
        """Now, not on Qt's next layout pass: the bar is centred by its
        width."""
        self.row.invalidate()
        self.row.activate()
        self.resize(self.sizeHint())
