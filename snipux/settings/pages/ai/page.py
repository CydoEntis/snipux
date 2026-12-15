"""The AI tools page: what an AI app can do with Snipux, connecting one in
a click or by hand, and what it can and cannot see."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ....i18n import tr
from ... import kit
from ...page import Page
from . import command
from .apps import known_apps
from .features import features_card
from .panel import AppPanel
from .prompts import Prompts
from .status import MISSING

DOCS_URL = "https://snipux.com/docs/ai-tools"


class AiToolsPage(Page):
    identifier = "ai"
    name = tr("AI tools")
    summary = tr("Let Claude, Cursor and other AI apps use Snipux.")
    icon = "sparkle"
    search = (
        tr("MCP server"),
        tr("Claude Code"),
        tr("Claude Desktop"),
        tr("Cursor"),
        tr("Connect an AI app"),
    )

    def build(self) -> None:
        launch = command.launcher()
        self.section(tr("What it is"), self._intro())
        self.panels = {app.identifier: AppPanel(app, launch) for app in known_apps(launch)}
        self.chooser = kit.Segmented(
            [(key, panel.app.name) for key, panel in self.panels.items()],
            self._first_choice(), name=tr("AI app"),
        )
        self.chooser.changed.connect(self.show_app)
        self.section(tr("Connect an AI app"), _left(self.chooser), self._panels())
        self.section(tr("What it can do"), features_card())
        self.section(tr("Privacy"), kit.description(_privacy()), self._guide_row())
        self.show_app(self.chooser.value())

    def _intro(self) -> QWidget:
        self.prompts = Prompts()
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.addWidget(kit.description(tr(
            "Connect Snipux to an AI app such as Claude or Cursor, and it can take "
            "screenshots, ask you to snip what you mean, record the screen and read "
            "the text on it. Nothing changes until you connect one. Then just ask, "
            "for example:"
        )))
        column.addWidget(self.prompts)
        return holder

    def _panels(self) -> QWidget:
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        for panel in self.panels.values():
            column.addWidget(panel)
        return holder

    def _first_choice(self) -> str:
        """The first app on this computer, so the panel opened is one that
        can be connected."""
        for key, panel in self.panels.items():
            if panel.app.connector is not None and panel.status() != MISSING:
                return key
        return next(iter(self.panels))

    def show_app(self, key: str) -> None:
        for name, panel in self.panels.items():
            panel.setVisible(name == key)
            if name == key:
                panel.refresh()

    def showEvent(self, event) -> None:
        # Connected or not may have changed in the app itself since.
        super().showEvent(event)
        self.panels[self.chooser.value()].refresh()

    def _guide_row(self) -> QWidget:
        button = kit.Button(tr("Read the full guide"))
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DOCS_URL)))
        return _left(button)


def _left(widget: QWidget) -> QWidget:
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(widget)
    line.addStretch()
    return row


def _privacy() -> str:
    return tr(
        "The AI sees your screen only when it takes a screenshot, or when you take "
        "a snip for it, so connect Snipux only to an app you trust. Snipux itself "
        "sends nothing anywhere."
    )
