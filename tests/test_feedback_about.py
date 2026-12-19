import pytest
import PySide6
from PySide6.QtCore import qVersion

from snipux import __version__, platform
from snipux.feedback import about
from snipux.updates.versions import shown


def _no_os_release():
    raise OSError("no os-release here")


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(platform, "is_linux", lambda: False)
    monkeypatch.setattr(platform, "is_windows", lambda: True)
    monkeypatch.setattr(platform, "os_name", lambda: "Windows")
    monkeypatch.setattr(about.stdlib_platform, "freedesktop_os_release", _no_os_release)
    monkeypatch.setattr(about.stdlib_platform, "release", lambda: "10")


@pytest.fixture
def on_linux(monkeypatch):
    monkeypatch.setattr(platform, "is_linux", lambda: True)
    monkeypatch.setattr(platform, "is_windows", lambda: False)
    monkeypatch.setattr(platform, "os_name", lambda: "Linux")
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")


class TestSystemLine:
    @pytest.mark.parametrize("build, release", [
        ("10.0.26100", "11"), ("10.0.22000", "11"), ("10.0.19045", "10"), ("x", "10"),
    ])
    def test_windows_11_is_told_by_its_build(self, on_windows, monkeypatch, build, release):
        monkeypatch.setattr(about.stdlib_platform, "version", lambda: build)

        line = about.system_line()

        assert line.startswith(f"Windows {release} ({build}), ")
        assert f"Qt {qVersion()}, PySide6 {PySide6.__version__}" in line
        assert "desktop" not in line and "session" not in line

    def test_linux_names_its_desktop_and_session(self, on_linux):
        line = about.system_line()

        assert "desktop: ubuntu:GNOME" in line
        assert "session: wayland" in line

    def test_it_says_how_snipux_was_installed(self, on_windows, monkeypatch):
        monkeypatch.setattr(platform.current, "build_kind", lambda: "portable")

        assert about.system_line().endswith("build: portable")


class TestThisComputer:
    def test_it_carries_the_version_as_shown(self, on_linux):
        assert about.this_computer().version == shown(__version__)

    @pytest.mark.parametrize(
        "fixture, os_name", [("on_linux", "linux"), ("on_windows", "windows")]
    )
    def test_the_os_is_named_in_one_lower_case_word(self, request, fixture, os_name):
        request.getfixturevalue(fixture)

        assert about.this_computer().os == os_name
