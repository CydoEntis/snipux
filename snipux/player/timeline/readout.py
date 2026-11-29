"""The sentence over the rail."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QLabel, QSizePolicy, QWidget

from ...design import tokens
from ...shapes import Shape
from ...winchrome import _mono_font
from ..times import format_clock, format_timecode
from ..trim import TrimState

_C = tokens.PlayerColor


class TrimReadout(QLabel):
    """The plain-language answer to "what am I about to export".

    Rich text rather than four labels: the sentence is one thing to read,
    and the two coloured figures -- what is kept, what is cut -- are the
    only parts that need their own colour.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(_mono_font(11.5))
        self.setStyleSheet(f"color: {tokens.Win.TEXT_MUTED}; border: none;")
        self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        # As wide as the row has left over, and never what stops the window
        # getting narrower.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # Each clause as it is shown, and as it is measured.
        self._clauses: list[tuple[str, str]] = []

    def set_state(self, state: TrimState, mark: Shape | None = None) -> None:
        """Of the trim, or of when `mark` is there."""
        strong = tokens.Win.TEXT_PRIMARY
        if mark is not None:
            self._set_span(state, mark.span)
            return
        start, end = format_timecode(state.start), format_timecode(state.end)
        kept, whole = format_clock(state.kept), format_clock(state.duration)
        clauses = [
            (f"in <span style='color:{strong}'>{start}</span>", f"in {start}"),
            (f"out <span style='color:{strong}'>{end}</span>", f"out {end}"),
            (f"keeping <span style='color:{_C.KEPT_FG}'>{kept}</span> of {whole}",
             f"keeping {kept} of {whole}"),
        ]
        if state.cut_is_reportable:
            # Only when there is a figure to report -- see
            # `TrimState.cut_is_reportable`.
            cut = f"−{format_clock(state.cut)} cut"
            clauses.append((f"<span style='color:{_C.CUT_FG}'>{cut}</span>", cut))
        self._say(clauses)

    def set_size(self, kept: QSize, whole: QSize) -> None:
        """Of a crop."""
        strong = tokens.Win.TEXT_PRIMARY
        sizes = [f"{size.width()} × {size.height()}" for size in (kept, whole)]
        self._say([(
            f"keeping <span style='color:{strong}'>{sizes[0]}</span> of {sizes[1]}",
            f"keeping {sizes[0]} of {sizes[1]}",
        )])

    def _set_span(self, state: TrimState, span: tuple[float, float] | None) -> None:
        if span is None:
            self._say([("on the whole clip",) * 2])
            return
        strong = tokens.Win.TEXT_PRIMARY
        shown = [format_timecode(span[0]), format_timecode(min(span[1], state.duration))]
        rich = (f"<span style='color:{strong}'>{each}</span>" for each in shown)
        self._say([("on from {} to {}".format(*rich), "on from {} to {}".format(*shown))])

    def _say(self, clauses: list[tuple[str, str]]) -> None:
        self._clauses = clauses
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """As many clauses as there is room for, the last ones first: they
        are the figures the line exists to report, and the rail shows the
        others. Measured off the plain text, for `sizeHint()` on rich text
        under-reports."""
        metrics = QFontMetrics(self.font())
        clauses = self._clauses
        while len(clauses) > 1 and metrics.horizontalAdvance(
            " · ".join(plain for _rich, plain in clauses)
        ) + 6 > self.width():
            clauses = clauses[1:]
        self.setText(" · ".join(rich for rich, _plain in clauses))
