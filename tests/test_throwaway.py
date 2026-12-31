"""Neither a test nor a tool can reach somebody's own settings."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REAL_HOME
from snipux import setup_desktop
from snipux.config import store

ROOT = Path(__file__).parent.parent
SAVE = "from snipux import setup_desktop; setup_desktop.save_accent('blue')"


def _run(program: str, **changed) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", program], cwd=ROOT, capture_output=True, text=True,
        env={**os.environ, **changed},
    )


def test_somebodys_own_folder_is_an_error():
    own = REAL_HOME / ".config" / "snipux"

    with pytest.raises(RuntimeError, match="throwaway"):
        setup_desktop.save_accent("blue", own)
    with pytest.raises(RuntimeError, match="throwaway"):
        store.read(own)


def test_and_is_one_where_nothing_was_set_up():
    ran = _run(SAVE, XDG_CONFIG_HOME=str(ROOT / "not-temporary"))

    assert ran.returncode != 0 and "throwaway" in ran.stderr
    assert not (ROOT / "not-temporary").exists()


def test_a_tool_has_a_folder_of_its_own():
    ran = _run(
        "from tools import throwaway; home = throwaway.use();"
        f"{SAVE}; print((home / 'snipux' / 'config.json').is_file())",
        XDG_CONFIG_HOME=str(ROOT / "not-temporary"), SNIPUX_THROWAWAY="",
    )

    assert ran.stdout.strip() == "True", ran.stderr
