"""Claude Code, and putting Snipux in it with its own `claude mcp add`.
No widgets.

Claude Code keeps its servers in `~/.claude.json`, a file it rewrites all
the time, so Snipux only reads it, to say where things stand, and leaves
the writing to `claude` itself.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from .... import platform
from ....i18n import tr
from .command import SERVER_NAME, Launch
from .status import CONNECTED, MISSING, NOT_CONNECTED, STALE, ConnectError

_TIMEOUT_SECONDS = 60
_CREATE_NO_WINDOW = 0x08000000
# Where Claude Code's installers put `claude`. A Snipux started from the
# desktop or at login may not have the PATH a terminal has.
_ALSO_LOOKED_IN = (
    (".local", "bin"), (".claude", "local"), (".npm-global", "bin"),
    ("AppData", "Roaming", "npm"), (".bun", "bin"),
)

Run = Callable[..., subprocess.CompletedProcess]


def config_file() -> Path:
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(folder) / ".claude.json" if folder else Path.home() / ".claude.json"


class ClaudeCode:
    """`find` and `run` are `shutil.which` and `subprocess.run`, handed in
    so a test never runs the real `claude`."""

    def __init__(self, config: Path | None = None, *, find=None, run: Run | None = None):
        self.config = config if config is not None else config_file()
        self._find = find or shutil.which
        self._run = run or subprocess.run

    def program(self) -> str | None:
        return self._find("claude", path=_search_path())

    def status(self, launch: Launch) -> str:
        entry = _user_servers(self.config).get(SERVER_NAME)
        if isinstance(entry, dict):
            same = entry.get("command") == launch.command and entry.get("args") == list(launch.args)
            return CONNECTED if same else STALE
        return NOT_CONNECTED if self.program() else MISSING

    def connect(self, launch: Launch) -> None:
        if SERVER_NAME in _user_servers(self.config):
            self.disconnect()
        options = [word for name, value in launch.env for word in ("-e", f"{name}={value}")]
        self._claude(
            "add", "--scope", "user", SERVER_NAME, *options, "--", launch.command, *launch.args
        )

    def disconnect(self) -> None:
        self._claude("remove", "--scope", "user", SERVER_NAME)

    def _claude(self, *words: str) -> None:
        program = self.program()
        if program is None:
            raise ConnectError(tr("Claude Code was not found on this computer."))
        try:
            done = self._run(
                [program, "mcp", *words], capture_output=True, text=True,
                timeout=_TIMEOUT_SECONDS, env={**os.environ, "PATH": _search_path()},
                stdin=subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW if platform.is_windows() else 0,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise ConnectError(tr("Claude Code could not be run: {why}", why=error)) from error
        if done.returncode != 0:
            raise ConnectError(_last_line(done) or tr("Claude Code did not make the change."))


def _user_servers(config: Path) -> dict:
    try:
        servers = json.loads(config.read_text(encoding="utf-8")).get("mcpServers")
    except (OSError, UnicodeDecodeError, ValueError, AttributeError):
        return {}
    return servers if isinstance(servers, dict) else {}


def _search_path() -> str:
    home = Path.home()
    extra = [str(home.joinpath(*parts)) for parts in _ALSO_LOOKED_IN]
    return os.pathsep.join([os.environ.get("PATH", ""), *extra])


def _last_line(done: subprocess.CompletedProcess) -> str:
    said = (done.stderr or "").strip() or (done.stdout or "").strip()
    return said.splitlines()[-1] if said else ""
