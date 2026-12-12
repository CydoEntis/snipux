"""The tool drawer as a widget, apart from any window that uses it: what it
shows, that it changes in place, where it goes and how it slides."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget

from snipux.rail import motion
from snipux.tooldrawer import HEIGHT, TUCK, WIDTH, ColourPicker, Drawer
from snipux.tooldrawer.model import Choice, Colour, Icons, Note, Slider, Width

from overlay_support import pixel


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def host():
    widget = QWidget()
    widget.resize(900, 600)
    widget.show()
    yield widget
    widget.close()


BAR = QRect(200, 400, 500, 42)
BOUNDS = QRectF(0, 0, 900, 600)


def _family(current="rect"):
    choices = tuple(Choice(name, name.title(), icon=name) for name in ("rect", "ellipse", "arrow"))
    return Icons("tool", choices, current)


def _groups(current="rect", size=4):
    return (_family(current), Colour("#ff0000"), Width("size", "Width", 1, 24, size, "#ff0000"))


def _open(host, side="down"):
    drawer = Drawer(host)
    drawer.show_groups(_groups())
    drawer.place(BAR, BOUNDS, side)
    drawer.slide.open()
    return drawer


class TestWhatItShows:
    def test_one_view_per_group_with_a_divider_between(self, host):
        drawer = _open(host)

        assert [type(view).__name__ for view in drawer.views] == [
            "IconsGroup", "ColourChip", "WidthGroup",
        ]
        assert len(drawer._dividers) == 2

    def test_its_size_never_changes(self, host):
        drawer = _open(host)

        drawer.show_groups((Note("Click a mark to change it"),))

        assert drawer.size() == drawer.sizeHint().expandedTo(drawer.size())
        assert (drawer.width(), drawer.height()) == (WIDTH, HEIGHT)

    def test_its_contents_start_at_the_left(self, host):
        drawer = _open(host)

        drawer.show_groups((Note("Click a mark to change it"),))

        assert drawer.views[0].x() < 40

    def test_a_pick_says_its_key_and_value(self, host):
        drawer = _open(host)
        heard = []
        drawer.picked.connect(lambda key, value: heard.append((key, value)))

        drawer.views[0].buttons["ellipse"].click()
        drawer.chip.button.click()

        assert heard == [("tool", "ellipse"), ("picker", None)]


class TestItChangesInPlace:
    def test_the_same_groups_with_new_values_keep_their_views(self, host):
        drawer = _open(host)
        before = list(drawer.views)

        drawer.show_groups(_groups("ellipse", 9))

        assert drawer.views == before
        assert drawer.views[0].buttons["ellipse"].lit
        assert drawer.views[2].readout.text() == "9px"

    def test_a_different_group_is_made_and_the_rest_kept(self, host):
        drawer = _open(host)
        family, chip, width = drawer.views

        drawer.show_groups((family_group := _family(), Colour("#00ff00"),
                            Slider("opacity", "Opacity", 10, 100, 50, "%")))

        assert drawer.views[:2] == [family, chip]
        assert drawer.views[2] is not width
        assert family_group.current == "rect"

    def test_the_lit_buttons_highlight_glides_to_the_next(self, host, monkeypatch):
        drawer = _open(host)
        family = drawer.views[0]
        monkeypatch.setattr(motion, "ENABLED", True)

        drawer.show_groups(_groups("arrow"))
        family.pill._step(0.5)
        halfway = family.pill.current()

        rect, arrow = (QRectF(family.buttons[name].geometry()) for name in ("rect", "arrow"))
        assert family.pill.target == arrow
        assert rect.x() < halfway.x() < arrow.x()


class TestWhereItGoes:
    def test_down_it_tucks_under_the_bars_bottom(self, host):
        drawer = _open(host, "down")

        assert drawer.y() == BAR.bottom() + 1 - TUCK
        assert drawer.geometry().center().x() == pytest.approx(BAR.center().x(), abs=1)

    def test_up_it_tucks_under_the_bars_top(self, host):
        drawer = _open(host, "up")

        assert drawer.geometry().bottom() == BAR.top() - 1 + TUCK

    def test_it_stays_inside_its_bounds(self, host):
        drawer = Drawer(host)
        drawer.show_groups(_groups())

        drawer.place(QRect(0, 400, 120, 42), BOUNDS, "down")
        drawer.slide.open()

        assert drawer.x() == 0

    @pytest.mark.parametrize("side", ["down", "up"])
    def test_its_corners_are_square_against_the_bar_and_round_away(self, host, side):
        drawer = _open(host, side)
        outline = drawer.outline()
        box = outline.boundingRect()
        near_y = box.top() + 0.5 if side == "down" else box.bottom() - 0.5
        far_y = box.bottom() - 0.5 if side == "down" else box.top() + 0.5

        assert outline.contains(QPointF(box.left() + 0.5, near_y))
        assert not outline.contains(QPointF(box.left() + 0.5, far_y))


class TestItSlides:
    def test_shut_it_hides(self, host):
        drawer = _open(host)

        drawer.slide.close()

        assert drawer.isHidden() and not drawer.slide.is_open

    def test_on_its_way_out_it_is_tucked_part_way_and_faded(self, host, monkeypatch):
        drawer = Drawer(host)
        drawer.show_groups(_groups())
        drawer.place(BAR, BOUNDS, "down")
        monkeypatch.setattr(motion, "ENABLED", True)

        drawer.slide.open()
        drawer.slide._step(0.5)

        assert drawer.slide.is_open
        assert BAR.bottom() + 1 - HEIGHT < drawer.y() < BAR.bottom() + 1 - TUCK
        assert drawer.graphicsEffect() is not None
        drawer.slide._step(1.0)
        drawer.slide._done()
        assert drawer.graphicsEffect() is None


class TestItsLook:
    def test_it_is_painted_in_the_rails_colour(self, host):
        drawer = _open(host)

        image = drawer.grab().toImage()

        assert pixel(image, WIDTH - 6, HEIGHT // 2).alpha() == 255

    def test_the_colour_buttons_inside_is_the_colour(self, host):
        drawer = _open(host)
        button = drawer.chip.button

        image = button.grab().toImage()
        centre = pixel(image, button.width() // 2, button.height() // 2)

        assert (centre.red(), centre.green(), centre.blue()) == (255, 0, 0)


class TestThePicker:
    def _picker(self, host):
        picker = ColourPicker(host)
        picker.show_colour("#3366cc", ("#ff0000", "#00ff00"))
        picker.show()
        return picker

    def test_it_shows_the_colour_and_its_recent_ones(self, host):
        picker = self._picker(host)

        assert picker.hex.text() == "3366CC"
        assert len(picker.recent_dots) == 2

    def test_a_hex_typed_is_picked_and_done(self, host):
        picker = self._picker(host)
        heard = []
        picker.colourPicked.connect(lambda colour, done: heard.append((colour, done)))

        picker.hex.setText("12ab34")
        picker.hex.textEdited.emit("12ab34")

        assert ("#12ab34", True) in heard

    def test_a_recent_colour_is_picked_and_the_row_stays(self, host):
        picker = self._picker(host)
        heard = []
        picker.colourPicked.connect(lambda colour, done: heard.append((colour, done)))

        picker.recent_dots[1].click()

        assert heard[-1] == ("#00ff00", True)
        assert len(picker.recent_dots) == 2

    def test_the_eyedropper_is_asked_for(self, host):
        picker = self._picker(host)
        heard = []
        picker.eyedropRequested.connect(lambda: heard.append(True))

        picker.dropper.click()

        assert heard == [True]

    def test_a_drag_on_the_square_is_not_done_until_let_go(self, host):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        picker = self._picker(host)
        heard = []
        picker.colourPicked.connect(lambda colour, done: heard.append(done))
        square = picker.square

        QTest.mousePress(square, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        QTest.mouseRelease(square, Qt.MouseButton.LeftButton, pos=QPoint(60, 40))

        assert heard[0] is False and heard[-1] is True
        assert QColor(picker.colour).saturation() > 0
