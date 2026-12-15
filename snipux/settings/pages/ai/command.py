"""What an AI tool runs to start `snipux mcp` from this install, and that
command written the way each tool wants it. No widgets."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .... import setup_desktop

SERVER_NAME = "snipux"


@dataclass(frozen=True)
class Launch:
    """A program and its arguments, as an MCP client's settings hold them."""

    command: str
    args: tuple[str, ...]
    env: tuple[tuple[str, str], ...] = ()

    def as_entry(self) -> dict:
        """The value under `mcpServers.snipux` in a client's JSON file."""
        entry = {"command": self.command, "args": list(self.args)}
        if self.env:
            entry["env"] = dict(self.env)
        return entry


def launcher() -> Launch:
    """This install's own launcher, in full: an AI tool does not look in
    PATH the way a terminal does, nor expand `~`. A checkout has no
    launcher, so the Python running this one starts the package instead --
    bare `snipux` would name nothing there."""
    found: Path | None = setup_desktop.find_console_script()
    if found is not None:
        return Launch(str(found), ("mcp",))
    # An AI tool starts it in a folder of its own choosing, where a
    # checkout's package is not importable unless it is put on the path.
    checkout = Path(__file__).resolve().parents[4]
    return Launch(sys.executable, ("-m", "snipux", "mcp"), (("PYTHONPATH", str(checkout)),))


def _quoted(word: str) -> str:
    return f'"{word}"' if " " in word else word


def command_line(launch: Launch) -> str:
    return " ".join(_quoted(word) for word in (launch.command, *launch.args))


def claude_code_line(launch: Launch) -> str:
    # The name before `-e`, which takes every word after it up to `--`.
    return " ".join(["claude", "mcp", "add", "--scope", "user", SERVER_NAME,
                     *_env_options(launch), "--", command_line(launch)])


def _env_options(launch: Launch) -> list[str]:
    return [f"-e {_quoted(f'{name}={value}')}" for name, value in launch.env]


def config_json(launch: Launch) -> str:
    """The whole file for a client that has none yet. Written by
    `json.dumps`, so a Windows path's backslashes are escaped as the file
    needs, with `args` kept on one line as people write it."""
    entry = {**launch.as_entry(), "args": _ARGS}
    text = json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)
    return text.replace(json.dumps(_ARGS), json.dumps(list(launch.args)))


_ARGS = "\u0000args"  # held in place by a word no path can contain
