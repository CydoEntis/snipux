"""A dropdown for one of the bars."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QFontMetricsF, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from snipux import design, glass
from snipux.design import tokens

from .menuplacement import menu_top_left
from .painting import flow_font
from .reopenguard import MenuReopenGuard

_LEFT = Qt.AlignmentFlag.AlignLeft
_TOP = Qt.AlignmentFlag.AlignTop
_VCENTRE = Qt.AlignmentFlag.AlignVCenter


class FlowMenu(QWidget):
    """A dropdown for one of the bars.

    A **top-level popup**, never a child of the bar that opened it. The
    handoff is explicit about this and gives the reason: an open menu has to
    paint above the hint pill that sits *below* the bar, and a parent
    carrying an effect traps it in that parent's stacking context. The HTML
    reference hit exactly this with `backdrop-filter`.

    Rows are `(value, label, note, shortcut, disabled_reason)`. A row with a
    reason is drawn dimmed and refuses to be chosen, rather than being left
    out: the handoff's rule is that an option which cannot work says why,
    because a user who cannot see the reason has no way to tell a missing
    feature from a broken one.
    """

    chosen = Signal(str)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt override
        """Every way this closes -- a pick, a press outside, Escape -- ends
        in a hide, so this is the one place the guard has to be told."""
        if self._guard is not None:
            self._guard.note_closed()
        super().hideEvent(event)

    def __init__(
        self,
        rows,
        current: str,
        width: int,
        parent: QWidget | None = None,
        footnote: str = "",
        *,
        guard: MenuReopenGuard | None = None,
        explain_disabled: bool = True,
    ):
        super().__init__(parent)
        # Told here rather than wired by every caller: a menu knows when it
        # closes, and the chip that opened it has to know too or it reopens
        # on the press that dismissed this. See MenuReopenGuard.
        self._guard = guard
        self.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # A top-level window with no parent has no host to find: a caller
        # opening this over the frozen frame names it (`Glass.set_host`).
        # Anywhere else the menu's own 98% already clears the fallback's.
        self.glass = glass.Glass(self)
        self._rows = list(rows)
        self._current = current
        self._footnote = footnote
        # False: a row that cannot be chosen is only dimmed, with no sentence.
        self._explain_disabled = explain_disabled
        self._hovered = -1
        self.setMouseTracking(True)

        metric = tokens.FlowMetric
        row_h = self._row_height()
        height = metric.MENU_PAD * 2 + row_h * len(self._rows)
        self.setFixedSize(width, height + self._footnote_height(width))

    def _footnote_height(self, width: int) -> int:
        """Room for the standing note under the rows, separator included.

        Zero when there is no footnote, so every menu that does not want one
        is the size it always was.
        """
        if not self._footnote:
            return 0
        return 11 + round(self._footnote_rect(width).height())

    def _footnote_rect(self, width: int) -> QRectF:
        metric = tokens.FlowMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        available = width - (metric.MENU_PAD + pad_h) * 2
        metrics = QFontMetrics(flow_font(11, 400))
        bounds = metrics.boundingRect(
            QRect(0, 0, available, 0),
            int(Qt.TextFlag.TextWordWrap),
            self._footnote,
        )
        return QRectF(0, 0, available, bounds.height() + 6)

    @staticmethod
    def _row_height() -> int:
        metric = tokens.FlowMetric
        pad_v, _pad_h = metric.MENU_ROW_PAD
        return pad_v * 2 + 30

    def _row_at(self, y: float) -> int:
        metric = tokens.FlowMetric
        index = int((y - metric.MENU_PAD) // self._row_height())
        return index if 0 <= index < len(self._rows) else -1

    def _usable_area(self, anchor_rect):
        """The available area of the screen `anchor_rect` sits on, or None
        when there is no screen to ask (the offscreen platform).

        `anchor_rect` is in absolute logical virtual-desktop coordinates --
        every caller maps its control through `mapToGlobal` first -- which
        is the same space `availableGeometry()` answers in, so the two are
        comparable without conversion.
        """
        screen = QGuiApplication.screenAt(anchor_rect.center())
        return screen.availableGeometry() if screen is not None else None

    def _open_at(self, anchor_rect, *, above: bool, within=None) -> None:
        """Show this menu on the wanted side of `anchor_rect` -- see
        `menu_top_left`. Every rect here is absolute logical virtual-desktop
        coordinates."""
        if within is None:
            within = self._usable_area(anchor_rect)
        self.move(menu_top_left(self.size(), anchor_rect, above=above, within=within))
        self.show()

    def open_above(self, anchor_rect, within=None) -> None:
        """Open with the menu's bottom edge above `anchor_rect`'s top.

        The audio menu opens upward so it never covers the region being
        recorded -- the one thing on screen the user is trying to look at.
        Flips below rather than leaving the screen when there is no room.
        """
        self._open_at(anchor_rect, above=True, within=within)

    def open_below(self, anchor_rect, within=None) -> None:
        """Open under `anchor_rect`, flipping above when there is no room
        below -- which is what a bar low on the screen leaves."""
        self._open_at(anchor_rect, above=False, within=within)

    def open_clear_of(self, anchor_rect, within=None) -> None:
        """Open above `anchor_rect` when it fits inside `within` -- the
        anchor's screen's available area when not given -- and below when
        it does not.

        The recording bar sits top-centre, 12px under the top of the
        usable area, precisely because the region is usually below it. A
        menu that only ever opened upward went off the top of the screen
        there, where nothing could reach it.
        """
        self.open_above(anchor_rect, within)

    @staticmethod
    def fitting_width(rows, minimum: int) -> int:
        """`minimum`, or wider if a row's label or note would not fit in it.

        Measured in the fonts actually in use rather than trusted to a
        token tuned to Plex (flow/divergences.md 8): a note that overruns
        is clipped mid-word, not wrapped.
        """
        metric = tokens.FlowMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        label = QFontMetricsF(flow_font(12.5, 600))
        note = QFontMetricsF(flow_font(11, 400))
        key = QFontMetricsF(flow_font(11, 500, mono=True))
        widest = 0.0
        for _value, text, sub, shortcut, disabled in rows:
            line = label.horizontalAdvance(text)
            if shortcut:
                line += 12 + key.horizontalAdvance(shortcut)
            widest = max(widest, line, note.horizontalAdvance(disabled or sub))
        return max(minimum, math.ceil(widest + 2 * (metric.MENU_PAD + pad_h)))

    def mouseMoveEvent(self, event) -> None:
        index = self._row_at(event.position().y())
        if index != self._hovered:
            self._hovered = index
            self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = -1
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        index = self._row_at(event.position().y())
        if index < 0:
            return
        value, _label, _note, _shortcut, disabled = self._rows[index]
        if disabled:
            return
        self.chosen.emit(value)
        self.close()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = tokens.FlowMetric

        surface = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = glass.rounded(surface, metric.MENU_RADIUS)
        self.glass.paint(painter, path, design.flow_color("MENU_BG"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.flow_color("MENU_BORDER"))
        painter.drawPath(path)

        for index in range(len(self._rows)):
            self._paint_row(painter, index)
        if self._footnote:
            self._paint_footnote(painter)
        painter.end()

    def _paint_row(self, painter: QPainter, index: int) -> None:
        metric = tokens.FlowMetric
        value, label, note, shortcut, disabled = self._rows[index]
        row_h = self._row_height()
        row = QRectF(
            metric.MENU_PAD,
            metric.MENU_PAD + index * row_h,
            self.width() - metric.MENU_PAD * 2,
            row_h,
        )
        selected = value == self._current
        if selected or (index == self._hovered and not disabled):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(
                design.flow_color("ROW_SELECTED_BG" if selected else "ROW_HOVER_BG")
            )
            painter.drawRoundedRect(row, metric.MENU_ROW_RADIUS, metric.MENU_ROW_RADIUS)

        _pad_v, pad_h = metric.MENU_ROW_PAD
        text_rect = row.adjusted(pad_h, 0, -pad_h, 0)
        painter.setPen(self._label_colour(selected, disabled))
        painter.setFont(flow_font(12.5, 600 if selected else 500))
        said = (disabled if self._explain_disabled else "") or note
        if said:
            self._paint_two_lines(painter, text_rect, label, said)
        else:
            painter.drawText(text_rect, int(_LEFT | _VCENTRE), label)
        if shortcut and not disabled:
            painter.setPen(design.flow_color("SHORTCUT_FG"))
            painter.setFont(flow_font(11, 500, mono=True))
            painter.drawText(
                text_rect, int(Qt.AlignmentFlag.AlignRight | _VCENTRE), shortcut
            )

    @staticmethod
    def _label_colour(selected: bool, disabled: str) -> QColor:
        if disabled:
            return design.flow_color("TOOL_DISABLED_FG")
        return design.flow_color("ROW_SELECTED_FG" if selected else "ROW_IDLE_FG")

    @staticmethod
    def _paint_two_lines(painter: QPainter, rect: QRectF, label: str, note: str) -> None:
        """`label` in the painter's own type, and `note` under it."""
        pad_v, _pad_h = tokens.FlowMetric.MENU_ROW_PAD
        painter.drawText(rect.adjusted(0, pad_v - 2, 0, 0), int(_LEFT | _TOP), label)
        painter.setPen(design.flow_color("ROW_NOTE_FG"))
        painter.setFont(flow_font(11, 400))
        painter.drawText(
            rect.adjusted(0, 0, 0, -pad_v + 2),
            int(_LEFT | Qt.AlignmentFlag.AlignBottom),
            note,
        )

    def _paint_footnote(self, painter: QPainter) -> None:
        # Permanently at the foot of the menu, not attached to any row:
        # it is true of every export, and repeating it per row would
        # read as four different warnings.
        metric = tokens.FlowMetric
        _pad_v, pad_h = metric.MENU_ROW_PAD
        top = metric.MENU_PAD + self._row_height() * len(self._rows)
        painter.setPen(design.flow_color("MENU_BORDER"))
        painter.drawLine(
            QPointF(metric.MENU_PAD + 4, top + 5),
            QPointF(self.width() - metric.MENU_PAD - 4, top + 5),
        )
        note = self._footnote_rect(self.width())
        note.moveTo(metric.MENU_PAD + pad_h, top + 11)
        painter.setPen(design.flow_color("ROW_NOTE_FG"))
        painter.setFont(flow_font(11, 400))
        painter.drawText(note, int(_LEFT | _TOP | Qt.TextFlag.TextWordWrap), self._footnote)
