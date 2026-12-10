"""The accent colour: what it changes, and where it comes from."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from snipux import platform, setup_desktop
from snipux.app import looks
from snipux.design import theme, tokens
from snipux.platform import linux, windows
from snipux.settings import SettingsWindow


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def green_afterwards():
    yield
    theme.apply(None)


def everything() -> dict:
    return {
        (owner, name): value
        for owner in vars(tokens).values() if isinstance(owner, type)
        for name, value in vars(owner).items() if isinstance(value, str)
    }


class TestApplying:
    def test_every_accent_changes_and_comes_back(self):
        before = everything()

        theme.apply("#6aa8ff")
        assert tokens.Color.ACCENT == tokens.FlowColor.ACCENT == tokens.PlayerColor.TRIM == "#6aa8ff"
        assert tokens.Win.OK_STRONG == "#6aa8ff"
        assert "#a8e05f" not in everything().values()

        theme.apply(None)
        assert everything() == before

    def test_what_is_drawn_does_not(self):
        inks = list(tokens.INK_SWATCHES)

        theme.apply("#6aa8ff")

        assert tokens.INK_SWATCHES == inks

    @pytest.mark.parametrize("colour", [c for _n, _l, c in tokens.ACCENTS if c])
    def test_each_choice_can_be_read_as_it_is(self, colour):
        assert theme.readable(QColor(colour)).name() == colour

    @pytest.mark.parametrize("colour", ["#000000", "#202020", "#00007f", "#7f0000"])
    def test_a_desktops_own_is_made_light_enough(self, colour):
        theme.apply(colour)

        accent = QColor(tokens.Color.ACCENT)
        assert theme.contrast(accent, QColor(tokens.Win.WINDOW_BG)) >= 4.5
        assert theme.contrast(QColor(tokens.Color.ACCENT_FG), accent) >= 4.5

    @pytest.mark.parametrize("colour", ["", "nonsense", "#12"])
    def test_one_that_is_not_a_colour_is_the_default(self, colour):
        theme.apply(colour)

        assert tokens.Color.ACCENT == "#a8e05f"


class TestTheSetting:
    def test_it_is_green_until_chosen_and_kept(self, tmp_path):
        assert setup_desktop.load_accent(tmp_path) == "green"
        window = SettingsWindow(config_dir=tmp_path)

        window.tray_pane.accent._choose("violet")
        window._save()

        assert setup_desktop.load_accent(tmp_path) == "violet"

    def test_it_is_put_into_effect(self, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_accent", lambda: "blue")
        looks.apply_accent()
        assert tokens.Color.ACCENT == "#6aa8ff"

    @pytest.mark.parametrize("desktop, accent", [("#ff8800", "#ff8800"), (None, "#a8e05f")])
    def test_the_desktops(self, monkeypatch, desktop, accent):
        monkeypatch.setattr(setup_desktop, "load_accent", lambda: "desktop")
        monkeypatch.setattr(platform.current, "desktop_accent", lambda: desktop)

        looks.apply_accent()

        assert tokens.Color.ACCENT == accent


class TestOmarchy:
    @pytest.fixture
    def theme_folder(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.setattr(linux.accent, "_gnome", lambda: None)
        folder = tmp_path / "omarchy" / "current" / "theme"
        folder.mkdir(parents=True)
        return folder

    @pytest.mark.parametrize("name, text", [
        ("colors.toml", 'background = "#111111"\naccent = "#7AA2F7"\n'),
        ("hyprland.conf", "$activeBorderColor = rgb(7aa2f7)\n"),
        ("hyprland.conf", "$activeBorderColor = rgba(7aa2f7ee) rgba(000000ee) 45deg\n"),
    ])
    def test_its_theme(self, theme_folder, name, text):
        (theme_folder / name).write_text(text)

        assert linux.LinuxPlatform().desktop_accent() == "#7aa2f7"

    @pytest.mark.parametrize("text", ["", "accent = 5", "accent = \"#zzzzzz\""])
    def test_a_theme_without_one(self, theme_folder, text):
        (theme_folder / "colors.toml").write_text(text)

        assert linux.LinuxPlatform().desktop_accent() is None


class TestGnome:
    @pytest.mark.parametrize("answer, accent", [("'teal'\n", "#2190a4"), ("'plaid'\n", None)])
    def test_its_setting(self, monkeypatch, answer, accent):
        monkeypatch.setattr(linux.accent, "_omarchy", lambda: None)
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=answer)
        )

        assert linux.accent.desktop_accent() == accent

    def test_none_to_ask(self, monkeypatch):
        def missing(*_args, **_kwargs):
            raise FileNotFoundError

        monkeypatch.setattr(linux.accent, "_omarchy", lambda: None)
        monkeypatch.setattr(subprocess, "run", missing)

        assert linux.accent.desktop_accent() is None


class TestWindows:
    def test_its_colour_is_kept_backwards(self):
        assert windows.accent._hex(0xFFD77800) == "#0078d7"

    def test_one_it_has_not_got(self, monkeypatch):
        def missing(*_args):
            raise FileNotFoundError

        monkeypatch.setattr(windows.accent, "winreg", SimpleNamespace(
            OpenKey=missing, HKEY_CURRENT_USER=0
        ))

        assert windows.WindowsPlatform().desktop_accent() is None
