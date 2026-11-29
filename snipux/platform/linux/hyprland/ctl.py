"""Asking the compositor, through `hyprctl`."""

from __future__ import annotations

import json
import os
import subprocess


def evaluate(code: str) -> subprocess.CompletedProcess | None:
    """Run Lua in the compositor. None when it could not be run at all."""
    try:
        return subprocess.run(
            ["hyprctl", "eval", code],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def evaluates(code: str) -> bool:
    """Run Lua in the compositor, and say whether it took it."""
    result = evaluate(code)
    return result is not None and result.returncode == 0


def own_clients() -> list[dict]:
    """Every window Hyprland has for this process; empty on failure."""
    try:
        result = subprocess.run(
            ["hyprctl", "clients", "-j"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        clients = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    if not isinstance(clients, list):
        return []
    return [
        client
        for client in clients
        if isinstance(client, dict)
        and client.get("pid") == os.getpid()
        and client.get("address")
    ]
