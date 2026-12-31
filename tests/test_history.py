"""`history`: the pictures of what was copied and saved."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from snipux import history
from snipux.history import thumbnails


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def make_image(width=400, height=300, color=0xFF3366CC) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(color)
    return image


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


class TestAPictureWithNothingInIt:
    def _black(self, spot: int = 0) -> QImage:
        image = QImage(320, 180, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.black)
        if spot:
            painter = QPainter(image)
            painter.fillRect(20, 20, spot, spot, Qt.GlobalColor.white)
            painter.end()
        return image

    def test_a_black_one_is(self):
        assert history.is_blank(self._black())

    def test_a_dark_one_with_something_in_it_is_not(self):
        assert not history.is_blank(self._black(spot=60))
