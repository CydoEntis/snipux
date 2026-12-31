"""A Snipux tried out beside the installed one leaves that one alone."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from snipux import platform, trial
from snipux.app import first_launch
from snipux.platform.windows import integration

ADDRESSES = "from snipux import handoff; print(handoff.SERVER_NAME, handoff.LEGACY_SERVER_NAME)"

FOLDER = "from snipux.config import store; print(store.default_config_dir().name)"


@pytest.fixture(autouse=True)
def on_trial(monkeypatch):
    monkeypatch.setenv(trial.VARIABLE, "1")


def _said(program: str) -> str:
    """By a process of its own: these are settled as Snipux starts."""
    return subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, env=dict(os.environ),
    ).stdout


def test_it_never_asks_the_installed_one():
    said = _said(ADDRESSES)

    assert "snipux-trial" in said
    assert "snipux-resident" not in said


def test_its_settings_are_its_own():
    assert _said(FOLDER).strip() == "snipux-trial"


def test_no_entry_is_written_for_it(monkeypatch):
    def refuse():
        raise AssertionError("an entry was written")

    monkeypatch.setattr(platform.current, "install_desktop_integration", refuse)

    assert first_launch.set_up_once(lambda said: None) is False


def test_it_does_not_change_what_starts_at_login():
    assert integration.set_start_at_login(False) is False
