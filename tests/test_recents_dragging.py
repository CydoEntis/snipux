"""Dragging something off the clothesline or the stack into another program."""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux import output, platform
from snipux.history import RecentsOverlay, dragging, overlay as overlay_module
from snipux.platform import linux, windows


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def copied(kind, value) -> output.CopiedItem:
    return output.CopiedItem(kind, value, datetime.datetime(2026, 1, 2, 12, 0))


def make_image() -> QImage:
    image = QImage(400, 300, QImage.Format.Format_RGB32)
    image.fill(0xFF3366CC)
    return image


@pytest.fixture
def let_go(monkeypatch):
    """Drags end at once. What was dragged, and what the overlay was then."""
    drags = []

    def end_with(taken):
        def drag_out(entry, source):
            drags.append((entry, source.mask().boundingRect().size(), source.rail.isVisible()))
            source.close()      # its shortcut, pressed half-way
            return taken

        monkeypatch.setattr(overlay_module, "drag_out", drag_out)
        return drags

    return end_with


@pytest.fixture(params=["clothesline", "stack", "grid"])
def overlay(request):
    overlay = RecentsOverlay([copied("text", "it")], [], request.param)
    overlay.resize(1280, 800)
    overlay.show()
    yield overlay
    if not overlay.is_gone():
        overlay.close()


def pull(card, by=QPoint(80, 60)):
    at = card.card_rect().center().toPoint()
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=at)
    QTest.mouseMove(card, at + by)


class TestPullingACard:
    def test_the_overlay_is_out_of_the_way_and_then_gone(self, overlay, let_go):
        drags = let_go(True)
        (card,) = overlay.rail.cards

        pull(card)

        ((entry, mask, rail_shown),) = drags
        assert entry is card.entry
        assert (mask.width(), mask.height(), rail_shown) == (1, 1, False)
        assert not overlay.isVisible()

    def test_it_is_back_when_nothing_took_it(self, overlay, let_go):
        let_go(False)

        pull(overlay.rail.cards[0])

        assert overlay.isVisible() and overlay.rail.isVisible()
        assert overlay.mask().isEmpty()

    def test_the_release_after_it_opens_nothing(self, overlay, let_go):
        let_go(False)
        (card,) = overlay.rail.cards

        pull(card)
        QTest.mouseRelease(
            card, Qt.MouseButton.LeftButton, pos=card.card_rect().center().toPoint()
        )

        assert not overlay.is_looking

    def test_a_shaky_click_is_still_a_click(self, overlay, let_go):
        drags = let_go(True)
        (card,) = overlay.rail.cards

        pull(card, by=QPoint(1, 1))
        QTest.mouseRelease(
            card, Qt.MouseButton.LeftButton,
            pos=card.card_rect().center().toPoint() + QPoint(1, 1),
        )

        assert drags == [] and overlay.rail.selected is card.entry


class TestWhatIsDragged:
    def test_a_saved_file_is_the_file(self, tmp_path):
        path = tmp_path / "snip.png"
        make_image().save(str(path))

        mime = dragging.mime_for(path)

        assert [Path(url.toLocalFile()) for url in mime.urls()] == [path]

    def test_words_are_words(self):
        assert dragging.mime_for(copied("text", "hello")).text() == "hello"

    def test_a_copied_picture_is_offered_as_a_file_too(self, monkeypatch):
        offered = []
        monkeypatch.setattr(
            platform.current, "offer_file",
            lambda mime, name, content: offered.append((name, content)),
        )

        mime = dragging.mime_for(copied("image", make_image()))

        ((name, content),) = offered
        assert mime.hasImage()
        assert name == "Snip 2026-01-02 12-00-00.png"
        assert QImage.fromData(content) == make_image()


class TestTheFileOnLinux:
    @pytest.fixture(autouse=True)
    def in_memory(self, monkeypatch, tmp_path):
        files = linux.dragged_files
        monkeypatch.setattr(files, "_folders", [])
        monkeypatch.setattr(files, "_in_memory", lambda: tmp_path)
        yield
        files.remove_all()

    def test_it_is_where_memory_is(self, tmp_path):
        mime = QMimeData()

        linux.LinuxPlatform().offer_file(mime, "Snip.png", b"png")

        path = Path(mime.urls()[0].toLocalFile())
        assert tmp_path in path.parents
        assert (path.name, path.read_bytes()) == ("Snip.png", b"png")

    def test_quitting_forgets_them(self, tmp_path):
        linux.dragged_files.write("Snip.png", b"png")

        linux.dragged_files.remove_all()

        assert list(tmp_path.iterdir()) == []

    def test_only_the_last_few_are_kept(self, tmp_path):
        for _ in range(linux.dragged_files._KEPT + 3):
            last = linux.dragged_files.write("Snip.png", b"png")

        assert len(list(tmp_path.iterdir())) == linux.dragged_files._KEPT
        assert last.exists()

    def test_what_a_crash_left_is_removed(self, tmp_path):
        (tmp_path / "snipux-dragged-old").mkdir()

        linux.dragged_files.write("Snip.png", b"png")

        assert not (tmp_path / "snipux-dragged-old").exists()

    def test_nowhere_in_memory_is_no_file(self, monkeypatch):
        monkeypatch.setattr(linux.dragged_files, "_in_memory", lambda: None)
        mime = QMimeData()

        linux.LinuxPlatform().offer_file(mime, "Snip.png", b"png")

        assert not mime.hasUrls()


class TestWhatIsInMemory:
    @pytest.mark.parametrize("kind, in_memory", [("tmpfs", True), ("ext4", False)])
    def test_the_innermost_mount_says(self, tmp_path, kind, in_memory):
        mounts = tmp_path / "mounts"
        mounts.write_text(f"/dev/sda / ext4 rw 0 0\nrun /run/user/1 {kind} rw 0 0\n")

        assert linux.dragged_files._is_in_memory("/run/user/1", mounts) is in_memory

    def test_not_known_is_no(self, tmp_path):
        assert not linux.dragged_files._is_in_memory("/run", tmp_path / "missing")


class TestTheFileOnWindows:
    def test_it_is_described_and_carried(self):
        mime = QMimeData()

        windows.WindowsPlatform().offer_file(mime, "Snip é.png", b"png")

        described = bytes(mime.data(windows.dragged_files.DESCRIPTOR))
        assert len(described) == 4 + 592
        assert described[:4] == b"\x01\0\0\0"
        name = described[-520:].decode("utf-16-le").rstrip("\0")
        assert name == "Snip é.png"
        assert int.from_bytes(described[-524:-520], "little") == 3
        assert bytes(mime.data(windows.dragged_files.CONTENTS)) == b"png"
