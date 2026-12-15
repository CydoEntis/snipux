"""The AI apps the page knows by name: how each is connected, what to do
after, and the same done by hand. No widgets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .... import platform
from ....i18n import tr
from . import command
from .claudecode import ClaudeCode
from .jsonfile import JsonFileApp


def _add_only_ours() -> str:
    return tr(
        "Put this in the file. If it already has an mcpServers section, add "
        "only the snipux part to it."
    )


@dataclass(frozen=True)
class Step:
    text: str
    code: str = ""
    caption: str = ""     # over the code: "Terminal", a file's name


@dataclass(frozen=True)
class App:
    identifier: str
    name: str
    connector: ClaudeCode | JsonFileApp | None   # None: only by hand
    restart: str                                 # what to do once connected
    steps: tuple[Step, ...]


def known_apps(launch: command.Launch) -> list[App]:
    return [_claude_code(launch), _claude_desktop(launch), _cursor(launch), _other(launch)]


def _claude_code(launch: command.Launch) -> App:
    return App(
        "claude_code", tr("Claude Code"), ClaudeCode(),
        tr("Start a new Claude Code session to use it."),
        (
            Step(tr("Run this once in a terminal:"), command.claude_code_line(launch),
                 tr("Terminal")),
            Step(tr("Start a new Claude Code session and type /mcp. Snipux is on the list.")),
        ),
    )


def _claude_desktop(launch: command.Launch) -> App:
    folder = platform.current.app_settings_folder() / "Claude"
    path = folder / "claude_desktop_config.json"
    return App(
        "claude_desktop", tr("Claude Desktop"), JsonFileApp(path, folder),
        tr("Quit Claude Desktop completely and open it again to use it."),
        (
            Step(tr("In Claude Desktop, open Settings, then Developer, and click Edit Config.")),
            Step(_add_only_ours(), command.config_json(launch), path.name),
            Step(tr("Quit Claude Desktop completely, from its tray icon, and open it again.")),
        ),
    )


def _cursor(launch: command.Launch) -> App:
    folder = Path.home() / ".cursor"
    path = folder / "mcp.json"
    return App(
        "cursor", tr("Cursor"), JsonFileApp(path, folder),
        tr("Restart Cursor to use it."),
        (
            Step(tr("Open {file} in any text editor. Make it if it is not there.", file=str(path))),
            Step(_add_only_ours(), command.config_json(launch), path.name),
            Step(tr("Restart Cursor.")),
        ),
    )


def _other(launch: command.Launch) -> App:
    return App(
        "other", tr("Other apps"), None, "",
        (
            Step(tr("Most AI apps that support MCP ask for a command that starts a server. "
                    "Give them this one:"), command.command_line(launch), tr("Command")),
            Step(tr("Or, if the app reads an mcpServers file, add this to it:"),
                 command.config_json(launch), tr("JSON")),
            Step(tr("Restart the app. Snipux's tools show up in its list.")),
        ),
    )
