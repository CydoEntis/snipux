"""`--repair-shortcuts`, which the Windows installer runs before it starts
Snipux: the desktop entries are pointed at the copy just installed whether or
not that start works, and recorded so the start has nothing left to redo."""

from __future__ import annotations

import re
from pathlib import Path

from snipux import platform, setup_desktop
from snipux.app import first_launch
from snipux.app.commands import main
from snipux.app.parser import build_parser

ISS = Path(__file__).resolve().parent.parent / "packaging" / "windows" / "snipux.iss"
TARGET = "C:/Users/someone/AppData/Local/snipux/snipux.exe"


def _installs(monkeypatch, outcome):
    calls = []
    monkeypatch.setattr(
        platform.current, "install_desktop_integration",
        lambda **kwargs: calls.append(kwargs) or outcome,
    )
    monkeypatch.setattr(first_launch, "integration_target", lambda: TARGET)
    return calls


class TestRepairShortcuts:
    def test_points_them_here_and_records_it(self, monkeypatch):
        calls = _installs(monkeypatch, 0)

        assert main(["--repair-shortcuts"]) == 0

        # No shortcut passed, so the ones the user chose are kept.
        assert calls == [{}]
        assert setup_desktop.load_integration_target() == TARGET
        assert setup_desktop.load_integration_revision() == setup_desktop.INTEGRATION_REVISION

    def test_leaves_the_first_launch_its_setup_and_tour(self, monkeypatch):
        _installs(monkeypatch, 0)

        main(["--repair-shortcuts"])

        assert setup_desktop.load_setup_complete() is False

    def test_records_nothing_when_it_could_not(self, monkeypatch):
        _installs(monkeypatch, 1)

        assert main(["--repair-shortcuts"]) == 1
        assert setup_desktop.load_integration_target() != TARGET

    def test_is_not_offered_in_the_help(self):
        assert "--repair-shortcuts" not in build_parser().format_help()


class TestTheInstaller:
    @staticmethod
    def _run_lines() -> list[str]:
        text = ISS.read_text(encoding="utf-8")
        section = re.search(r"^\[Run\]\n(.*?)^\[", text, re.DOTALL | re.MULTILINE).group(1)
        return [line for line in section.splitlines() if line.startswith("Filename:")]

    def test_repairs_the_shortcuts_before_it_starts_snipux(self):
        lines = self._run_lines()
        repair = next(i for i, line in enumerate(lines) if "--repair-shortcuts" in line)
        start = next(i for i, line in enumerate(lines) if "postinstall" in line)

        assert repair < start

    def test_the_repair_waits_hides_and_runs_on_silent_installs(self):
        line = next(line for line in self._run_lines() if "--repair-shortcuts" in line)
        flags = re.search(r"Flags:\s*([^;]*)", line).group(1).split()

        assert "runhidden" in flags and "waituntilterminated" in flags
        assert "postinstall" not in flags and "skipifsilent" not in flags
