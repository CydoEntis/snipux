"""The panel the backdrop is chosen on."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QVBoxLayout

from ...annotate.rowbutton import RowButton
from ...backdrop import GROUNDS, LIMIT, Backdrop
from ...design import tokens
from ...popovers.sliders import style_slider
from ...popovers.surface import paint_menu
from ...toolbar import BarChrome
from ...winchrome import Switch, ui_font
from .swatch import GroundSwatch
from ...i18n import tr

_PAD = 14
_GAP = 10
_SWATCH_GAP = 6
_SLIDER_W = 96
_LABEL_PX = 12


class BackdropPanel(BarChrome):
    changed = Signal(object)        # the Backdrop
    removed = Signal()

    def __init__(self, backdrop: Backdrop, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._backdrop = backdrop
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD, _PAD, _PAD, _PAD)
        column.setSpacing(_PAD)
        column.addLayout(self._build_grounds())
        column.addLayout(self._build_shape())
        self._show()

    def _build_grounds(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(_SWATCH_GAP)
        self.swatches = {name: GroundSwatch(name) for name in GROUNDS}
        for swatch in self.swatches.values():
            swatch.picked.connect(self._on_ground)
            row.addWidget(swatch)
        return row

    def _build_shape(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(_GAP)
        self.padding = self._add_slider(row, tr("Room"), self._backdrop.padding)
        self.rounding = self._add_slider(row, tr("Corners"), self._backdrop.rounding)
        self.padding.valueChanged.connect(self._on_padding)
        self.rounding.valueChanged.connect(self._on_rounding)
        row.addWidget(_label(tr("Shadow")))
        self.shadow = Switch()
        self.shadow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shadow.setChecked(self._backdrop.shadow)
        self.shadow.toggled.connect(self._on_shadow)
        row.addWidget(self.shadow)
        row.addStretch()
        self.remove_button = RowButton(tr("Remove"), flat=True)
        self.remove_button.clicked.connect(self.removed)
        row.addWidget(self.remove_button)
        return row

    def _add_slider(self, row: QHBoxLayout, name: str, value: int) -> QSlider:
        slider = style_slider((0, LIMIT), self)
        slider.setFixedWidth(_SLIDER_W)
        slider.setValue(value)
        slider.setAccessibleName(name)
        row.addWidget(_label(name))
        row.addWidget(slider)
        return slider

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
        self._backdrop = replace(self._backdrop, **changes)
        self._show()
        self.changed.emit(self._backdrop)

    def _show(self) -> None:
        for name, swatch in self.swatches.items():
            swatch.set_selected(name == self._backdrop.ground)

    def paintEvent(self, event) -> None:
        paint_menu(self)


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setFont(ui_font(_LABEL_PX, 500))
    label.setMinimumWidth(QFontMetrics(label.font()).horizontalAdvance(text))
    label.setStyleSheet(f"color: {tokens.Win.TEXT_SECONDARY}; background: transparent;")
    return label
