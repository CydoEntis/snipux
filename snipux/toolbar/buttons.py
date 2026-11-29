"""The bar's plain controls: the icon buttons, the labelled pills and the rules
between groups of them."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from snipux import design

from .notch import _Notch


def _filled(fill: QColor) -> str:
    """A borderless button's style, filled with `fill`."""
    return (
        "QPushButton { border: none; border-radius: %dpx;"
        " background: rgba(%d, %d, %d, %s); }"
        % (
            design.tokens.BarMetric.BTN_RADIUS,
            fill.red(),
            fill.green(),
            fill.blue(),
            fill.alphaF(),
        )
    )


class _IconButton(QPushButton):
    """One 28px icon button in the stills bar: a tool slot, undo, redo,
    clear or copy. A real `QPushButton`, not a rectangle painted by some
    ancestor's paintEvent, so its tooltip and click handling come for free.

    Idle/hover/active/disabled/danger-hover each recolour the glyph itself,
    not just the background, so a state change regenerates the icon pixmap
    via `design.icon()` rather than leaning on a stylesheet, which has no way
    to reach into an SVG's `currentColor` stroke.
    """

    rightClicked = pyqtSignal()
    hovered = pyqtSignal(str)
    unhovered = pyqtSignal()

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        *,
        name: str | None = None,
        idle_color: QColor | None = None,
        hover_bg: QColor | None = None,
        hover_color: QColor | None = None,
        parent=None,
    ):
        super().__init__(parent)
        # Keys belong to the overlay -- see _CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        metric = design.tokens.BarMetric
        self._icon_name = icon_name
        # What hovering reports. For a family slot that is the sibling it
        # would arm, which is not always its glyph's name.
        self._name = name or icon_name
        self._idle_color = idle_color or design.bar_color("TOOL_IDLE_FG")
        self._hover_bg = hover_bg or design.bar_color("TOOL_HOVER_BG")
        # None (every button but Clear) means hovering leaves the glyph's
        # own colour alone -- only Clear's danger hover recolours the icon
        # as well as the background.
        self._hover_color = hover_color
        self._active = False
        self._notch: _Notch | None = None

        self.setFixedSize(metric.BTN, metric.BTN)
        self.setIconSize(QSize(metric.ICON, metric.ICON))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Qt's tooltip wake-up timer is driven by mouse moves over the
        # widget, not by the enter event alone, so a button that never sees
        # one can sit under the cursor without a tooltip ever appearing.
        self.setMouseTracking(True)
        self.setToolTip(tooltip)
        self.setFlat(True)
        self._refresh()

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def notch(self) -> _Notch | None:
        return self._notch

    def set_active(self, active: bool) -> None:
        self._active = active
        if self._notch is not None:
            self._notch.set_lit(active)
        self._refresh()

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self._refresh()

    def set_glyph(self, name: str, icon_name: str) -> None:
        """Show `name`'s glyph -- a family slot follows its last-used
        sibling, so it always shows what a drag will draw.
        """
        self._name = name
        self._icon_name = icon_name
        self._refresh()

    def add_notch(self, tooltip: str) -> _Notch:
        self._notch = _Notch(tooltip, self)
        self._notch.set_lit(self._active)
        return self._notch

    def mousePressEvent(self, event) -> None:
        """A right-click is its own signal.

        A family slot opens its menu from the notch, from a click once its
        sibling is armed, and from a right-click anywhere on it -- the way
        that menu was reached before the notch existed. `QPushButton`
        reports only left presses, hence this.
        """
        if event.button() == Qt.MouseButton.RightButton:
            self.rightClicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        self._refresh(hovered=True)
        self.hovered.emit(self._name)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._refresh(hovered=False)
        self.unhovered.emit()
        super().leaveEvent(event)

    def _colours(self, hovered: bool) -> tuple[QColor | None, QColor]:
        """(background, or None for none, and glyph) for the state the
        button is in."""
        if not self.isEnabled():
            # Disabled is the preferred way to show an empty stack, over
            # just recolouring a still-live button -- so this is a real
            # QWidget.setEnabled(False), not a cosmetic-only state.
            return None, design.bar_color("TOOL_DISABLED_FG")
        if hovered and self._hover_color is not None:
            return self._hover_bg, self._hover_color
        if self._active:
            return design.bar_color("TOOL_ACTIVE_BG"), design.bar_color("TOOL_ACTIVE_FG")
        if hovered:
            return self._hover_bg, self._idle_color
        return None, self._idle_color

    def _refresh(self, hovered: bool | None = None) -> None:
        if hovered is None:
            hovered = self.underMouse()
        metric = design.tokens.BarMetric
        bg, glyph = self._colours(hovered)

        if bg is not None:
            self.setStyleSheet(_filled(bg))
        else:
            self.setStyleSheet("QPushButton { border: none; background: transparent; }")

        # design.icon() only ever fills QIcon.Mode.Normal; left at that,
        # Qt's style would auto-generate its own faded Disabled variant the
        # moment setEnabled(False) runs above, undoing the exact disabled
        # colour just chosen. Registering the same pixmap for both modes
        # makes the disabled state use precisely what was asked for instead
        # of a second, uncontrolled recolouring on top of it.
        pixmap = design.icon(self._icon_name, glyph).pixmap(metric.ICON, metric.ICON)
        icon = QIcon()
        icon.addPixmap(pixmap, QIcon.Mode.Normal)
        icon.addPixmap(pixmap, QIcon.Mode.Disabled)
        self.setIcon(icon)


