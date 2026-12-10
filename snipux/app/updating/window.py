"""The window that says how an update is going. Views only."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout

from snipux.app.updating.bar import ProgressBar
from snipux.app.updating.stages import Offer, Stage, progress_text
from snipux.design import tokens
from snipux.i18n import tr
from snipux.winchrome import AccentButton, SecondaryButton, WinWindow, ui_font

_WIDTH = 440
_HEIGHT = 196
# How much taller it may get for an explanation of several lines.
_MAX_HEIGHT = 480


class UpdateWindow(WinWindow):
    accepted = Signal(object)

    def __init__(self):
        super().__init__(tr("Update Snipux"), size=(_WIDTH, _HEIGHT))
        self._offer: Offer | None = None
        # It is one size, so there is nothing to maximise it to; and
        # minimised it would be no use to anyone watching it.
        self.maximise_button.hide()
        self.minimise_button.hide()
        self._build_body()
        self._build_buttons()
        self._fit()

    def _build_body(self) -> None:
        self.heading = _label(15, 600, tokens.Win.TEXT_PRIMARY)
        self.detail = _label(12.5, 400, tokens.Win.TEXT_MUTED)
        self.bar = ProgressBar()
        column = QVBoxLayout(self.body)
        column.setContentsMargins(22, 18, 22, 18)
        column.setSpacing(10)
        column.addWidget(self.heading)
        column.addWidget(self.bar)
        column.addWidget(self.detail)
        column.addStretch()

    def _build_buttons(self) -> None:
        self.close_footer_button = SecondaryButton(tr("Close"))
        self.close_footer_button.clicked.connect(self.close)
        self.cancel_button = SecondaryButton(Offer.CANCEL.label())
        self.offer_button = AccentButton("")
        for button in (self.cancel_button, self.offer_button):
            button.clicked.connect(lambda checked=False: self._accept())
        for button in (
            self.close_footer_button, self.cancel_button, self.offer_button
        ):
            self.footer_right.addWidget(button)

    def show_stage(self, stage: Stage) -> None:
        self._offer = stage.offer
        self.heading.setText(stage.heading)
        self.detail.setText(stage.detail)
        self.bar.set_fraction(None)
        self.bar.setVisible(stage.working)
        self._show_buttons(stage)
        self._fit()

    def show_progress(self, received: int, total: int) -> None:
        self.bar.set_fraction(min(1.0, received / total) if total else None)
        self.detail.setText(progress_text(received, total))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def _show_buttons(self, stage: Stage) -> None:
        cancels = stage.offer is Offer.CANCEL
        accents = stage.offer is not None and not cancels
        self.close_footer_button.setText(tr("Hide") if stage.working else tr("Close"))
        self.cancel_button.setVisible(cancels)
        self.offer_button.setVisible(accents)
        if accents:
            self.offer_button.setText(stage.offer.label())
            # So that Return is a yes.
            self.offer_button.setDefault(True)
            self.offer_button.setFocus()

    def _fit(self) -> None:
        """As tall as what it says, which is the platform's to word."""
        margins = self.body.layout().contentsMargins()
        width = _WIDTH - margins.left() - margins.right()
        chrome = tokens.WinMetric.TITLEBAR_H + tokens.WinMetric.FOOTER_H
        text = 0
        for label in (self.heading, self.detail):
            # Held to it: some fonts need a pixel or two more than the
            # layout gives a wrapped label of its own accord.
            height = max(0, label.heightForWidth(width))
            label.setMinimumHeight(height)
            text += height
        spacing = 2 * self.body.layout().spacing() + self.bar.height()
        needed = chrome + text + spacing + margins.top() + margins.bottom()
        self.setFixedSize(_WIDTH, min(max(_HEIGHT, needed), _MAX_HEIGHT))

    def _accept(self) -> None:
        if self._offer is not None:
            self.accepted.emit(self._offer)

    def _handle_edge_event(self, event) -> bool:
        """There is nothing to resize."""
        return False


def _label(size: float, weight: int, colour: str) -> QLabel:
    label = QLabel()
    # What it says comes partly from the release, over the network.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour};")
    return label
