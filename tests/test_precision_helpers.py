import math

from PySide6.QtCore import QPointF, QRect
from PySide6.QtGui import QColor, QImage

from snipux import setup_desktop
from snipux.app.grab import grab
from snipux.capture import BackendRegistry
from snipux.marks import begin_stroke, extend_stroke
from snipux.overlay.loupe import rgb_of
from snipux.player.closeups import fromtaps
from snipux.recording.taps import Tap


def _drawn(tool, point, constrain=True):
    shape = begin_stroke(tool, QPointF(0, 0), colour=QColor("red"), stroke_width=2)
    extend_stroke(shape, point, constrain=constrain)
    return shape


def test_shift_levels_a_nearly_flat_line():
    end = _drawn("line", QPointF(100, 8)).end
    assert math.isclose(end.x(), 100) and math.isclose(end.y(), 0, abs_tol=1e-9)


def test_shift_puts_an_arrow_on_the_diagonal():
    end = _drawn("arrow", QPointF(90, -110)).end
    assert math.isclose(end.x(), -end.y())


def test_shift_squares_a_box_whichever_way_it_is_dragged():
    assert _drawn("rect", QPointF(-40, 10)).end == QPointF(-40, 40)


def test_shift_makes_a_freehand_stroke_straight():
    shape = _drawn("pen", QPointF(30, 40), constrain=False)
    extend_stroke(shape, QPointF(100, 5), constrain=True)
    assert len(shape.points) == 2 and math.isclose(shape.points[1].y(), 0, abs_tol=1e-9)


def test_rgb():
    assert rgb_of(QColor("#102030")) == "rgb(16, 32, 48)"


class _Registry(BackendRegistry):
    def capture(self):
        image = QImage(6, 4, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))
        return type("Frame", (), {"image": image})()


def test_grab_writes_a_png(tmp_path):
    target = tmp_path / "desk.png"
    assert grab(str(target), _Registry()) == 0
    assert QImage(str(target)).width() == 6


def test_grab_writes_to_standard_output(capsysbinary):
    assert grab("-", _Registry()) == 0
    assert capsysbinary.readouterr().out.startswith(b"\x89PNG")


def test_ring_colour_and_size(tmp_path):
    size = QRect(0, 0, 1000, 1000)
    tap = [Tap(1.0, (0.5, 0.5))]
    plain, = fromtaps.rings(tap, size)
    big, = fromtaps.rings(tap, size, "#ff0000", 2.0)
    assert big.colour == QColor("#ff0000")
    assert big.end.x() - big.start.x() == 2 * (plain.end.x() - plain.start.x())
    assert setup_desktop.load_click_ring_size(tmp_path) == "medium"
    setup_desktop.save_click_ring_size("large", tmp_path)
    assert setup_desktop.load_click_ring_size(tmp_path) == "large"
