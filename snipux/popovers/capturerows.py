"""The capture-mode popover's rows."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from snipux import design
from snipux.i18n import tr


def _font(family: str, size: float, weight: int) -> QFont:
    font = QFont(family)
    font.setPixelSize(round(size))
    font.setWeight(QFont.Weight(weight))
    return font


class _Row(QPushButton):
    """What the popover's two kinds of row share: a flat button whose content
    is a layout of labels no press stops at, over a wash it paints itself.

    Hand-painted because a hovered *and* selected row needs the hover fill to
    win, which a stylesheet's static rule can't express.
    """

    _ICON_SIZE = 16
    _GAP = 10
    # A prose-only literal from the spec's "hover `#ffffff` at 9%" -- not a
    # tokens.Color entry, the convention `_ToolPill._BG_ALPHA` already follows
    # for a one-off fill no other control shares.
    _HOVER_BG_ALPHA = 0.09

    def __init__(self, parent=None):
        super().__init__(parent)
        # Keys belong to the overlay -- see CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setStyleSheet("QPushButton { border: none; background: transparent; }")

    def _build_layout(self) -> QHBoxLayout:
        metric = design.tokens.Metric
        layout = QHBoxLayout(self)
        layout.setContentsMargins(
            metric.MENU_ROW_PAD_H,
            metric.MENU_ROW_PAD_V,
            metric.MENU_ROW_PAD_H,
            metric.MENU_ROW_PAD_V,
        )
        layout.setSpacing(self._GAP)
        return layout

    def _build_label(
        self, text: str = "", font: QFont | None = None, colour: QColor | None = None
    ) -> QLabel:
        label = QLabel(text, self)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if font is not None:
            label.setFont(font)
        if colour is not None:
            label.setStyleSheet(f"color: {colour.name()};")
        return label

    def sizeHint(self) -> QSize:
        # QPushButton.sizeHint() sizes off `self.text()`/`self.icon()` --
        # both unused here, since the content lives in the child layout, so
        # the base implementation falls back to a near-empty placeholder
        # height regardless of what is actually painted. That's what SNX-75
        # found: a row measured 48x12 against the ~45px a 12.5px name over an
        # 11px note plus 8px top/bottom padding actually needs, so the
        # popover's QVBoxLayout gave it almost no height and the whole menu
        # collapsed -- the same class of bug SNX-59 fixed for `_PillButton`.
        # The child layout already knows the true height, from the fonts its
        # labels actually render in.
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _paint_wash(self, alpha: float) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor("#ffffff")
        bg.setAlphaF(alpha)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        metric = design.tokens.Metric
        painter.drawRoundedRect(
            QRectF(self.rect()), metric.MENU_ROW_RADIUS, metric.MENU_ROW_RADIUS
        )
        painter.end()


class _CaptureModeRow(_Row):
    """One row of the popover: glyph, a two-line label/note, and a check
    mark for whichever mode is currently selected, per the spec's rows
    bullet.
    """

    _CHECK_SIZE = 15
    _LABEL_GAP = 2
    # The spec's "Selected row background `#ffffff` at 8%".
    _SELECTED_BG_ALPHA = 0.08

    def __init__(self, mode_label: str, icon_name: str, note: str, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._selected = False
        self._bg_alpha: float | None = None

        layout = self._build_layout()
        self._icon_label = self._build_label()
        layout.addWidget(self._icon_label)
        layout.addLayout(self._build_text_column(mode_label, note), 1)
        self._check = self._build_label()
        self._check.setPixmap(
            design.icon("check", design.color("ACCENT")).pixmap(
                self._CHECK_SIZE, self._CHECK_SIZE
            )
        )
        self._check.setVisible(False)
        layout.addWidget(self._check)
        self._refresh()

    def _build_text_column(self, mode_label: str, note: str) -> QVBoxLayout:
        family = design.font_families().ui
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(self._LABEL_GAP)
        self._label = self._build_label(
            mode_label, _font(family, *design.tokens.Font.MENU_LABEL)
        )
        column.addWidget(self._label)
        column.addWidget(
            self._build_label(
                note, _font(family, *design.tokens.Font.MENU_NOTE), design.color("TEXT_MUTED")
            )
        )
        return column

    @property
    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        """Mark this row as the current capture mode -- the check glyph and
        the `ICON_ACTIVE` label/icon colour both follow `_selected`, per
        the spec's "a check glyph... for the selected row."
        """
        self._selected = selected
        self._refresh()

    def _refresh(self, hovered: bool | None = None) -> None:
        if hovered is None:
            hovered = self.underMouse()
        # Hover wins over the selected fill when both apply -- every row,
        # including the current mode's own, still needs to read as
        # clickable while the pointer is over it.
        if hovered:
            self._bg_alpha = self._HOVER_BG_ALPHA
        elif self._selected:
            self._bg_alpha = self._SELECTED_BG_ALPHA
        else:
            self._bg_alpha = None

        fg = design.color("ICON_ACTIVE") if self._selected else design.color("ICON_IDLE")
        self._label.setStyleSheet(f"color: {fg.name()};")
        self._icon_label.setPixmap(
            design.icon(self._icon_name, fg).pixmap(self._ICON_SIZE, self._ICON_SIZE)
        )
        self._check.setVisible(self._selected)
        self.update()

    def enterEvent(self, event) -> None:
        self._refresh(hovered=True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._refresh(hovered=False)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        if self._bg_alpha is not None:
            self._paint_wash(self._bg_alpha)


class _DelayRow(_Row):
    """The popover's delay row: a timer glyph, the word "Delay", and the
    current value right-aligned -- per the spec's "Delay" paragraph. No
    selected state (unlike `_CaptureModeRow`): the row itself *is* the
    control, and there is nothing else in the popover it could read as
    selected relative to.
    """

    # "mono 11.5px `#8f9689`" -- the closest tokens.Font entry, MENU_NOTE,
    # is 11.0px and already spoken for by the mode rows' own notes, so this
    # stays a local literal.
    _VALUE_PX = 11.5
    _VALUE_WEIGHT = 400

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hovered = False
        families = design.font_families()
        layout = self._build_layout()
        icon_label = self._build_label()
        icon_label.setPixmap(
            design.icon("timer", design.color("ICON_IDLE")).pixmap(
                self._ICON_SIZE, self._ICON_SIZE
            )
        )
        layout.addWidget(icon_label)
        label = self._build_label(
            tr("Delay"),
            _font(families.ui, *design.tokens.Font.MENU_LABEL),
            design.color("ICON_IDLE"),
        )
        layout.addWidget(label, 1)
        self._value = self._build_label(
            font=_font(families.mono, self._VALUE_PX, self._VALUE_WEIGHT),
            colour=design.color("TEXT_MUTED"),
        )
        layout.addWidget(self._value)

    def set_value(self, text: str) -> None:
        self._value.setText(design.tokens.delay_label(text))

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        if self._hovered:
            self._paint_wash(self._HOVER_BG_ALPHA)


class _MenuSeparator(QWidget):
    """The 1px rule between the mode rows and the delay row, per the
    spec's "a 1px `#ffffff` 10% separator with 5px/4px margins." A fixed-
    height widget that paints its line inset from its own edges, mirroring
    how `_Divider` fixes its own size rather than leaning on layout
    margins for a hairline.
    """

    _MARGIN_V = 5
    _MARGIN_H = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._MARGIN_V * 2 + 1)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        # BAR_BORDER is the same #ffffff/10% pair the spec's separator
        # uses -- reused rather than re-typed, the same precedent
        # FloatingBar._build_save_button already sets for BAR_BORDER.
        painter.fillRect(
            self._MARGIN_H,
            self._MARGIN_V,
            self.width() - 2 * self._MARGIN_H,
            1,
            design.color("BAR_BORDER"),
        )
        painter.end()
