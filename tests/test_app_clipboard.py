import re
import shutil
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QImage, qRgb
from PySide6.QtTest import QTest

from app_support import (
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_image,
    qapp,
)
from snipux import output
from snipux.output import (
    copy_file_to_clipboard,
    copy_image_to_clipboard,
    copy_text_to_clipboard,
    save_image,
)


class TestTheClipboardIsSettledBeforeTheOverlayCloses:
    """Every copy is followed at once by the overlay closing. On Wayland the
    compositor only takes a selection from the focused client, and Qt hands
    it over asynchronously -- measured on GNOME 46, Enter toasted "Copied"
    and left the clipboard as it was. Each copy ends with a round trip."""

    @staticmethod
    def _recording(monkeypatch):
        from snipux import output

        events = []
        real = QGuiApplication

        class Recorded:
            @staticmethod
            def clipboard():
                events.append("set")
                return real.clipboard()

            @staticmethod
            def sync():
                events.append("sync")

        monkeypatch.setattr(output.clipboard, "QGuiApplication", Recorded)
        monkeypatch.setattr(output.wlcopy.shutil, "which", lambda binary: None)
        return output, events

    def test_an_image(self, monkeypatch):
        output, events = self._recording(monkeypatch)

        output.copy_image_to_clipboard(make_image())

        assert events == ["set", "sync"]

    def test_text(self, monkeypatch):
        output, events = self._recording(monkeypatch)

        output.copy_text_to_clipboard("words")

        assert events == ["set", "sync"]

    def test_a_file(self, monkeypatch, tmp_path):
        output, events = self._recording(monkeypatch)

        output.copy_file_to_clipboard(tmp_path / "rec.webm")

        assert events == ["set", "sync"]


def _copy_kept() -> None:
    """Let a copy finish its way to `wl-copy`, which is a worker's job."""
    deadline = time.monotonic() + 10
    while output.copies_in_flight():
        assert time.monotonic() < deadline, "the copy never finished"
        QTest.qWait(1)


class TestCopyImageToClipboard:
    def test_always_places_the_image_on_the_qt_clipboard(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        image = make_image()

        copy_image_to_clipboard(image)
        _copy_kept()

        assert QGuiApplication.clipboard().image() == image

    def test_pipes_to_wl_copy_when_present_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None, env=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)
        image = make_image(fill_color=qRgb(1, 2, 3))

        copy_image_to_clipboard(image)
        _copy_kept()

        assert len(calls) == 1
        argv, piped_bytes = calls[0]
        assert argv == ["wl-copy", "--type", "image/png"]
        # Sample pixel colors rather than asserting whole-image equality:
        # QImage.__eq__ also compares format, and a PNG round trip isn't
        # guaranteed to hand back the exact same format as the RGB32
        # source on every Qt build. Matches the sampling convention used
        # throughout test_overlay.py.
        round_tripped = QImage()
        assert round_tripped.loadFromData(piped_bytes)
        assert round_tripped.size() == image.size()
        assert round_tripped.pixelColor(0, 0) == image.pixelColor(0, 0)
        assert round_tripped.pixelColor(
            image.width() - 1, image.height() - 1
        ) == image.pixelColor(image.width() - 1, image.height() - 1)

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )
        image = make_image(fill_color=qRgb(4, 5, 6))

        copy_image_to_clipboard(image)  # must not raise
        _copy_kept()

        assert calls == []
        assert QGuiApplication.clipboard().image() == image

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(self, monkeypatch):
        # A TOCTOU race: shutil.which found it, but the run itself fails.
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)
        image = make_image()

        copy_image_to_clipboard(image)  # must not raise
        _copy_kept()

        assert QGuiApplication.clipboard().image() == image


class TestCopyTextToClipboard:
    def test_always_places_the_text_on_the_qt_clipboard(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: None)

        copy_text_to_clipboard("Hello, world.")
        _copy_kept()

        assert QGuiApplication.clipboard().text() == "Hello, world."

    def test_pipes_to_wl_copy_when_present_on_path(self, monkeypatch):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None, env=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)

        copy_text_to_clipboard("Hello, world.")
        _copy_kept()

        assert calls == [(["wl-copy", "--type", "text/plain"], b"Hello, world.")]

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )

        copy_text_to_clipboard("Second line.")  # must not raise
        _copy_kept()

        assert calls == []
        assert QGuiApplication.clipboard().text() == "Second line."

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(self, monkeypatch):
        # A TOCTOU race: shutil.which found it, but the run itself fails.
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)

        copy_text_to_clipboard("Still here.")  # must not raise
        _copy_kept()

        assert QGuiApplication.clipboard().text() == "Still here."


