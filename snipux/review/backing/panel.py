"""The pop-up the backdrop is chosen on, over its button in the footer."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget

from ...backdrop import GROUNDS, MOST_PADDING, MOST_ROUNDING, Backdrop
from ...i18n import tr
from ...winchrome import Switch, ui_font
from ..toolrail import panel
from ..toolrail.sizerow import accent_slider
from .swatch import GroundSwatch

_WIDTH = 288
_PAD = 12
_GAP = 12
_CARET = 7
_LABEL_W = 62
_VALUE_W = 40
_CHECK_CSS = (
    "QCheckBox { background: transparent; }"
    "QCheckBox::indicator { width: 13px; height: 13px; border-radius: 4px;"
    " border: 1px solid #6f747c; }"
    f"QCheckBox::indicator:checked {{ background: {panel.ACCENT}; border-color: {panel.ACCENT}; }}"
)


class BackdropPanel(panel.Panel):
    """A view: what is chosen on it is reported, and `show_state` is how it
    is told what is."""

    changed = Signal(object)        # the Backdrop
    switched = Signal(bool)
    alwaysChanged = Signal(bool)

    def __init__(self, backdrop: Backdrop, always: bool, parent: QWidget):
        super().__init__(parent)
        self._backdrop = backdrop
        self._caret_x = _WIDTH / 2
        self.setFixedWidth(_WIDTH)
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD, _PAD, _PAD, _PAD + _CARET)
        column.setSpacing(_GAP)
        column.addLayout(self._build_header())
        column.addLayout(self._build_grounds())
        column.addLayout(self._build_sliders())
        column.addWidget(_rule())
        column.addLayout(self._build_always(always))
        column.addWidget(_label(tr("Copy and Save include it while it's on."), panel.MUTED, 11))
        self.show_state(backdrop, on=False)

    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        title = _label(tr("Backdrop"), panel.TEXT, 13, 600)
        row.addWidget(title, 1)
        self.switch = _switch(tr("Backdrop"))
        self.switch.clicked.connect(self.switched)
        row.addWidget(self.switch)
        return row

    def _build_grounds(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        self.swatches = {name: GroundSwatch(name) for name in GROUNDS}
        for swatch in self.swatches.values():
            swatch.picked.connect(self._on_ground)
            row.addWidget(swatch)
        return row

    def _build_sliders(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.setSpacing(_GAP)
        self.padding, self._padding_value = self._add_slider(column, tr("Padding"), MOST_PADDING)
        self.rounding, self._rounding_value = self._add_slider(
            column, tr("Corners"), MOST_ROUNDING
        )
        self.padding.valueChanged.connect(self._on_padding)
        self.rounding.valueChanged.connect(self._on_rounding)
        row = QHBoxLayout()
        row.addWidget(_label(tr("Shadow"), panel.MUTED), 1)
        self.shadow = _switch(tr("Shadow"))
        self.shadow.clicked.connect(self._on_shadow)
        row.addWidget(self.shadow)
        column.addLayout(row)
        return column

    def _add_slider(self, column: QVBoxLayout, name: str, most: int) -> tuple[QSlider, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = _label(name, panel.MUTED)
        label.setMinimumWidth(_LABEL_W)
        slider = accent_slider()
        slider.setRange(0, most)
        slider.setAccessibleName(name)
        value = _label("", panel.MUTED)
        value.setFixedWidth(_VALUE_W)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(label)
        row.addWidget(slider, 1)
        row.addWidget(value)
        column.addLayout(row)
        return slider, value

    def _build_always(self, always: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(9)
        text = tr("Add this backdrop to every new capture")
        self.always = QCheckBox()
        self.always.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.always.setStyleSheet(_CHECK_CSS)
        self.always.setAccessibleName(text)
        self.always.setChecked(always)
        self.always.clicked.connect(self.alwaysChanged)
        label = _label(text, panel.TEXT)
        label.setWordWrap(True)
        row.addWidget(self.always, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(label, 1)
        return row

    # -- choosing --------------------------------------------------------

    def _on_ground(self, name: str) -> None:
        self._change(ground=name)

    def _on_padding(self, value: int) -> None:
        self._change(padding=value)

    def _on_rounding(self, value: int) -> None:
        self._change(rounding=value)

    def _on_shadow(self, on: bool) -> None:
        self._change(shadow=on)

    def _change(self, **changes) -> None:
        self.changed.emit(replace(self._backdrop, **changes))

    def show_state(self, backdrop: Backdrop, *, on: bool) -> None:
        self._backdrop = backdrop
        self.switch.setChecked(on)
        self.shadow.setChecked(backdrop.shadow)
        for name, swatch in self.swatches.items():
            swatch.set_selected(name == backdrop.ground)
        for slider, readout, value in (
            (self.padding, self._padding_value, backdrop.padding),
            (self.rounding, self._rounding_value, backdrop.rounding),
        ):
            # Quietly: this is the pop-up catching up, not the user.
            blocked = slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(blocked)
            readout.setText(f"{value}px")

    # -- where it is -------------------------------------------------------

    def fitted_height(self) -> int:
        self.layout().activate()
        return self.layout().totalHeightForWidth(_WIDTH)

    def point_at(self, x: float) -> None:
        """Put the caret at `x`, in this pop-up's coordinates."""
        self._caret_x = max(16.0, min(x, _WIDTH - 16.0))
        self.update()

    def outline(self) -> QPainterPath:
        body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5 - _CARET)
        path = QPainterPath()
        path.addRoundedRect(body, panel.RADIUS, panel.RADIUS)
        caret = QPainterPath(QPointF(self._caret_x - _CARET, body.bottom() - 1))
        caret.lineTo(self._caret_x, body.bottom() + _CARET)
        caret.lineTo(self._caret_x + _CARET, body.bottom() - 1)
        caret.closeSubpath()
        return path.united(caret)


def _label(text: str, colour: str, size: float = 12, weight: int = 400) -> QLabel:
    label = QLabel(text)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour}; background: transparent;")
    return label


def _switch(name: str) -> Switch:
    switch = Switch()
    switch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    switch.setAccessibleName(name)
    return switch


def _rule() -> QWidget:
    rule = QWidget()
    rule.setFixedHeight(1)
    rule.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    rule.setStyleSheet("background: rgba(255, 255, 255, 0.09);")
    return rule
