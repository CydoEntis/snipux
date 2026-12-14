"""What to put in an AI tool's settings to run `snipux mcp` from this
install. No widgets."""

from __future__ import annotations

import json
from pathlib import Path

from .... import setup_desktop


def launcher() -> str:
    """This install's own launcher, in full: an AI tool does not look in
    PATH the way a terminal does, nor expand `~`. `snipux` alone is what is
    left for a checkout with no launcher to point at."""
    found: Path | None = setup_desktop.find_console_script()
    return str(found) if found is not None else "snipux"


def _quoted(path: str) -> str:
    return f'"{path}"' if " " in path else path


def command_line(path: str) -> str:
    return f"{_quoted(path)} mcp"


def claude_code_line(path: str) -> str:
    return f"claude mcp add snipux -- {command_line(path)}"


def config_json(path: str) -> str:
    """Written by `json.dumps`, so a Windows path's backslashes are
    escaped as the file needs."""
    command = json.dumps(path)
    return (
        '{\n  "mcpServers": {\n    "snipux": {\n'
        f'      "command": {command},\n      "args": ["mcp"]\n    }}\n  }}\n}}'
    )
