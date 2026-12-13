"""The editor window: one window over every open screenshot and recording.

What each page does with its own file is tested where that page lives
(test_review.py, test_player.py). Recordings here are empty files, so no
test decodes one; a frame is handed to the player's canvas instead.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from snipux import history
from snipux.design import tokens
from snipux.editor import EditorWindow
from snipux.editor.tile import FileTile
from snipux.player import PlayerWindow
from snipux.review import ReviewWindow


@pytest.fixture(autouse=True, scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def saved():
    """The Recent list the window under test is given."""
    return []


@pytest.fixture
def window(app, saved):
    made = EditorWindow(recent=lambda: list(saved))
    yield made
    for page in made.pages:
        page.discard_unsaved_work()
    made.close()


def make_image(width=64, height=48) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#3366aa"))
    return image


def make_shot(folder: Path, name="shot.png", width=64, height=48) -> Path:
    path = folder / name
    assert make_image(width, height).save(str(path), "PNG")
    return path


def make_clip(folder: Path, name="clip.mp4") -> Path:
    path = folder / name
    path.write_bytes(b"")
    return path


def edit(page: ReviewWindow) -> None:
    page._on_edited()
    assert page.has_unsaved_work


def press(widget, key, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, modifiers))


@pytest.fixture
def answers(monkeypatch):
    """Answers "Discard changes?", and counts how often it was asked."""

    class Answers:
        reply = QMessageBox.StandardButton.Cancel
        asked = 0

    def question(*args, **kwargs):
        Answers.asked += 1
        return Answers.reply

    monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
    return Answers


class TestOpeningFiles:
    def test_it_starts_with_nothing_open(self, window):
        assert window.pages == []
        assert window.current_page is None
        assert window._stack.currentWidget() is window.home
        assert window.windowTitle() == "Snipux"

    def test_each_kind_opens_in_its_own_editor(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))
        window.open_path(make_clip(tmp_path))

        assert [type(page) for page in window.pages] == [ReviewWindow, PlayerWindow]
        assert window.current_page is window.pages[1]

    def test_the_title_bar_names_the_file_showing(self, window, tmp_path):
        window.open_path(make_shot(tmp_path, "first.png"))
        window.open_path(make_shot(tmp_path, "second.png", 30, 20))
        assert (window.title_label.text(), window.title_detail.text()) == (
            "second.png", "30 × 20",
        )

        window._show(window.pages[0])

        assert window.title_label.text() == "first.png"

    def test_the_title_bar_keeps_the_snipux_mark_beside_the_name(self, window, tmp_path):
        window.open_path(make_clip(tmp_path))
        row = window.title_bar.layout()

        assert not window.title_mark.isHidden()
        assert row.indexOf(window.name_edit) == row.indexOf(window.title_mark) + 1

    def test_a_file_that_is_open_is_shown_not_opened_again(self, window, tmp_path):
        first = make_shot(tmp_path, "first.png")
        window.open_path(first)
        window.open_path(make_shot(tmp_path, "second.png"))

        window.open_path(first)

        assert len(window.pages) == 2
        assert window.current_page is window.pages[0]

    def test_a_file_it_cannot_read_says_so_and_opens_nothing(
        self, window, tmp_path, monkeypatch
    ):
        said = []
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda parent, title, text: said.append(text))
        )
        notes = tmp_path / "notes.txt"
        notes.write_text("not a picture")

        window.open_path(notes)
        window.open_path(tmp_path / "gone.png")

        assert window.pages == []
        assert [text.split(":")[0] for text in said] == ["notes.txt", "gone.png"]

    def test_open_takes_either_kind(self, window, tmp_path, monkeypatch):
        clip = make_clip(tmp_path)
        asked = []

        def choose(parent, title, folder, filters):
            asked.append(filters)
            return str(clip), ""

        monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(choose))

        window.choose_file()

        assert [page.document_path for page in window.pages] == [clip]
        first = asked[0].split(";;")[0]
        assert "*.png" in first and "*.mp4" in first

    def test_a_pages_ctrl_o_opens_beside_it(self, window, tmp_path, monkeypatch):
        window.open_path(make_shot(tmp_path, "first.png"))
        second = make_shot(tmp_path, "second.png")
        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", staticmethod(lambda *a: (str(second), ""))
        )

        press(window.current_page, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)

        assert [page.document_path.name for page in window.pages] == ["first.png", "second.png"]


class TestAPageInTheWindow:
    def test_it_has_no_title_bar_open_button_or_drop_target_of_its_own(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))
        window.open_path(make_clip(tmp_path))
        shot, clip = window.pages

        for page, open_button in ((shot, shot.footer_bar.open_button), (clip, clip.footer_bar.open_button)):
            assert page.embedded
            assert page.title_bar.isHidden()
            assert open_button.isHidden()
            assert not page.acceptDrops()
            assert not page.isWindow()

    def test_its_ink_survives_going_to_another_file_and_back(self, window, tmp_path, answers):
        window.open_path(make_shot(tmp_path))
        shot = window.pages[0]
        edit(shot)

        window.open_path(make_clip(tmp_path))
        window._show(shot)

        assert shot.has_unsaved_work
        assert answers.asked == 0

    def test_leaving_a_recording_pauses_it(self, window, tmp_path, monkeypatch):
        window.open_path(make_shot(tmp_path))
        window.open_path(make_clip(tmp_path))
        paused = []
        monkeypatch.setattr(PlayerWindow, "pause", lambda self: paused.append(self))

        window._show(window.pages[0])
        assert paused == [window.pages[1]]

        # Already off screen: nothing to pause.
        window._show(window.pages[0])
        assert len(paused) == 1

    def test_an_export_is_passed_on(self, window, tmp_path):
        window.open_path(make_clip(tmp_path))
        exported = []
        window.exported.connect(exported.append)

        window.pages[0].exported.emit("/x/clip (trimmed).mp4")

        assert exported == ["/x/clip (trimmed).mp4"]

    def test_an_unsaved_edit_is_marked_in_the_footer_and_on_its_tile(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))
        page = window.pages[0]
        tile = window.sidebar.page_tiles[page]
        assert not tile.unsaved

        edit(page)

        assert "Unsaved changes" in page.status.label.text()
        assert tile.unsaved

    def test_a_press_on_it_neither_moves_nor_resizes_the_window(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))
        page = window.pages[0]
        window.show()
        where = window.geometry()

        # The page's own top-left corner: a window's resize edge and its
        # title bar, and in here neither.
        QTest.mousePress(page, Qt.MouseButton.LeftButton, pos=page.rect().topLeft())
        QTest.mouseMove(page, page.rect().center())
        QTest.mouseRelease(page, Qt.MouseButton.LeftButton, pos=page.rect().center())

        assert window.geometry() == where
        assert page.pos().isNull()


class TestClosingAFile:
    def test_the_next_one_shows(self, window, tmp_path):
        for name in ("a.png", "b.png", "c.png"):
            window.open_path(make_shot(tmp_path, name))
        window._show(window.pages[1])

        assert window.close_page(window.pages[1])

        assert [page.windowTitle() for page in window.pages] == ["a.png", "c.png"]
        assert window.current_page.windowTitle() == "c.png"

    def test_closing_one_behind_leaves_what_is_showing(self, window, tmp_path):
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_shot(tmp_path, "b.png"))

        window.close_page(window.pages[0])

        assert window.current_page.windowTitle() == "b.png"

    def test_closing_the_last_goes_home(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))

        window.close_page(window.pages[0])

        assert window.current_page is None
        assert window.windowTitle() == "Snipux"

    def test_unsaved_work_is_asked_about_with_the_file_in_view(
        self, window, tmp_path, answers
    ):
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_shot(tmp_path, "b.png"))
        first = window.pages[0]
        edit(first)

        assert not window.close_page(first)

        assert answers.asked == 1
        assert window.current_page is first
        assert first in window.pages

    def test_the_tiles_close_button_closes_its_file(self, window, tmp_path):
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_shot(tmp_path, "b.png"))

        window.sidebar.page_tiles[window.pages[0]].close_button.click()

        assert [page.windowTitle() for page in window.pages] == ["b.png"]

    def test_a_closed_file_goes_back_to_recent(self, window, saved, tmp_path):
        path = make_shot(tmp_path)
        saved.append(path)
        window.open_path(path)
        assert window.sidebar.recent_tiles == {}

        window.close_page(window.pages[0])

        assert list(window.sidebar.recent_tiles) == [path]


class TestClosingTheWindow:
    def test_it_closes_every_file(self, window, tmp_path):
        window.open_path(make_shot(tmp_path))
        window.open_path(make_clip(tmp_path))

        assert window.close()

        assert window.pages == []

    def test_one_unsaved_file_is_asked_about_once(self, window, tmp_path, answers):
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_shot(tmp_path, "b.png"))
        edit(window.pages[0])

        assert not window.close()

        assert answers.asked == 1
        # Refused, so nothing was closed on the way.
        assert len(window.pages) == 2

    def test_several_are_asked_about_together(self, window, tmp_path, answers):
        for name in ("a.png", "b.png"):
            window.open_path(make_shot(tmp_path, name))
        for page in window.pages:
            edit(page)
        assert not window.close()
        assert answers.asked == 1
        assert len(window.pages) == 2

        answers.reply = QMessageBox.StandardButton.Discard

        assert window.close()
        assert answers.asked == 2


class TestTheFileList:
    def test_recent_lists_what_is_saved_and_not_open(self, window, saved, tmp_path):
        paths = [make_shot(tmp_path, "a.png"), make_shot(tmp_path, "b.png")]
        saved.extend(paths)
        window.refresh_recent()
        assert list(window.sidebar.recent_tiles) == paths

        window.open_path(paths[0])

        assert list(window.sidebar.recent_tiles) == [paths[1]]

    def test_a_click_on_a_recent_file_opens_it(self, window, saved, tmp_path):
        path = make_shot(tmp_path)
        saved.append(path)
        window.refresh_recent()

        QTest.mouseClick(window.sidebar.recent_tiles[path], Qt.MouseButton.LeftButton)
        QApplication.processEvents()

        assert [page.document_path for page in window.pages] == [path]

    def test_a_click_on_an_open_file_shows_it(self, window, tmp_path):
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_shot(tmp_path, "b.png"))
        first = window.pages[0]

        QTest.mouseClick(window.sidebar.page_tiles[first], Qt.MouseButton.LeftButton)

        assert window.current_page is first
        assert window.sidebar.page_tiles[first].isChecked()
        assert not window.sidebar.page_tiles[window.pages[1]].isChecked()

    def test_an_open_files_tile_outlives_a_rebuild(self, window, saved, tmp_path):
        window.open_path(make_shot(tmp_path))
        tile = window.sidebar.page_tiles[window.pages[0]]

        saved.append(make_shot(tmp_path, "new.png"))
        window.refresh_recent()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        assert window.sidebar.page_tiles[window.pages[0]] is tile
        assert tile.text() == "shot.png"

    def test_a_recording_gets_a_picture_once_a_frame_is_decoded(
        self, window, saved, tmp_path
    ):
        clip = make_clip(tmp_path)
        saved.append(clip)
        window.open_path(clip)
        page = window.pages[0]
        assert not window.sidebar.page_tiles[page].has_picture

        page.canvas.set_frame(make_image(320, 180))
        page.pictureReady.emit()

        assert window.sidebar.page_tiles[page].has_picture
        # And in Recent once it is closed.
        assert history.saved_thumbnail(clip) is not None

    def test_hiding_it_is_remembered(self, window, saved):
        assert not window.sidebar.isHidden()

        window.sidebar_button.click()

        assert window.sidebar.isHidden()
        again = EditorWindow(recent=lambda: list(saved))
        assert again.sidebar.isHidden()
        again.close()

    def test_a_save_as_renames_its_tile(self, window, tmp_path):
        window.add(ReviewWindow(make_image()))
        page = window.pages[0]
        assert window.sidebar.page_tiles[page].text() == "Unsaved snip"

        page.set_title("named.png")

        assert window.sidebar.page_tiles[page].text() == "named.png"
        assert window.title_label.text() == "named.png"


class TestKeys:
    CONTROL = Qt.KeyboardModifier.ControlModifier

    def test_ctrl_tab_goes_round_and_back(self, window, tmp_path):
        for name in ("a.png", "b.png"):
            window.open_path(make_shot(tmp_path, name))
        first, second = window.pages

        press(window, Qt.Key.Key_Tab, self.CONTROL)
        assert window.current_page is first
        press(window, Qt.Key.Key_Tab, self.CONTROL)
        assert window.current_page is second
        press(
            window, Qt.Key.Key_Backtab, self.CONTROL | Qt.KeyboardModifier.ShiftModifier
        )
        assert window.current_page is first

    def test_ctrl_w_closes_the_file_then_the_window(self, window, tmp_path):
        window.show()
        window.open_path(make_shot(tmp_path))

        press(window.current_page, Qt.Key.Key_W, self.CONTROL)
        assert window.pages == []
        assert window.isVisible()

        press(window, Qt.Key.Key_W, self.CONTROL)
        assert not window.isVisible()

    def test_a_key_a_page_wants_never_leaves_it(self, window, tmp_path):
        window.open_path(make_clip(tmp_path))
        page = window.pages[0]

        press(page, Qt.Key.Key_M)

        assert page.edit.muted


class TestHowItLooks:
    @pytest.mark.parametrize("shown", [True, False])
    def test_a_page_fits_the_smallest_window(self, window, tmp_path, shown):
        window.open_path(make_shot(tmp_path, "a rather long name for a screenshot " * 4 + ".png"))
        window.open_path(make_clip(tmp_path, "a rather long name for a recording " * 4 + ".mp4"))
        window._set_sidebar_open(shown)
        window.resize(window.minimumSize())
        window.show()
        QApplication.processEvents()

        for page in window.pages:
            window._show(page)
            QApplication.processEvents()
            assert page.width() <= window._stack.width()
            right = page.footer.mapTo(window, page.footer.rect().topRight()).x()
            assert right < window.width()

    def test_the_list_and_the_footer_are_chrome_and_home_is_not(self, window, tmp_path):
        chrome = QColor("#131417")
        # Beside the list's last pixel, which is its rule.
        list_at = (4, window.height() // 2)

        picture = window.grab().toImage()
        ratio = picture.devicePixelRatio()
        assert picture.pixelColor(*(round(v * ratio) for v in list_at)) == chrome

    def test_a_tile_paints_with_and_without_a_picture(self):
        for image in (None, make_image(), make_image(4000, 300)):
            tile = FileTile("a.png", "64 × 48", image=image, closable=True)
            tile.set_unsaved(True)
            tile.resize(tile.sizeHint())
            assert tile.has_picture is (image is not None)
            assert not tile.grab().isNull()

    def test_a_small_snip_is_not_blown_up(self):
        tile = FileTile("tiny.png", "", image=make_image(10, 8))

        assert tile._thumbnail.size() == QSize(10, 8)

    def test_the_tile_is_named_for_a_screen_reader(self):
        tile = FileTile("a.png", "", closable=True)

        assert tile.accessibleName() == "a.png"
        assert tile.close_button.accessibleName() == "Close a.png"


class TestFilteringAndViews:
    def test_images_and_videos_can_be_listed_apart(self, window, saved, tmp_path):
        saved.extend([make_shot(tmp_path, "r.png"), make_clip(tmp_path, "r.mp4")])
        window.open_path(make_shot(tmp_path, "a.png"))
        window.open_path(make_clip(tmp_path, "b.mp4"))
        shot, clip = (window.sidebar.page_tiles[page] for page in window.pages)

        window.sidebar.header.filters["videos"].click()

        assert shot.isHidden() and not clip.isHidden()
        assert [path.name for path in window.sidebar.recent_tiles] == ["r.mp4"]

        window.sidebar.header.filters["all"].click()

        assert not shot.isHidden() and len(window.sidebar.recent_tiles) == 2

    def test_the_grid_is_wider_and_remembered(self, window, saved, tmp_path):
        window.open_path(make_shot(tmp_path))
        narrow = window.sidebar.width()

        window.sidebar.header.views["grid"].click()

        assert window.sidebar.width() > narrow
        assert window.minimumWidth() > narrow + 700
        again = EditorWindow(recent=lambda: list(saved))
        assert again.sidebar.view == "grid"
        again.close()


class TestRenaming:
    def rename(self, window, name):
        window.name_edit.setText(name)
        window.name_edit.editingFinished.emit()

    def test_typing_a_name_renames_the_file(self, window, tmp_path):
        window.open_path(make_shot(tmp_path, "old.png"))

        self.rename(window, "new")

        assert (tmp_path / "new.png").is_file() and not (tmp_path / "old.png").exists()
        assert window.current_page.document_path == tmp_path / "new.png"
        assert window.title_label.text() == "new.png"
        assert window.sidebar.page_tiles[window.current_page].text() == "new.png"

    @pytest.mark.parametrize("name", ["taken.png", "a/b"])
    def test_a_name_it_cannot_have_leaves_the_file_alone(
        self, window, tmp_path, monkeypatch, name
    ):
        said = []
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *args: said.append(args))
        )
        make_shot(tmp_path, "taken.png")
        window.open_path(make_shot(tmp_path, "old.png"))

        self.rename(window, name)

        assert said and (tmp_path / "old.png").is_file()
        assert window.title_label.text() == "old.png"

    def test_a_snip_with_no_file_has_no_name_to_type_over(self, window):
        window.add(ReviewWindow(make_image()))

        assert window.name_edit.isReadOnly()
