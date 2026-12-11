"""The sentence over the rail."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from ...design import tokens
from ...shapes import Shape
from ...winchrome import mono_font
from ..times import format_clock, format_timecode
from ..trim import TrimState
from ...i18n import tr

_C = tokens.PlayerColor


class TrimReadout(QLabel):
    """The plain-language answer to "what am I about to export".

    Rich text rather than four labels: the sentence is one thing to read,
    and the two coloured figures -- what is kept, what is cut -- are the
    only parts that need their own colour.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(mono_font(11.5))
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
        # How long the export lasts, so output time: a stretch at 4x keeps
        # all of its frames' moments and a quarter of their length.
        kept, whole = format_clock(state.length), format_clock(state.duration)
        clauses = [
            (tr("in {start}", start=_coloured(start, strong)), tr("in {start}", start=start)),
            (tr("out {end}", end=_coloured(end, strong)), tr("out {end}", end=end)),
            (tr("keeping {kept} of {whole}", kept=_coloured(kept, _C.KEPT_FG), whole=whole),
             tr("keeping {kept} of {whole}", kept=kept, whole=whole)),
        ]
        if state.cut_is_reportable:
            # Only when there is a figure to report -- see
            # `TrimState.cut_is_reportable`.
            cut = tr("−{length} cut", length=format_clock(state.cut))
            clauses.append((_coloured(cut, _C.CUT_FG), cut))
        self._say(clauses)

    def _set_span(self, state: TrimState, span: tuple[float, float] | None) -> None:
        if span is None:
            self._say([(tr("on the whole clip"),) * 2])
            return
        strong = tokens.Win.TEXT_PRIMARY
        start = format_timecode(span[0])
        end = format_timecode(min(span[1], state.duration))
        self._say([(
            tr("on from {start} to {end}",
               start=_coloured(start, strong), end=_coloured(end, strong)),
            tr("on from {start} to {end}", start=start, end=end),
        )])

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


def _coloured(text: str, colour: str) -> str:
    return f"<span style='color:{colour}'>{text}</span>"
