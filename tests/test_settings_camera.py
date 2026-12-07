"""The camera rows on the Saving page."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from camera_fakes import FRONT, USB, plug_in
from snipux import platform, setup_desktop
from snipux.settings import SettingsWindow

pytestmark = pytest.mark.usefixtures("gnome_conflict_check")


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(tmp_path):
    """Built when first asked for, so a test can plug cameras in first."""
    built = []

    def build():
        built.append(SettingsWindow(config_dir=tmp_path))
        return built[-1]

    yield build
    for each in built:
        each.close()


def _camera_note(settings):
    labels = settings.saving_pane.findChildren(QLabel)
    return next(label.text() for label in labels if "bubble" in label.text())


def test_off_by_default_mirrored_and_medium(window):
    assert window().saving_pane.camera.values() == {
        "recording_camera": "",
        "camera_bubble_size": "medium",
        "camera_mirror": True,
    }


def test_lists_every_camera_there_is(window, monkeypatch):
    plug_in(monkeypatch, FRONT, USB)

    assert window().saving_pane.camera.camera.values() == ["", FRONT.id, USB.id]


def test_a_chosen_camera_that_is_unplugged_still_shows_as_chosen(
    window, tmp_path, monkeypatch
):
    plug_in(monkeypatch, FRONT)
    setup_desktop.save_recording_camera(USB.id, tmp_path)

    rows = window().saving_pane.camera

    assert rows.camera.value() == USB.id
    assert rows.camera.text() == "Not connected"


def test_what_is_chosen_here_is_saved(window, tmp_path, monkeypatch):
    plug_in(monkeypatch, FRONT)
    settings = window()
    rows = settings.saving_pane.camera

    rows.camera.set_value(FRONT.id)
    rows.size.set_value("small")
    rows.mirror.switch.setChecked(False)
    settings._save()

    assert setup_desktop.load_recording_camera(tmp_path) == FRONT.id
    assert setup_desktop.load_camera_bubble_size(tmp_path) == "small"
    assert setup_desktop.load_camera_mirror(tmp_path) is False


def test_where_windows_cannot_be_placed_the_note_says_so(window, monkeypatch):
    monkeypatch.setattr(platform.current, "places_windows", lambda: False)

    assert "cover" in _camera_note(window())


def test_where_they_can_it_does_not(window, monkeypatch):
    monkeypatch.setattr(platform.current, "places_windows", lambda: True)

    assert "cover" not in _camera_note(window())
