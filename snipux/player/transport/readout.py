"""How long what will be exported is."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QWidget

from ...i18n import tr
from ...winchrome import ui_font
from ..times import format_tenths
from ..trim import TrimState


class FinalReadout(QLabel):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFont(ui_font(12, 400))
        self.setStyleSheet("color: #8b9099; border: none;")

    def set_state(self, trim: TrimState) -> None:
        # Output time: trims, cuts and speed all change it.
        final = f"<span style='color:#f4f4f5; font-weight:600'>{format_tenths(trim.length)}</span>"
        self.setText(tr("Final {final} of {whole}", final=final,
                        whole=format_tenths(trim.duration)))
