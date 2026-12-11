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


def query(what: str):
    """`hyprctl <what> -j`, parsed; None when it could not be asked."""
    try:
        result = subprocess.run(
            ["hyprctl", what, "-j"],
            capture_output=True,
            text=True,
            timeout=2,
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def clients() -> list[dict] | None:
    """Every window Hyprland has; None when it could not be asked."""
    listed = query("clients")
    if not isinstance(listed, list):
        return None
    return [
        client
        for client in listed
        if isinstance(client, dict) and client.get("address")
    ]


def own_clients() -> list[dict]:
    """Every window Hyprland has for this process; empty on failure."""
    return [client for client in clients() or [] if client.get("pid") == os.getpid()]
