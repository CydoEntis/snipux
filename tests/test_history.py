"""`history.py`: the panel of recent copies and saves."""

import datetime
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from snipux import history, output
from snipux.history import thumbnails
from snipux.history.card import Card


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def make_image(width=400, height=300, color=0xFF3366CC) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(color)
    return image


def copied(kind, value) -> output.CopiedItem:
    return output.CopiedItem(kind, value, datetime.datetime.now())


def save_png(path: Path, image: QImage | None = None) -> Path:
    (image or make_image()).save(str(path), "PNG")
    return path


class TestSavedThumbnail:
    @pytest.fixture(autouse=True)
    def _empty_cache(self):
        thumbnails._thumbnails.clear()
        yield
        thumbnails._thumbnails.clear()

    def test_an_image_is_scaled_down_to_the_thumbnail_edge(self, tmp_path):
        path = save_png(tmp_path / "big.png", make_image(2000, 1000))

        thumb = history.saved_thumbnail(path)

        assert thumb.width() == thumbnails._THUMB_EDGE

    def test_the_file_is_decoded_at_thumbnail_size(self, tmp_path, monkeypatch):
        # Reading the whole picture and then shrinking it holds a full-size
        # copy of every recent save, on the UI thread, to make a 640px one.
        path = save_png(tmp_path / "big.png", make_image(2000, 1000))
        asked_for = []

        class WatchedReader(thumbnails.QImageReader):
            def read(self):
                asked_for.append(self.scaledSize())
                return super().read()

        monkeypatch.setattr(thumbnails, "QImageReader", WatchedReader)

        thumb = history.saved_thumbnail(path)

        assert (thumb.width(), thumb.height()) == (thumbnails._THUMB_EDGE, thumbnails._THUMB_EDGE // 2)
        assert [(size.width(), size.height()) for size in asked_for] == [
            (thumbnails._THUMB_EDGE, thumbnails._THUMB_EDGE // 2)
        ]

    def test_a_small_image_is_not_scaled_up(self, tmp_path):
        path = save_png(tmp_path / "small.png", make_image(40, 30))

        thumb = history.saved_thumbnail(path)

        assert (thumb.width(), thumb.height()) == (40, 30)

    def test_a_capture_just_saved_is_not_read_back_from_its_file(self, tmp_path, monkeypatch):
        image = make_image(2000, 1000)
        path = save_png(tmp_path / "just saved.png", image)

        history.remember_thumbnail(path, image)

        def never(*_args):
            raise AssertionError("the file was read again")

        monkeypatch.setattr(thumbnails, "QImageReader", never)
        thumb = history.saved_thumbnail(path)
        assert (thumb.width(), thumb.height()) == (thumbnails._THUMB_EDGE, thumbnails._THUMB_EDGE // 2)

    def test_a_file_changed_since_it_was_remembered_is_read_again(self, tmp_path):
        import os

        path = save_png(tmp_path / "edited.png", make_image(2000, 1000))
        history.remember_thumbnail(path, make_image(2000, 1000))
        save_png(path, make_image(300, 300))
        stamp = path.stat().st_mtime_ns + 5_000_000_000
        os.utime(path, ns=(stamp, stamp))

        assert history.saved_thumbnail(path).width() == 300

    def test_the_cache_holds_a_bounded_number_of_thumbnails(self, tmp_path):
        # Days of saves used to leave a thumbnail behind for every one.
        paths = [
            save_png(tmp_path / f"snip {n}.png", make_image(20, 20))
            for n in range(thumbnails._THUMBNAIL_CACHE_MAX + 5)
        ]

        for path in paths:
            history.saved_thumbnail(path)

        assert len(thumbnails._thumbnails) == thumbnails._THUMBNAIL_CACHE_MAX
        assert paths[-1] in thumbnails._thumbnails
        assert paths[0] not in thumbnails._thumbnails

    def test_a_thumbnail_just_asked_for_outlives_older_ones(self, tmp_path):
        paths = [
            save_png(tmp_path / f"snip {n}.png", make_image(20, 20))
            for n in range(thumbnails._THUMBNAIL_CACHE_MAX)
        ]
        for path in paths:
            history.saved_thumbnail(path)

        history.saved_thumbnail(paths[0])
        history.saved_thumbnail(save_png(tmp_path / "one more.png", make_image(20, 20)))

        assert paths[0] in thumbnails._thumbnails
        assert paths[1] not in thumbnails._thumbnails

    def test_warming_fills_the_cache_and_then_says_so(self, tmp_path):
        path = save_png(tmp_path / "recent.png", make_image(2000, 1000))
        warmup = history.ThumbnailWarmup([path, tmp_path / "gone.png"])
        done = []
        warmup.finished.connect(lambda: done.append(True))

        warmup._run()

        assert done == [True]
        assert path in thumbnails._thumbnails

    def test_a_recording_or_missing_file_has_none(self, tmp_path):
        video = tmp_path / "clip.mp4"
        video.write_bytes(b"not really a video")

        assert history.saved_thumbnail(video) is None
        assert history.saved_thumbnail(tmp_path / "gone.png") is None


class TestHistoryPanel:
    def test_opens_on_copied_with_one_card_per_copy(self):
        panel = history.HistoryPanel(
            [copied("image", make_image()), copied("text", "hello"),
             copied("file", Path("clip.webm"))],
            [],
        )

        assert panel.current_tab == "Copied"
        assert len(panel.cards) == 3
        assert panel.cards[1].preview.text() == "hello"
        assert panel.cards[0].preview.pixmap() is not None
        panel.grab()

    def test_the_saved_tab_lists_files_with_an_open_button(self, tmp_path):
        path = save_png(tmp_path / "snip.png")
        panel = history.HistoryPanel([], [path])

        panel.tab_buttons["Saved"].click()

        assert panel.current_tab == "Saved"
        assert len(panel.cards) == 1
        assert panel.cards[0].open_button is not None
        panel.grab()

    def test_an_empty_tab_paints_a_note_instead(self):
        panel = history.HistoryPanel([], [])

        assert panel.cards == []
        panel.grab()

    def test_clicking_a_card_asks_for_that_entry_to_be_copied(self):
        item = copied("text", "the one")
        panel = history.HistoryPanel([item], [])
        asked = []
        panel.copy_requested.connect(asked.append)
        panel.resize(history.PANEL_W, 600)
        panel.show()

        card = panel.cards[0]
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
        panel.close()

        assert asked == [item]

    def test_open_asks_for_the_saved_file(self, tmp_path):
        path = save_png(tmp_path / "snip.png")
        panel = history.HistoryPanel([], [path])
        panel.show_tab("Saved")
        asked = []
        panel.open_requested.connect(asked.append)

        panel.cards[0].open_button.click()

        assert asked == [path]

    def test_refresh_keeps_the_tab_it_was_on(self, tmp_path):
        panel = history.HistoryPanel([], [])
        panel.show_tab("Saved")

        panel.refresh([], [save_png(tmp_path / "new.png")])

        assert panel.current_tab == "Saved"
        assert len(panel.cards) == 1

    def test_a_scrolling_list_is_not_wider_than_the_panel_shows(self, tmp_path):
        items = [copied("image", make_image(800, 600)) for _ in range(6)]
        items.append(copied("file", Path("Recording from a very long time ago " * 4 + ".webm")))
        items.append(copied("text", "unbroken" * 60))
        panel = history.HistoryPanel(items, [])
        panel.resize(history.PANEL_W, 500)
        panel.show()
        QApplication.processEvents()

        viewport = panel._scroll.viewport().width()
        assert [card.width() <= viewport for card in panel.cards] == [True] * len(items)
        panel.close()

    def test_escape_closes_it(self):
        panel = history.HistoryPanel([], [])
        panel.show()

        QTest.keyClick(panel, Qt.Key.Key_Escape)

        assert not panel.isVisible()


class TestHistoryFromTheKeyboard:
    def test_a_card_is_reached_named_and_pressed(self):
        panel = history.HistoryPanel([copied("text", "some words")], [])
        chosen = []
        panel.copy_requested.connect(chosen.append)
        card = panel.findChildren(Card)[0]

        assert card.focusPolicy() & Qt.FocusPolicy.TabFocus
        assert card.accessibleName().startswith("some words")
        QTest.keyClick(card, Qt.Key.Key_Return)

        assert [item.value for item in chosen] == ["some words"]
        panel.close()