class _PillButton(QPushButton):
    """The two bar controls that pair an icon with a text label inside a
    solid pill: the capture-mode chip and the review window's Done.

    Built from a child layout of two `QLabel`s rather than
    `QPushButton.setIcon`/`setText`, which always places the icon first --
    the chip needs its chevron *after* the label, per the spec's "label +
    14px chevron".
    """

    def __init__(
        self,
        icon_name: str,
        text: str,
        *,
        icon_size: int,
        text_color: QColor,
        bg_color: QColor,
        icon_after: bool,
        pad_left: int,
        pad_right: int,
        tooltip: str,
        parent=None,
    ):
        super().__init__(parent)
        # Keys belong to the overlay -- see _CloseButton.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Qt's tooltip wake-up timer is driven by mouse moves over the
        # widget, not by the enter event alone, so a button that never sees
        # one can sit under the cursor without a tooltip ever appearing.
        self.setMouseTracking(True)
        self.setToolTip(tooltip)
        self.setFixedHeight(design.tokens.Metric.CHIP_H)
        self.setStyleSheet(_filled(bg_color))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(pad_left, 0, pad_right, 0)
        layout.setSpacing(6)
        icon_label = QLabel(self)
        icon_label.setPixmap(design.icon(icon_name, text_color).pixmap(icon_size, icon_size))
        # A click must reach the QPushButton underneath, not stop at a
        # child QLabel sitting on top of it.
        icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text_label = self._build_text_label(text, text_color)
        pair = (self._text_label, icon_label) if icon_after else (icon_label, self._text_label)
        for widget in pair:
            layout.addWidget(widget)

    def _build_text_label(self, text: str, colour: QColor) -> QLabel:
        label = QLabel(text, self)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        font = QFont(design.font_families().ui)
        size, weight = design.tokens.Font.CHIP_LABEL
        font.setPixelSize(round(size))
        font.setWeight(QFont.Weight(weight))
        label.setFont(font)
        label.setStyleSheet(f"color: {colour.name()};")
        return label

    def set_text(self, text: str) -> None:
        """Update the pill's own label -- used by the capture chip (SNX-44)
        to name whichever mode the popover has selected. Done's own
        `_PillButton` never calls this; its label is fixed.
        """
        self._text_label.setText(text)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        # QPushButton.sizeHint() measures `self.text()`/`self.icon()` --
        # unused here, since the icon+label pairing lives in the child
        # QHBoxLayout instead (see class docstring), so the base
        # implementation falls back to a placeholder "XXXX" string in the
        # button's own default font. That placeholder is what clipped the
        # capture chip and Save down to a few px of label regardless of the
        # word actually on screen (SNX-59): a fixed-looking width that
        # wasn't derived from either the real text or the real font. The
        # child layout already knows the true width, because it was built
        # from `pad_left`/`pad_right`/spacing plus each child's own
        # sizeHint -- and the text label's sizeHint comes from the font
        # it's actually rendering in, fallback or not.
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class _Divider(QWidget):
    """1px vertical divider between a bar's or a tray's control groups."""

    def __init__(self, parent=None, *, height: int | None = None, colour: QColor | None = None):
        super().__init__(parent)
        self.setFixedSize(1, design.tokens.Metric.DIVIDER_H if height is None else height)
        colour = colour or design.color("DIVIDER")
        self.setStyleSheet(
            "background: rgba(%d, %d, %d, %s);"
            % (colour.red(), colour.green(), colour.blue(), colour.alphaF())
        )
