"""Putting a picture on a backdrop: what it looks like, and the editor's part."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication

from snipux import setup_desktop
from snipux.backdrop import GROUNDS, Backdrop, corner, margin, put_on
from snipux.review import ReviewWindow, saving


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def picture(width: int = 400, height: int = 300, colour: str = "#336699") -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    return image


class TestPuttingItOn:
    @pytest.mark.parametrize("ground", GROUNDS)
    def test_there_is_room_around_it_and_it_is_untouched(self, ground):
        backdrop = Backdrop(ground=ground)
        room = margin(QSize(400, 300), backdrop)

        result = put_on(picture(), backdrop)

        assert room > 0
        assert result.size() == QSize(400 + 2 * room, 300 + 2 * room)
        for x, y in ((0, 150), (399, 150), (200, 0), (200, 150), (200, 299)):
            assert result.pixelColor(room + x, room + y).name() == "#336699"

    def test_its_corners_are_rounded(self):
        backdrop = Backdrop(ground="paper", rounding=32, shadow=False)
        room = margin(QSize(400, 300), backdrop)

        result = put_on(picture(), backdrop)

        assert corner(QSize(400, 300), backdrop) == 32
        assert result.pixelColor(room, room).name() == "#eceef1"

    def test_they_need_not_be(self):
        backdrop = Backdrop(ground="paper", padding=0, rounding=0)

        assert put_on(picture(), backdrop).convertToFormat(
            QImage.Format.Format_RGB32
        ) == picture()

    def test_see_through_is(self):
        result = put_on(picture(), Backdrop(ground="none", shadow=False))

        assert result.pixelColor(0, 0).alpha() == 0

    @pytest.mark.parametrize("shadow", [True, False])
    def test_the_shadow_is_under_it(self, shadow):
        backdrop = Backdrop(ground="paper", shadow=shadow)
        room = margin(QSize(400, 300), backdrop)

        below = put_on(picture(), backdrop).pixelColor(room + 200, room + 302)

        assert (below.lightness() < 236) is shadow

    def test_the_picture_itself_blurred(self):
        result = put_on(picture(colour="#ff0000"), Backdrop(ground="picture", shadow=False))

        edge = result.pixelColor(1, 1)
        assert edge.red() > 100 and edge.green() < 20

    def test_a_strips_corners_are_never_more_than_half_of_it(self):
        assert corner(QSize(2000, 20), Backdrop(rounding=32)) == 10

    def test_the_room_is_in_the_pictures_pixels(self):
        assert margin(QSize(2000, 20), Backdrop(padding=70)) == 70

    def test_a_screens_scale_does_not_change_it(self):
        scaled = picture()
        scaled.setDevicePixelRatio(2)
        backdrop = Backdrop(ground="paper", rounding=0, shadow=False)

        assert put_on(scaled, backdrop) == put_on(picture(), backdrop)


class TestRemembering:
    def test_it_comes_back(self, tmp_path):
        backdrop = Backdrop("sea", 70, 0, False)

        setup_desktop.save_backdrop(backdrop, tmp_path)

        assert setup_desktop.load_backdrop(tmp_path) == backdrop

    @pytest.mark.parametrize("stored", [
        None, [], "sea", {"ground": "lava", "padding": 900, "rounding": True, "shadow": 1},
        {"ground": ["sea"], "padding": "4"},
    ])
    def test_what_makes_no_sense_is_the_default(self, stored):
        assert Backdrop.from_dict(stored) == Backdrop()


@pytest.fixture
def window(tmp_path, monkeypatch):
    kept = {"backdrop": Backdrop()}
    monkeypatch.setattr(setup_desktop, "load_backdrop", lambda: kept["backdrop"])
    monkeypatch.setattr(
        setup_desktop, "save_backdrop", lambda backdrop: kept.update(backdrop=backdrop)
    )
    window = ReviewWindow(picture())
    window.kept = kept
    yield window
    window.discard_unsaved_work()
    window.close()


class TestInTheEditor:
    def test_one_click_puts_it_on_one(self, window):
        window.footer_bar.backdrop_button.click()

        image = window._canvas.finished_image()
        assert image.width() == 400 + 2 * 48
        assert window.has_unsaved_work
        assert not window.backing.is_open()
        assert window.footer_bar.save_button.text() == "Save with backdrop"

    def test_another_takes_it_off(self, window):
        window.footer_bar.backdrop_button.click()
        window.footer_bar.backdrop_button.click()

        assert window._canvas.finished_image().size() == QSize(400, 300)
        assert window.footer_bar.save_button.text() == "Save"

    def test_the_caret_opens_and_closes_the_panel(self, window):
        window.footer_bar.backdrop_caret.click()
        assert window.backing.is_open() and not window.backing.is_on

        window.footer_bar.backdrop_caret.click()
        assert not window.backing.is_open()

    def test_choosing_turns_it_on(self, window):
        window.footer_bar.backdrop_caret.click()
        panel = window.backing.panel

        panel.swatches["charcoal"].click()
        panel.padding.setValue(0)
        panel.shadow.click()

        assert window._canvas.backdrop == Backdrop("charcoal", 0, 10, False)
        assert panel.swatches["charcoal"].is_selected
        assert not panel.swatches["dusk"].is_selected
        assert panel.switch.isChecked()

    def test_the_switch_takes_it_off(self, window):
        window.footer_bar.backdrop_button.click()
        window.footer_bar.backdrop_caret.click()

        window.backing.panel.switch.click()

        assert window._canvas.finished_image().size() == QSize(400, 300)
        assert window.backing.is_open()

    def test_escape_puts_the_panel_away(self, window):
        window.footer_bar.backdrop_button.click()
        window.footer_bar.backdrop_caret.click()

        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        ))

        assert not window.backing.is_open()
        assert window._canvas.backdrop is not None

    def test_it_is_painted_as_it_will_be(self, window):
        window.footer_bar.backdrop_button.click()
        window.backing.panel.swatches["charcoal"].click()
        window.backing.panel.shadow.click()
        window.grab()

        shown = window._canvas.grab().toImage()
        rect = window._canvas.picture_rect()
        ratio = shown.devicePixelRatio()
        at = lambda x, y: shown.pixelColor(int(x * ratio), int(y * ratio)).name()
        assert at(rect.center().x(), rect.center().y()) == "#336699"
        assert at(rect.left() - 8, rect.center().y()) == "#26282d"

    def test_only_the_part_that_is_kept_is_put_on_it(self, window):
        window._canvas.crop.kept = QRect(0, 0, 100, 80)
        window.footer_bar.backdrop_button.click()

        room = margin(QSize(100, 80), Backdrop())
        assert window._canvas.finished_image().size() == QSize(100 + 2 * room, 80 + 2 * room)
        assert window._canvas.finished_size == window._canvas.finished_image().size()

    def test_all_of_the_picture_is_shown_to_crop(self, window):
        window.footer_bar.backdrop_caret.click()
        window.crop_mode.begin()

        assert not window.backing.is_open()
        assert window._canvas.room_around() == 0

    def test_what_was_chosen_is_where_the_next_begins(self, window):
        window.footer_bar.backdrop_caret.click()

        window.backing.panel.swatches["slate"].click()

        assert window.kept["backdrop"].ground == "slate"

    def test_another_picture_is_not_on_one(self, window, tmp_path):
        path = tmp_path / "other.png"
        picture(50, 50).save(str(path))
        window.footer_bar.backdrop_button.click()
        window.discard_unsaved_work()

        window.open_path(path)

        assert window._canvas.finished_image().size() == QSize(50, 50)
        assert not window.backing.is_open()

    def test_there_is_nothing_to_put_on_one(self):
        assert not ReviewWindow().footer_bar.backdrop_button.isEnabled()


class TestEveryNewCapture:
    def test_ticking_the_box_is_kept(self, window):
        window.footer_bar.backdrop_caret.click()

        window.backing.panel.always.click()

        assert setup_desktop.load_backdrop_always()

    def test_a_capture_starts_on_it_with_nothing_to_save(self, window):
        setup_desktop.save_backdrop_always(True)

        window.start_as_capture()

        assert window.backing.is_on
        assert not window.has_unsaved_work
        assert window.footer_bar.save_button.text() == "Save with backdrop"

    def test_unless_it_was_not_asked_for(self, window):
        window.start_as_capture()

        assert not window.backing.is_on


class TestWriting:
    @pytest.mark.parametrize("name, corner", [("a.png", 0), ("a.jpg", 255), ("a.bmp", 255)])
    def test_see_through_is_white_where_it_cannot_be(self, tmp_path, name, corner):
        image = put_on(picture(), Backdrop(ground="none", shadow=False))

        assert saving.write(image, tmp_path / name)

        at = QImage(str(tmp_path / name)).pixelColor(0, 0)
        assert at.alpha() == (0 if corner == 0 else 255)
        assert corner == 0 or at.red() > 250
