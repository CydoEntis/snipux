"""The text the watermark stamps, and how it looks."""

from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ....shapes import Watermark
from ... import kit
from ...page import Page
from .colours import ColourSwatches


class _FlatToggleRow(kit.ToggleRow):
    """A `ToggleRow` inside a column of a card: no padding of its own, and
    the toggle stays beside the words however narrow the column is."""

    def __init__(self, name: str, note: str, on: bool):
        super().__init__(name, note, on)
        self.layout().setContentsMargins(0, 0, 0, 0)

    def resizeEvent(self, event) -> None:
        QWidget.resizeEvent(self, event)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, super().minimumSizeHint().height())


class WatermarkText(QWidget):
    """`restyled` says the mark looks different now."""

    restyled = Signal()

    def __init__(self, page: Page):
        super().__init__()
        self.page = page
        config_dir = page.config_dir
        self.field = kit.TextField(
            setup_desktop.load_watermark_text(config_dir),
            placeholder=tr("Your name, a team, a project"),
            name=tr("Watermark text"),
        )
        self.field.setMaxLength(tokens.WatermarkMetric.TEXT_MAX_CHARS)
        self.colour = ColourSwatches(
            tokens.WATERMARK_SWATCHES,
            setup_desktop.load_watermark_color(config_dir),
            tr("Watermark colour"),
        )
        self.font_choice = _font_choice(setup_desktop.load_watermark_font(config_dir))
        self.backing = _FlatToggleRow(
            tr("Dark box behind the text"),
            tr("Off, the text gets a thin edge instead."),
            setup_desktop.load_watermark_backing(config_dir),
        )
        self._connect()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.addWidget(_labelled(tr("Text"), self.field))
        column.addWidget(_labelled(tr("Colour"), self.colour))
        column.addWidget(_labelled(tr("Font"), self.font_choice))
        column.addWidget(self.backing)

    def mark(self) -> Watermark:
        return Watermark(
            corner="br",
            opacity=100,
            text=self.field.text() or self.field.placeholderText(),
            color=QColor(self.colour.value()),
            font_family=self.font_choice.value() or "",
            backing=self.backing.value(),
        )

    def _connect(self) -> None:
        self.field.changed.connect(lambda text: self.page.save_later("watermark_text", text))
        self.field.textChanged.connect(lambda _text: self.restyled.emit())
        for control, name in (
            (self.colour, "watermark_color"),
            (self.font_choice, "watermark_font"),
            (self.backing, "watermark_backing"),
        ):
            self.page.bind(control, name)
            control.changed.connect(lambda _value: self.restyled.emit())


def _labelled(text: str, control: QWidget) -> QWidget:
    widget = QWidget()
    column = QVBoxLayout(widget)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(6)
    column.addWidget(kit.label(text))
    column.addWidget(control)
    return widget


def _font_choice(current: str) -> kit.Dropdown:
    """Every installed family, after the app's own."""
    families = sorted(
        {f for f in QFontDatabase.families() if not QFontDatabase.isPrivateFamily(f)},
        key=str.casefold,
    )
    # A family saved on a machine that no longer has it still shows, so
    # opening Settings never quietly swaps it for something else.
    if current and current not in families:
        families.insert(0, current)
    options = [("", tokens.WATERMARK_FONT_DEFAULT_LABEL)]
    options += [(family, family) for family in families]
    dropdown = kit.Dropdown(options, current, tr("Watermark font"))
    # Or hundreds of families open as one list the height of the screen.
    dropdown.setStyleSheet("QComboBox { combobox-popup: 0; }")
    dropdown.setMaxVisibleItems(16)
    dropdown.setSizeAdjustPolicy(
        kit.Dropdown.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    return dropdown
