"""The AI tools page: how to connect `snipux mcp` to an AI tool."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ....i18n import tr
from ... import kit
from ...page import Page
from . import command
from .copyblock import CopyBlock

DOCS_URL = "https://snipux.com/docs/ai-tools"


class AiToolsPage(Page):
    identifier = "ai"
    name = tr("AI tools")
    summary = tr("Let Claude, Cursor and other AI tools use Snipux.")
    icon = "sparkle"
    search = (
        tr("MCP server"),
        tr("Claude Code"),
        tr("Claude Desktop and Cursor"),
        tr("Connect an AI tool"),
    )

    def build(self) -> None:
        path = command.launcher()
        self.blocks = {
            "command": CopyBlock(
                tr("The command"),
                tr("What an AI tool runs. It is the full path, because they do not search PATH."),
                command.command_line(path),
            ),
            "claude_code": CopyBlock(
                tr("Claude Code"),
                tr("Run this once in a terminal."),
                command.claude_code_line(path),
            ),
            "config": CopyBlock(
                tr("Claude Desktop, Cursor and others"),
                tr(
                    "Add it to the tool's mcpServers settings, then restart the tool. "
                    "Claude Desktop: Settings, Developer, Edit Config. Cursor: ~/.cursor/mcp.json."
                ),
                command.config_json(path),
            ),
        }
        self.section(
            tr("Connect an AI tool"),
            kit.description(tr(
                "Nothing is switched on by installing Snipux. An AI tool can use it only "
                "after you add it to that tool's settings."
            )),
            *[kit.Card(block) for block in self.blocks.values()],
        )
        self.section(tr("What it can do"), kit.description(_can_do()))
        self.section(tr("Privacy"), kit.description(_privacy()), self._guide_row())

    def _guide_row(self) -> QWidget:
        button = kit.Button(tr("Read the full guide"))
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DOCS_URL)))
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(button)
        line.addStretch()
        return row


def _can_do() -> str:
    return tr(
        "Take screenshots, ask you to snip something to show it, record the screen "
        "and trim it, read text off the screen, annotate and beautify pictures, "
        "copy them to your clipboard, and open them in the Snipux editor."
    )


def _privacy() -> str:
    return tr(
        "The AI sees your screen when it asks for a screenshot, so add Snipux only "
        "to a tool you trust. Snipux sends nothing anywhere itself, and when the AI "
        "asks you to snip, nothing reaches it unless you take the snip."
    )
