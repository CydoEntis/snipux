import pytest
import PySide6
from PySide6.QtCore import qVersion

from snipux import __version__, platform
from snipux.feedback import about, form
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
    for name in ("KDE_FULL_SESSION", "HYPRLAND_INSTANCE_SIGNATURE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")


class TestOsChoice:
    @pytest.mark.parametrize("build, choice", [
        ("10.0.26100", form.WINDOWS_11), ("10.0.22000", form.WINDOWS_11),
        ("10.0.19045", form.WINDOWS_10), ("unreadable", form.WINDOWS_10),
    ])
    def test_windows_11_is_told_by_its_build(self, on_windows, monkeypatch, build, choice):
        monkeypatch.setattr(about.stdlib_platform, "version", lambda: build)

        assert about.os_choice() == choice

    @pytest.mark.parametrize("desktop, choice", [
        ("ubuntu:GNOME", form.GNOME), ("KDE", form.KDE_PLASMA),
        ("Hyprland", form.HYPRLAND), ("XFCE", form.OTHER_LINUX), ("", form.OTHER_LINUX),
    ])
    def test_linux_is_told_by_its_desktop(self, on_linux, monkeypatch, desktop, choice):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", desktop)

        assert about.os_choice() == choice

    def test_anything_else_is_left_to_the_user(self, monkeypatch):
        monkeypatch.setattr(platform, "is_linux", lambda: False)
        monkeypatch.setattr(platform, "is_windows", lambda: False)

        assert about.os_choice() == ""


class TestSessionChoice:
    @pytest.mark.parametrize("session, choice", [
        ("wayland", form.WAYLAND), ("x11", form.X11), ("tty", ""),
    ])
    def test_linux_names_its_session(self, on_linux, monkeypatch, session, choice):
        monkeypatch.setenv("XDG_SESSION_TYPE", session)

        assert about.session_choice() == choice

    def test_windows_has_none(self, on_windows):
        assert about.session_choice() == form.NO_SESSION


class TestSystemLine:
    def test_windows_names_its_release_beside_the_build(self, on_windows, monkeypatch):
        monkeypatch.setattr(about.stdlib_platform, "version", lambda: "10.0.26300")

        line = about.system_line()

        assert line.startswith("Windows 10 (10.0.26300), ")
        assert f"Qt {qVersion()}, PySide6 {PySide6.__version__}" in line
        assert "desktop" not in line

    def test_linux_names_its_desktop(self, on_linux):
        assert "desktop: ubuntu:GNOME" in about.system_line()

    def test_a_bundle_says_so(self, on_windows, monkeypatch):
        monkeypatch.setattr(about.sys, "frozen", True, raising=False)

        assert about.system_line().endswith("bundled build")

    def test_anything_else_is_a_python_package(self, on_windows, monkeypatch):
        monkeypatch.delattr(about.sys, "frozen", raising=False)

        assert about.system_line().endswith("Python package")


def test_this_computer_carries_the_version_as_shown(on_linux):
    assert about.this_computer().version == shown(__version__)
