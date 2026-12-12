"""The drawer's groups but its sliders: each draws one `model` group, says
whether it can show another in its place (`fits`), and does (`show_group`)
without being built again. `picked` is (key, value)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QFontMetricsF, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from snipux.i18n import tr
from snipux.rail import icons, style
from snipux.rail.pill import Pill

from . import parts
from .model import Button, Choice, Colour, Icons, Note, Segments, Stepper, Toggles

_SEGMENT_H = 24
_TRACK_PAD = 2
_TRACK_RADIUS = 8
_LIT = QColor(255, 255, 255, 41)


class _Row(QWidget):
    picked = Signal(str, object)

    def __init__(self, parent=None, *, margin: int = 0, spacing: int = 0):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(margin, margin, margin, margin)
        self._row.setSpacing(spacing)

    def fits(self, group) -> bool:
        return type(group) is self.kind and self._same(group)

    def _same(self, group) -> bool:
        return True


class _PillRow(_Row):
    """Buttons side by side with the lit one's highlight gliding behind
    them."""

    def __init__(self, group, button_w: int, button_h: int, parent=None, *, margin=0, spacing=0):
        super().__init__(parent, margin=margin, spacing=spacing)
        self.key = group.key
        self.values = tuple(choice.value for choice in group.choices)
        self.pill = Pill(self, parts.RADIUS if margin == 0 else 6)
        self.buttons: dict[str, parts.DrawerButton] = {}
        for choice in group.choices:
            button = parts.DrawerButton(choice, button_w, button_h, self)
            button.clicked.connect(lambda _=False, v=choice.value: self.picked.emit(self.key, v))
            self.buttons[choice.value] = button
            self._row.addWidget(button)
        # Never stretched by the drawer's row as it is laid out again, which
        # would move every button and leave a glide nowhere to go.
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _same(self, group) -> bool:
        return group.key == self.key and tuple(c.value for c in group.choices) == self.values

    def show_group(self, group) -> None:
        for choice in group.choices:
            button = self.buttons[choice.value]
            button.show_choice(choice)
            button.set_on(choice.value == group.current)
        self._light(group.current)

    def _light(self, current: str | None, *, glide: bool = True) -> None:
        button = self.buttons.get(current)
        if button is None:
            self.pill.move_to(None)
            return
        self.layout().activate()
        self.pill.move_to(QRectF(button.geometry()), glide=glide)

    def resizeEvent(self, event) -> None:
        lit = next((value for value, button in self.buttons.items() if button.lit), None)
        # Mid-glide, it goes on to where its button is now.
        self._light(lit, glide=self.pill.gliding)
        super().resizeEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_track(painter)
        self.pill.paint(painter)
        painter.end()

    def _paint_track(self, painter: QPainter) -> None:
        """None but a segmented row's."""


class IconsGroup(_PillRow):
    kind = Icons

    def __init__(self, group: Icons, parent=None):
        super().__init__(group, parts.BUTTON_W, parts.ROW_H, parent)
        self.show_group(group)


class SegmentsGroup(_PillRow):
    kind = Segments

    def __init__(self, group: Segments, parent=None):
        super().__init__(
            group, group.width, _SEGMENT_H, parent, margin=_TRACK_PAD, spacing=_TRACK_PAD
        )
        self.show_group(group)

    def _paint_track(self, painter: QPainter) -> None:
        _paint_track(painter, QRectF(self.rect()))


def _paint_track(painter: QPainter, rect: QRectF) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(parts.TRACK)
    painter.drawRoundedRect(rect, _TRACK_RADIUS, _TRACK_RADIUS)


class TogglesGroup(_Row):
    """Bold and Label: each its own switch, lit while on."""

    kind = Toggles

    def __init__(self, group: Toggles, parent=None):
        super().__init__(parent, margin=_TRACK_PAD, spacing=_TRACK_PAD)
        self.values = tuple(choice.value for choice in group.choices)
        self.buttons: dict[str, parts.DrawerButton] = {}
        for choice in group.choices:
            button = parts.DrawerButton(choice, _word_width(choice), _SEGMENT_H, self)
            button.clicked.connect(
                lambda _=False, v=choice.value: self.picked.emit(v, not self.buttons[v].lit)
            )
            self.buttons[choice.value] = button
            self._row.addWidget(button)
        # Never stretched by the drawer's row as it is laid out again, which
        # would move every button and leave a glide nowhere to go.
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.show_group(group)

    def _same(self, group) -> bool:
        return tuple(choice.value for choice in group.choices) == self.values

    def show_group(self, group: Toggles) -> None:
        for choice in group.choices:
            button = self.buttons[choice.value]
            button.show_choice(choice)
            button.set_on(choice.value in group.on)
            button.ground = _LIT if button.lit else None
            button.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _paint_track(painter, QRectF(self.rect()))
        painter.end()


def _word_width(choice: Choice) -> int:
    probe = parts.DrawerButton(choice)
    wide = QFontMetricsF(probe.text_font()).horizontalAdvance(choice.text)
    probe.deleteLater()
    return round(wide) + 18


