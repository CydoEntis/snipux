"""How this copy was installed, as the daily count names it."""

from __future__ import annotations

import sys

import pytest

from snipux.platform import Platform, darwin, linux, package, windows


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)


@pytest.fixture
def unfrozen(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)


@pytest.mark.parametrize(
    "make", [linux.LinuxPlatform, windows.WindowsPlatform, darwin.DarwinPlatform]
)
class TestACopyPythonRuns:
    def test_pip_says_pip(self, make, unfrozen, monkeypatch):
        monkeypatch.delenv("APPIMAGE", raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: False)

        assert make().build_kind() == "pip"

    def test_a_source_folder_is_other(self, make, unfrozen, monkeypatch):
        monkeypatch.delenv("APPIMAGE", raising=False)
        monkeypatch.setattr(package, "is_source_checkout", lambda: True)

        assert make().build_kind() == "other"


class TestLinux:
    def test_an_appimage(self, frozen, monkeypatch, tmp_path):
        appimage = tmp_path / "Snipux.AppImage"
        appimage.write_bytes(b"running")
        monkeypatch.setenv("APPIMAGE", str(appimage))

        assert linux.LinuxPlatform().build_kind() == "appimage"

    def test_frozen_and_no_appimage_is_the_deb(self, frozen, monkeypatch):
        monkeypatch.delenv("APPIMAGE", raising=False)

        assert linux.LinuxPlatform().build_kind() == "deb"


class TestWindows:
    @pytest.fixture
    def exe(self, frozen, monkeypatch, tmp_path):
        exe = tmp_path / "snipux" / "snipux.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"exe")
        monkeypatch.setattr(sys, "executable", str(exe))
        return exe

    def test_the_installers_build(self, exe):
        (exe.parent / "unins000.exe").write_bytes(b"uninstaller")

        assert windows.WindowsPlatform().build_kind() == "installer"

    def test_any_other_exe_is_the_portable_one(self, exe):
        assert windows.WindowsPlatform().build_kind() == "portable"


def test_a_bundle_nobody_knows_is_other(frozen):
    assert Platform.build_kind(darwin.DarwinPlatform()) == "other"
