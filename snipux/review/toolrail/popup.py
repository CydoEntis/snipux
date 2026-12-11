"""The pop-up over the tool in hand: its options, and only the ones it has."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainterPath
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import panel, spec
from .actionrow import ActionRow
from .moderow import ModeRow
from .shaperow import ShapeRow
from .sizerow import SizeRow
from .stamprow import StampRow
from .state import PopupState
from .swatches import ColourRows

_WIDTH, _SHAPE_WIDTH = 250, 270
_PAD = 12
_CARET = 7
# Between the caret's tip and the rail.
_ABOVE_RAIL = 4
_COLOUR_KEYS = {
    getattr(Qt.Key, f"Key_{number}"): colour
    for number, (colour, _name) in enumerate(spec.MAIN_COLOURS, start=1)
}
_STEP_KEYS = {Qt.Key.Key_BracketLeft: -1, Qt.Key.Key_BracketRight: 1}


class ToolPopup(panel.Panel):
    """A view of a `PopupState`. It decides nothing: each pick is a signal."""

    colourPicked = Signal(str)
    valueChanged = Signal(int)
    stepped = Signal(int)
    shapePicked = Signal(str)
    fillPicked = Signal(str)
    headsPicked = Signal(bool)
    modePicked = Signal(str)
    stampPicked = Signal(str)
    actionPicked = Signal(str)
    eyedropRequested = Signal()
    dashToggled = Signal()
    # Another height than it was: whoever placed it places it again.
    resized = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.state = PopupState()
        self._caret_x = _WIDTH / 2
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD, _PAD, _PAD, _PAD + _CARET)
        column.setSpacing(_PAD)
        self.shape_row = ShapeRow()
        self.mode_row = ModeRow()
        self.colour_rows = ColourRows()
        self.stamp_row = StampRow()
        self.size_row = SizeRow()
        self.action_row = ActionRow()
        for row in (
            self.shape_row, self.mode_row, self.colour_rows,
            self.stamp_row, self.size_row, self.action_row,
        ):
            column.addWidget(row)
        self._connect()
        self.hide()

    def _connect(self) -> None:
        self.shape_row.shapePicked.connect(self.shapePicked)
        self.shape_row.fillPicked.connect(self.fillPicked)
        self.shape_row.headsPicked.connect(self.headsPicked)
        self.mode_row.modePicked.connect(self.modePicked)
        self.colour_rows.colourPicked.connect(self.colourPicked)
        self.colour_rows.eyedropRequested.connect(self.eyedropRequested)
        self.colour_rows.resized.connect(self._fit)
        self.stamp_row.stampPicked.connect(self.stampPicked)
        self.size_row.valueChanged.connect(self.valueChanged)
        self.action_row.actionPicked.connect(self.actionPicked)

    def set_state(self, state: PopupState) -> None:
        self.state = state
        self.shape_row.setVisible(state.shape is not None)
        if state.shape is not None:
            self.shape_row.show_choices(state.shape, state.fill, state.both_heads)
        self.mode_row.setVisible(state.mode is not None)
        if state.mode is not None:
            self.mode_row.show_choices(state.mode, state.mode_value)
        self.colour_rows.setVisible(state.colour is not None)
        if state.colour is not None:
            self.colour_rows.show_colour(state.colour, state.recent)
        self.stamp_row.setVisible(state.stamp is not None)
        if state.stamp is not None:
            self.stamp_row.show_choice(state.stamp, state.colour or panel.TEXT)
        self.size_row.setVisible(state.size is not None)
        if state.size is not None:
            self.size_row.show_size(state.size, state.value, state.colour)
        self.action_row.setVisible(bool(state.actions))
        self.action_row.show_actions(state.actions)
        self._fit()

    def _fit(self) -> None:
        width = _SHAPE_WIDTH if self.state.shape else _WIDTH
        self.setFixedWidth(width)
        # Rows shown or hidden a moment ago are not counted until the layout
        # is activated.
        self.colour_rows.layout().activate()
        self.layout().activate()
        height = self.layout().totalSizeHint().height()
        if height != self.height():
            self.setFixedHeight(height)
            self.resized.emit()

    def place(self, button: QRect, rail: QRect, bounds: QRectF) -> None:
        """Above `rail` with the caret on `button`, all in the parent's
        coordinates, and never past the rail's left end or the edge."""
        centre = button.center().x() + 0.5
        left = max(centre - self.width() / 2, rail.left())
        left = round(max(bounds.left(), min(left, bounds.right() - self.width())))
        self._caret_x = max(16.0, min(centre - left, self.width() - 16.0))
        self.move(left, rail.top() - _ABOVE_RAIL - self.height())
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

    def handle_key(self, key: int) -> bool:
        """[ and ] step the size, 1-6 pick a colour and D dashes the line,
        whether or not the pop-up is open."""
        state = self.state
        if key in _STEP_KEYS and state.size is not None:
            self.stepped.emit(_STEP_KEYS[key])
        elif key in _COLOUR_KEYS and state.colour is not None:
            self.colourPicked.emit(_COLOUR_KEYS[key])
        elif key == Qt.Key.Key_D and state.shape is not None:
            self.dashToggled.emit()
        else:
            return False
        return True