class StepperGroup(_Row):
    """Its label, −, the value and +."""

    kind = Stepper

    def __init__(self, group: Stepper, parent=None):
        super().__init__(parent)
        self.key = group.key
        self.label = _muted(self)
        self.less = parts.DrawerButton(group.less, 26, parts.ROW_H, self)
        self.more = parts.DrawerButton(group.more, 26, parts.ROW_H, self)
        self.value = QLabel(self)
        self.value.setFixedSize(26, parts.ROW_H)
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value.setFont(style.font(12, 400, mono=True))
        self.value.setStyleSheet(f"color: {parts.ON.name()}; background: transparent;")
        for widget in (self.label, self.less, self.value, self.more):
            self._row.addWidget(widget)
        self.less.clicked.connect(lambda: self._step(-1))
        self.more.clicked.connect(lambda: self._step(1))
        self.show_group(group)

    def _same(self, group) -> bool:
        return group.key == self.key

    def show_group(self, group: Stepper) -> None:
        self.group = group
        self.label.setText(group.label)
        self.label.setVisible(bool(group.label))
        self.less.show_choice(group.less)
        self.more.show_choice(group.more)
        self.value.setText(str(group.value))

    def _step(self, by: int) -> None:
        group = self.group
        value = max(group.low, min(group.value + by * group.step, group.high))
        if value != group.value:
            self.picked.emit(self.key, value)


def _muted(parent: QWidget) -> QLabel:
    label = QLabel(parent)
    label.setFont(style.font(12, 400))
    label.setStyleSheet(
        f"color: {parts.MUTED.name()}; background: transparent; padding: 0 4px 0 0;"
    )
    return label


class NoteGroup(_Row):
    kind = Note

    def __init__(self, group: Note, parent=None):
        super().__init__(parent)
        self.label = _muted(self)
        self.label.setFixedHeight(parts.ROW_H)
        self.label.setStyleSheet(
            f"color: {parts.MUTED.name()}; background: transparent; padding: 0 4px;"
        )
        self._row.addWidget(self.label)
        self.show_group(group)

    def show_group(self, group: Note) -> None:
        self.label.setText(group.text)


class _WideButton(parts.DrawerButton):
    """A glyph and words, on a faint ground, or on the accent while on."""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        self._paint_ground(painter, rect)
        ink = style.colour("accent_ink") if self.lit else QColor("#e9edf3")
        icons.paint(painter, self.choice.icon, ink, QRectF(9, (rect.height() - 16) / 2, 16, 16),
                    weight=1.7)
        painter.setPen(ink)
        painter.setFont(style.font(12, 500))
        painter.drawText(rect.adjusted(31, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.choice.text)
        painter.end()


class ButtonGroup(_Row):
    kind = Button

    def __init__(self, group: Button, parent=None):
        super().__init__(parent)
        self.key = group.key
        self.button = _WideButton(group.choice, 40, parts.ROW_H, self)
        self.button.clicked.connect(lambda: self.picked.emit(self.key, not self.button.lit))
        self._row.addWidget(self.button)
        self.show_group(group)

    def _same(self, group) -> bool:
        return group.key == self.key

    def show_group(self, group: Button) -> None:
        text = group.on_text if group.on and group.on_text else group.choice.text
        choice = Choice(group.choice.value, group.choice.label, group.choice.icon, text)
        self.button.show_choice(choice)
        self.button.set_on(group.on)
        self.button.ground = style.colour("accent") if group.on else QColor(255, 255, 255, 20)
        wide = QFontMetricsF(style.font(12, 500)).horizontalAdvance(text)
        self.button.setFixedWidth(round(wide) + 31 + 10)


class ColourChip(_Row):
    """The colour in use, inside a ring of every hue: a press opens the
    picker (`picked` ("picker", None))."""

    kind = Colour

    def __init__(self, group: Colour, parent=None):
        super().__init__(parent)
        self.button = _ChipButton(Choice("picker", tr("Colour")), parent=self)
        self.button.clicked.connect(lambda: self.picked.emit("picker", None))
        self._row.addWidget(self.button)
        self.show_group(group)

    def show_group(self, group: Colour) -> None:
        self.group = group
        self.button.colour = QColor(group.colour)
        self.button.update()

    def set_open(self, open_: bool) -> None:
        self.button.ground = _LIT if open_ else None
        self.button.set_on(open_)
        self.button.update()


class _ChipButton(parts.DrawerButton):
    def __init__(self, choice: Choice, parent=None):
        super().__init__(choice, parent=parent)
        self.colour = QColor("#ffffff")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter, QRectF(self.rect()))
        centre = QPointF(self.width() / 2, self.height() / 2)
        hues = QConicalGradient(centre, 90)
        for at, hue in ((0, "#ff5a5a"), (1 / 6, "#e45cff"), (2 / 6, "#6f7bff"),
                        (3 / 6, "#4ad6ff"), (4 / 6, "#7be05f"), (5 / 6, "#ffd84a"), (1, "#ff5a5a")):
            hues.setColorAt(at, QColor(hue))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hues)
        painter.drawEllipse(centre, 10, 10)
        painter.setBrush(QColor("#1e2229"))
        painter.drawEllipse(centre, 9, 9)
        painter.setBrush(self.colour)
        painter.drawEllipse(centre, 7, 7)
        painter.end()
