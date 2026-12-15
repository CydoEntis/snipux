"""An AI app that reads its MCP servers from a JSON file of its own --
Claude Desktop, Cursor -- and putting Snipux in it. No widgets.

The file is the user's and holds their other servers, so only
`mcpServers.snipux` is ever changed. A file that does not read as JSON is
left exactly as it is, the old one is kept beside the new as `.bak`, and the
new one replaces it in one step, so the app never reads half a file.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from ....i18n import tr
from .command import SERVER_NAME, Launch
from .status import CONNECTED, MISSING, NOT_CONNECTED, STALE, ConnectError


class JsonFileApp:
    """`path` is the app's file; the app is installed when its `folder` is
    there, whether or not it has written the file yet."""

    def __init__(self, path: Path, folder: Path):
        self.path = path
        self.folder = folder

    def status(self, launch: Launch) -> str:
        if not self.folder.is_dir():
            return MISSING
        try:
            entry = _servers(_read(self.path), self.path).get(SERVER_NAME)
        except ConnectError:
            return NOT_CONNECTED
        if not isinstance(entry, dict):
            return NOT_CONNECTED
        return CONNECTED if _runs(entry, launch) else STALE

    def connect(self, launch: Launch) -> None:
        document = _read(self.path)
        servers = _servers(document, self.path)
        kept = servers.get(SERVER_NAME)
        # Anything else in an entry the user wrote, such as `env`, stays.
        servers[SERVER_NAME] = {**(kept if isinstance(kept, dict) else {}), **launch.as_entry()}
        document["mcpServers"] = servers
        _write(self.path, document)

    def disconnect(self) -> None:
        document = _read(self.path)
        servers = _servers(document, self.path)
        if servers.pop(SERVER_NAME, None) is None:
            return
        document["mcpServers"] = servers
        _write(self.path, document)


def _runs(entry: dict, launch: Launch) -> bool:
    return entry.get("command") == launch.command and entry.get("args") == list(launch.args)


def _read(path: Path) -> dict:
    """The file's document, `{}` when there is none yet."""
    if not path.exists():
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8") or "{}")
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise _unreadable(path) from error
    if not isinstance(document, dict):
        raise _unreadable(path)
    return document


def _servers(document: dict, path: Path) -> dict:
    servers = document.get("mcpServers", {})
    if not isinstance(servers, dict):
        raise ConnectError(tr(
            "mcpServers in {file} is not a list of servers, so Snipux left the "
            "file alone.", file=str(path),
        ))
    return dict(servers)


def _unreadable(path: Path) -> ConnectError:
    return ConnectError(tr(
        "{file} is not valid JSON, so Snipux left it alone. Fix it, or add "
        "Snipux by hand as shown below.", file=str(path),
    ))


def _write(path: Path, document: dict) -> None:
    scratch = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        scratch.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        os.replace(scratch, path)
    except OSError as error:
        scratch.unlink(missing_ok=True)
        raise ConnectError(tr(
            "Snipux could not write {file}: {why}", file=str(path), why=error.strerror or error,
        )) from error