class TestCopyFileToClipboard:
    """These tests prove the shape of the `QMimeData` this code builds on
    an offscreen Qt clipboard (right URLs, right GNOME flavour, right bytes
    piped to `wl-copy`). They cannot prove a real Nautilus/Explorer/Slack
    window actually paints a file icon -- per docs/design/recording.md,
    that half needs a human on a real GNOME session and a real Windows box.
    """

    def test_puts_a_file_url_on_the_qt_clipboard(self, monkeypatch, tmp_path):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]

    def test_sets_the_gnome_special_flavour_alongside_the_url_list(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        # A space in the directory name is what forces percent-encoding,
        # and it is not a corner case: the default filename pattern
        # ("Screenshot from %Y-%m-%d %H-%M-%S") always contains spaces, so
        # every recording copied to the clipboard goes through this.
        directory = tmp_path / "a b"
        directory.mkdir()
        path = directory / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        mime = QGuiApplication.clipboard().mimeData()
        payload = bytes(mime.data("x-special/gnome-copied-files").data())
        operation, _, uri = payload.partition(b"\n")

        assert operation == b"copy"
        # Spelled out rather than recomputed through the same QUrl call the
        # implementation makes. Asserting `toString()` against `toString()`
        # is exactly what let the unescaped form ship: the test agreed with
        # the bug. A URI with a raw space in it is not a URI.
        assert b" " not in uri
        assert uri.endswith(b"/a%20b/clip.mp4")
        # Both flavours ride on one QMimeData and must name the same file
        # the same way.
        assert uri == bytes(mime.urls()[0].toEncoded())

    def test_pipes_the_uri_list_to_wl_copy_when_present_on_path(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")
        calls = []

        def fake_run(argv, input=None, check=None, timeout=None, env=None):
            calls.append((argv, input))

        monkeypatch.setattr(subprocess, "run", fake_run)
        directory = tmp_path / "a b"
        directory.mkdir()
        path = directory / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)
        _copy_kept()

        assert len(calls) == 1
        argv, piped_bytes = calls[0]
        assert argv == ["wl-copy", "--type", "text/uri-list"]
        # Same rule as the GNOME flavour, and spelled out for the same
        # reason -- text/uri-list carries URIs, so this one is escaped too.
        assert b" " not in piped_bytes
        assert piped_bytes.endswith(b"/a%20b/clip.mp4\n")

    def test_does_not_raise_when_wl_copy_binary_vanishes_before_running(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: f"/usr/bin/{binary}")

        def raising_run(*args, **kwargs):
            raise FileNotFoundError("wl-copy")

        monkeypatch.setattr(subprocess, "run", raising_run)
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)  # must not raise
        _copy_kept()

        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]

    def test_does_not_raise_and_falls_back_to_qt_clipboard_when_wl_copy_absent(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(shutil, "which", lambda binary: None)
        calls = []
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: calls.append((a, k))
        )
        path = tmp_path / "clip.mp4"
        path.write_bytes(b"fake video bytes")

        copy_file_to_clipboard(path)  # must not raise
        _copy_kept()

        assert calls == []
        urls = QGuiApplication.clipboard().mimeData().urls()
        assert urls == [QUrl.fromLocalFile(str(path))]


class TestSaveImage:
    def test_writes_into_the_given_directory_and_returns_the_path(self, tmp_path):
        image = make_image()

        path = save_image(image, tmp_path)

        assert path.parent == tmp_path
        assert path.exists()
        assert QImage(str(path)) == image

    def test_default_filename_derives_from_current_date_and_time(self, tmp_path):
        image = make_image()

        path = save_image(image, tmp_path)

        assert re.fullmatch(r"Screenshot from \d{4}-\d{2}-\d{2} \d{2}-\d{2}-\d{2}\.png", path.name)

    def test_default_directory_is_pictures_under_home_and_is_created(
        self, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        image = make_image()

        path = save_image(image)

        assert path.parent == tmp_path / "Pictures"
        assert path.exists()
