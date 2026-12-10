"""Pinning in Recents: what is kept, where, and what is never written."""

from __future__ import annotations

import datetime
import os
import stat
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QFile, QRectF
from PySide6.QtWidgets import QApplication

from snipux import output, setup_desktop
from snipux.app.recents.pinned import PinnedCaptures
from snipux.app.recents.removing import remove
from snipux.app.recents.saves import RecentSaves
from snipux.config import pins as store
from snipux.config import store as config_store
from snipux.overlay.picking import Picking
from test_clothesline import make_image, saved


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    folder = tmp_path / "config"
    monkeypatch.setattr(config_store, "default_config_dir", lambda: folder)
    monkeypatch.setattr(output.wlcopy.shutil, "which", lambda name: None)
    output.clear_copy_history()
    yield folder
    output.clear_copy_history()


@pytest.fixture
def saves():
    return RecentSaves(SimpleNamespace(warn=lambda text: None, say=lambda text: None))


@pytest.fixture
def pinned(saves):
    return PinnedCaptures(saves)


def after_a_restart(saves) -> list:
    output.clear_copy_history()
    return PinnedCaptures(saves).entries()


def written(folder) -> list[str]:
    return sorted(path.name for path in folder.rglob("*")) if folder.exists() else []


class TestPrivacy:
    def test_copying_writes_nothing(self, own_config):
        output.copy_image_to_clipboard(make_image())
        output.copy_text_to_clipboard("a password")

        assert written(own_config) == []

    def test_describing_a_copy_writes_nothing(self, own_config, saves, tmp_path):
        output.copy_image_to_clipboard(make_image())
        output.describe_copy(output.copy_history()[0], window="My bank")
        saves.describe(tmp_path / "temporary.webm", window="My bank")

        assert not (own_config / "recents.json").exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
    def test_what_is_pinned_is_the_users_alone(self, pinned):
        output.copy_image_to_clipboard(make_image())
        pinned.pin(output.copy_history()[0])

        mode = lambda path: stat.S_IMODE(os.stat(path).st_mode)
        (picture,) = store.pinned_dir().iterdir()
        assert mode(store.pins_path()) == 0o600
        assert mode(store.pinned_dir()) == 0o700
        assert mode(picture) == 0o600


class TestPinning:
    def test_a_copied_picture_survives_a_restart(self, pinned, saves):
        output.copy_image_to_clipboard(make_image())
        item = output.copy_history()[0]
        output.describe_copy(item, window="Firefox")

        pinned.pin(item)

        assert output.copy_history() == []
        (back,) = after_a_restart(saves)
        assert back.window == "Firefox" and back.copied_at == item.copied_at
        assert back.value.size() == make_image().size()

    def test_copied_words_survive_a_restart(self, pinned, saves):
        output.copy_text_to_clipboard("keep me")

        pinned.pin(output.copy_history()[0])

        assert [entry.value for entry in after_a_restart(saves)] == ["keep me"]

    def test_the_same_pin_is_the_same_entry_each_time(self, pinned):
        output.copy_text_to_clipboard("keep me")
        now = pinned.pin(output.copy_history()[0])

        assert pinned.entries()[0] is now

    def test_unpinning_puts_it_back_in_memory_and_off_disk(self, pinned):
        output.copy_image_to_clipboard(make_image())
        now = pinned.pin(output.copy_history()[0])

        back = pinned.unpin(now)

        assert output.copy_history() == [back]
        assert pinned.entries() == [] and list(store.pinned_dir().iterdir()) == []

    def test_a_pinned_file_stays_where_it_is(self, pinned, saves, tmp_path):
        path = saved(tmp_path / "snip.png")
        saves.add(path)

        pinned.pin(path)

        assert path.exists() and pinned.entries() == [path]
        assert not store.pinned_dir().exists()
        pinned.unpin(path)
        assert pinned.entries() == [] and path in saves.existing()

    def test_a_pinned_file_is_not_pushed_off_by_newer_ones(self, pinned, saves, tmp_path):
        first = saved(tmp_path / "first.png")
        saves.add(first)
        pinned.pin(first)

        for number in range(setup_desktop.RECENT_CAPTURES_MAX + 5):
            saves.add(saved(tmp_path / f"{number}.png"))

        listed = setup_desktop.load_recent_captures()
        assert first in listed
        assert len(listed) == setup_desktop.RECENT_CAPTURES_MAX + 1

    def test_if_it_cannot_be_written_it_stays_a_copy(self, pinned, monkeypatch):
        monkeypatch.setattr(store, "save_pins", lambda pins: False)
        output.copy_image_to_clipboard(make_image())
        item = output.copy_history()[0]

        with pytest.raises(OSError):
            pinned.pin(item)

        assert output.copy_history() == [item]
        assert list(store.pinned_dir().iterdir()) == []

    def test_a_pin_cannot_name_a_file_outside_its_folder(self):
        at = datetime.datetime(2026, 1, 2).isoformat()
        store.save_pins([store.Pin("a", store.IMAGE, at, file="../../secret.png")])

        assert store.load_pins() == []


class TestRemoving:
    def test_a_pinned_copy_goes_with_its_file(self, pinned, saves):
        output.copy_image_to_clipboard(make_image())
        now = pinned.pin(output.copy_history()[0])

        remove(now, saves, pinned)

        assert pinned.entries() == [] and list(store.pinned_dir().iterdir()) == []

    def test_a_pinned_file_the_trash_refuses_stays_pinned(
        self, pinned, saves, tmp_path, monkeypatch
    ):
        path = saved(tmp_path / "snip.png")
        saves.add(path)
        pinned.pin(path)
        monkeypatch.setattr(QFile, "moveToTrash", lambda name: (False, ""))

        remove(path, saves, pinned)

        assert path.exists() and pinned.entries() == [path]


class TestWindowName:
    def picking(self, selection, named=None, active=None):
        monitor = QRectF(0, 0, 1000, 800)
        desk = SimpleNamespace(
            to_absolute_rect=lambda rect: rect,
            monitor_containing=lambda point: monitor,
        )
        return SimpleNamespace(
            window=SimpleNamespace(selection=SimpleNamespace(rect=selection), desk=desk),
            provider=SimpleNamespace(window_named_at=lambda point: named),
            active_window=active,
        )

    def test_the_window_under_the_middle_of_the_selection(self):
        fake = self.picking(QRectF(10, 10, 100, 100), named=("Editor", QRectF()))

        assert Picking.window_name(fake) == "Editor"

    def test_the_one_in_use_where_a_whole_monitor_is_taken(self):
        fake = self.picking(
            QRectF(0, 0, 1000, 800), named=("Under", QRectF()), active=("In use", QRectF())
        )

        assert Picking.window_name(fake) == "In use"

    def test_nothing_where_the_desktop_cannot_say(self):
        assert Picking.window_name(self.picking(QRectF(10, 10, 100, 100))) == ""
        assert Picking.window_name(self.picking(None)) == ""
