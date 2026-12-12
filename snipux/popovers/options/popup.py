"""The options of the tool in hand, and only the ones it has, in a panel
attached to the bar of tools by a caret on the tool."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import panel
from .actionrow import ActionRow
from .moderow import ModeRow
from .shaperow import ShapeRow
from .sizerow import SizeRow
from .stamprow import StampRow
from .state import Palette, PopupState
from .swatches import ColourRows

_WIDTH, _SHAPE_WIDTH = 250, 270
_PAD = 12
_CARET = 7
# Between the caret's tip and the bar.
_FROM_BAR = 4
_STEP_KEYS = {Qt.Key.Key_BracketLeft: -1, Qt.Key.Key_BracketRight: 1}


class ToolPopup(panel.Panel):
    """A view of a `PopupState`. It decides nothing: each pick is a signal.

    It opens "up" from the bar, its caret along its foot, or "down" with the
    caret along its head (`place`).
    """

    colourPicked = Signal(str)
    customRequested = Signal()
    valueChanged = Signal(int)
    stepped = Signal(int)
    shapePicked = Signal(str)
    fillPicked = Signal(str)
    headsPicked = Signal(bool)
    dashPicked = Signal(str)
    modePicked = Signal(str)
    fontPicked = Signal(str)
    stampPicked = Signal(str)
    actionPicked = Signal(str)
    eyedropRequested = Signal()
    dashToggled = Signal()
    # Another height than it was: whoever placed it places it again.
    resized = Signal()

    def __init__(self, parent: QWidget, palette: Palette, *, own_shadow: bool = True):
        super().__init__(parent, own_shadow=own_shadow)
        self.state = PopupState()
        self.side = "up"
        self._caret_x = _WIDTH / 2
        self._colour_keys = {
            getattr(Qt.Key, f"Key_{number}"): colour
            for number, (colour, _name) in enumerate(palette.main[:9], start=1)
        }
        self._build(palette)
        self._connect()
        self.hide()

    def _build(self, palette: Palette) -> None:
        column = QVBoxLayout(self)
        column.setSpacing(_PAD)
        self.shape_row = ShapeRow()
        self.mode_row = ModeRow()
        self.font_row = ModeRow()
        self.colour_rows = ColourRows(palette)
        self.stamp_row = StampRow()
        self.size_row = SizeRow()
        self.action_row = ActionRow()
        self._rows = (
            self.shape_row, self.mode_row, self.font_row, self.colour_rows,
            self.stamp_row, self.size_row, self.action_row,
        )
        for row in self._rows:
            column.addWidget(row)
        self._set_margins()

    def _connect(self) -> None:
        self.shape_row.shapePicked.connect(self.shapePicked)
        self.shape_row.fillPicked.connect(self.fillPicked)
        self.shape_row.headsPicked.connect(self.headsPicked)
        self.shape_row.dashPicked.connect(self.dashPicked)
        self.mode_row.modePicked.connect(self.modePicked)
        self.font_row.modePicked.connect(self.fontPicked)
        self.colour_rows.colourPicked.connect(self.colourPicked)
        self.colour_rows.customRequested.connect(self.customRequested)
        self.colour_rows.eyedropRequested.connect(self.eyedropRequested)
        self.colour_rows.resized.connect(self._fit)
        self.stamp_row.stampPicked.connect(self.stampPicked)
        self.size_row.valueChanged.connect(self.valueChanged)
        self.action_row.actionPicked.connect(self.actionPicked)

    def set_state(self, state: PopupState) -> None:
        self.state = state
        self.shape_row.setVisible(state.has_shape_row)
        if state.has_shape_row:
            self.shape_row.show_choices(state)
        self.mode_row.setVisible(state.mode is not None)
        if state.mode is not None:
            self.mode_row.show_choices(state.mode, state.mode_value)
        self.font_row.setVisible(state.font is not None)
        if state.font is not None:
            self.font_row.show_choices("font", state.font)
        self._show_ink(state)
        self.action_row.setVisible(bool(state.actions))
        self.action_row.show_actions(state.actions)
        self._fit()

    def _show_ink(self, state: PopupState) -> None:
        self.colour_rows.setVisible(state.colour is not None)
        if state.colour is not None:
            self.colour_rows.show_colour(state.colour, state.recent)
        self.stamp_row.setVisible(state.stamp is not None)
        if state.stamp is not None:
            self.stamp_row.show_choice(state.stamp, state.colour or panel.TEXT)
        self.size_row.setVisible(state.size is not None)
        if state.size is not None:
            self.size_row.show_size(state.size, state.value, state.colour)

    def _fit(self) -> None:
        width = _SHAPE_WIDTH if self.state.shapes else _WIDTH
        self.setFixedWidth(width)
        # Rows shown, hidden or rebuilt a moment ago are not counted until
        # their layouts are activated, inside out.
        for row in self._rows:
            row.layout().activate()
        self.layout().activate()
        height = self.layout().totalSizeHint().height()
        if height != self.height():
            self.setFixedHeight(height)
            self.resized.emit()

    def _set_margins(self) -> None:
        """The caret takes room on the side the bar is on."""
        up = self.side == "up"
        self.layout().setContentsMargins(
            _PAD, _PAD + (0 if up else _CARET), _PAD, _PAD + (_CARET if up else 0)
        )

    def place(self, button: QRect, bar: QRect, bounds: QRectF, side: str = "up") -> None:
        """Beside `bar` -- over it "up", under it "down" -- with the caret on
        `button`, all in the parent's coordinates, and never past the bar's
        left end or the edge."""
        if side != self.side:
            self.side = side
            self._set_margins()
            self._fit()
        centre = button.center().x() + 0.5
        left = max(centre - self.width() / 2, bar.left())
        left = round(max(bounds.left(), min(left, bounds.right() - self.width())))
        self._caret_x = max(16.0, min(centre - left, self.width() - 16.0))
        if side == "up":
            self.move(left, bar.top() - _FROM_BAR - self.height())
        else:
            self.move(left, bar.bottom() + 1 + _FROM_BAR)
        self.update()

    def outline(self) -> QPainterPath:
        up = self.side == "up"
        body = QRectF(self.rect()).adjusted(
            0.5, 0.5 + (0 if up else _CARET), -0.5, -0.5 - (_CARET if up else 0)
        )
        path = QPainterPath()
        path.addRoundedRect(body, self.radius, self.radius)
        # The caret's base sits a pixel inside the body, so the two unite
        # without a seam.
        base, tip = (body.bottom() - 1, body.bottom() + _CARET) if up else (
            body.top() + 1, body.top() - _CARET
        )
        caret = QPainterPath(QPointF(self._caret_x - _CARET, base))
        caret.lineTo(self._caret_x, tip)
        caret.lineTo(self._caret_x + _CARET, base)
        caret.closeSubpath()
        return path.united(caret)

    def handle_key(self, key: int) -> bool:
        """[ and ] step the size, 1-6 pick a colour and D dashes the line,
        whether or not the pop-up is open."""
        state = self.state
        if key in _STEP_KEYS and state.size is not None:
            self.stepped.emit(_STEP_KEYS[key])
        elif key in self._colour_keys and state.colour is not None:
            self.colourPicked.emit(self._colour_keys[key])
        elif key == Qt.Key.Key_D and state.shapes:
            self.dashToggled.emit()
        else:
            return False
        return True
