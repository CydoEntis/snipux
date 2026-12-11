"""What the overlay tests share."""

import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, qRgb
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from snipux.capture import CaptureBackend, Frame
from snipux.shapes import Rectangle
from snipux.capture import GeometryProvider, UnsupportedGeometryProvider
from snipux.overlay import OverlayWindow, placement


BASE_COLOR = qRgb(10, 20, 30)


def pixel(image, x, y=None):
    """Sample `image` at a *logical* point.

    `QWidget.grab()` hands back a pixmap at the display's device pixel
    ratio, so on a fractionally-scaled display a logical point is not an
    image index: at 1.5x, logical (100, 100) is image pixel (150, 150).
    Every pixel assertion in this file is written in the logical
    coordinates the painting code itself works in, and reading them
    straight off the grabbed image is what pinned the whole file to a
    scale factor of 1.0 -- 26 tests here failed under QT_SCALE_FACTOR=1.5
    while the painting they check was provably correct.

    Safe on a plain `QImage` too, which reports a ratio of 1.0 and so
    passes the coordinates through untouched. That is why the handful of
    reads against source frames (`frame.image`, `frame.crop(...).image`)
    are left indexing directly: they are never grabbed, so there is
    nothing to convert.
    """
    ratio = image.devicePixelRatio()
    if y is None:  # the QPoint overload this file also uses
        return image.pixelColor(round(x.x() * ratio), round(x.y() * ratio))
    return image.pixelColor(round(x * ratio), round(y * ratio))


@pytest.fixture(scope="module", autouse=True)
def qapp():
    # PySide6 needs a live QApplication to construct any QWidget, even
    # offscreen. Module-scoped so every test in this file shares one.
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def make_frame(
    image_size=(200, 200), logical_size=(200, 200), logical_origin=(0, 0)
) -> Frame:
    image = QImage(*image_size, QImage.Format.Format_RGB32)
    image.fill(BASE_COLOR)
    return Frame(
        image=image,
        logical_origin=QPointF(*logical_origin),
        logical_size=QSizeF(*logical_size),
    )


def _blend(base: QColor, fg: QColor) -> QColor:
    """Plain-Python src-over compositing of `fg` (with its own alpha) atop
    an opaque `base`, to compute what the scrim should look like without
    depending on Qt's own compositor -- what TestOverlayWindow's scrim test
    checks its render against.
    """
    a = fg.alphaF()
    return QColor(
        round(base.red() * (1 - a) + fg.red() * a),
        round(base.green() * (1 - a) + fg.green() * a),
        round(base.blue() * (1 - a) + fg.blue() * a),
    )


class _FakeWindowProvider(GeometryProvider):
    """Reports one fixed window rect for points inside it, None elsewhere."""

    def __init__(self, rect: QRectF):
        self._rect = rect

    def is_available(self) -> bool:
        return True

    def window_at(self, point: QPointF) -> QRectF | None:
        return self._rect if self._rect.contains(point) else None


def _send_move(widget, pos, buttons=Qt.MouseButton.NoButton):
    """A real move event, delivered straight to `widget` -- no dependence on
    which window the OS thinks is active, which QTest.mouseMove has on
    Windows even offscreen."""
    point = QPointF(pos)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        point,
        QPointF(widget.mapToGlobal(point.toPoint())),
        Qt.MouseButton.NoButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def _send_mouse(widget, kind: str, pos: QPoint, buttons) -> None:
    """A left press, or a move, sent straight to `widget` with exactly the
    buttons asked for -- which QTest cannot do for a move with nothing held
    after a press it never released.
    """
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent

    event_type, button = {
        "press": (QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
        "move": (QEvent.Type.MouseMove, Qt.MouseButton.NoButton),
    }[kind]
    event = QMouseEvent(
        event_type,
        QPointF(pos),
        QPointF(widget.mapToGlobal(pos)),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def _styled_overlay(selection=QRect(400, 200, 400, 300)) -> OverlayWindow:
    frame = make_frame(image_size=(1600, 1000), logical_size=(1600, 1000))
    overlay = OverlayWindow(frame)
    overlay.show()
    QTest.qWaitForWindowExposed(overlay)
    overlay.set_selection(selection)
    return overlay


def _wait_until(condition, timeout_ms: int = 10_000) -> None:
    """Run the event loop until `condition()` holds -- bounded, so a wait
    for something that never happens fails instead of hanging the run."""
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        QTest.qWait(1)


def _wait_for_the_grab(overlay) -> None:
    """Let a delayed capture whose countdown has run out take its picture."""
    _wait_until(lambda: not overlay.delayed.counting_down)


def _close_stray_toplevel_windows() -> None:
    """Close every top-level widget still alive from an earlier test.

    None of this file's many other `OverlayWindow`/`Overlay` tests close
    their own instance -- ordinary practice throughout the file, since
    each test builds a fresh one and nothing downstream reads a previous
    test's leftovers. But `TestCaptureModeWindowIntegration`/
    `TestCaptureModeFullScreenIntegration` below depend on a bare hover-
    only `QTest.mouseMove` (no button held) actually reaching the right
    window -- and by the time hundreds of never-closed, same-screen-rect
    top-level windows have piled up over a full run, the offscreen QPA
    platform can misroute that hover to a stale one instead of the
    current test's, a real flake this codebase doesn't otherwise trigger
    (every other interaction in this file is press-driven, which grabs
    the mouse and isn't affected). A clean slate immediately before each
    test in those two classes only -- not a file-wide fixture, so no
    other test's behaviour changes -- keeps that routing unambiguous.
    """
    for widget in QApplication.topLevelWidgets():
        widget.close()


class _FakeCaptureBackend(CaptureBackend):
    """Unlike a `Mock`, this returns a real, distinguishable `Frame` --
    for proving a delayed re-capture's frame came from *this* backend
    rather than merely that `capture()` was called at all. Mirrors
    `test_app.py`'s own `FakeCaptureBackend`.
    """

    def __init__(self, frame: Frame):
        self._frame = frame

    def name(self) -> str:
        return "fake"

    def is_available(self) -> bool:
        return True

    def capture(self) -> Frame:
        return self._frame


class _FailingCaptureBackend(CaptureBackend):
    def name(self) -> str:
        return "failing"

    def is_available(self) -> bool:
        return True

    def capture(self) -> Frame:
        raise RuntimeError("capture failed")


def _mark(start=(150, 210), end=(170, 230)):
    # Inside the selection of every test that counts it: the chip counts
    # the ink that shows, and ink is only ever drawn inside a selection.
    return Rectangle(
        colour=QColor(255, 0, 0), stroke_width=4, start=QPointF(*start), end=QPointF(*end)
    )


# ---------------------------------------------------------------------------
# Chrome on a staggered multi-monitor desktop
# ---------------------------------------------------------------------------
# The floating bar, both popovers and the settings trays used to be clamped
# against `OverlayWindow.size()` -- the whole virtual desktop on X11, where a
# single window spans every monitor. A union of monitors is not a safe place
# to put chrome: unless every monitor is the same height and mounted at the
# same offset, the union contains gaps that no monitor displays, and chrome
# clamped into one of those gaps is invisible while still being, technically,
# inside the window.
#
# The geometry below is a real three-monitor desktop that shows it: a 1440px
# centre monitor flanked by two 1080px monitors mounted ~200px lower. The
# union is 6400x1440; the flanking monitors stop at y=1281 and y=1268.

STAGGERED_LEFT = QRectF(0, 201, 1920, 1080)      # bottom edge y=1281


STAGGERED_CENTRE = QRectF(1920, 0, 2560, 1440)   # full height, the primary


STAGGERED_RIGHT = QRectF(4480, 188, 1920, 1080)  # bottom edge y=1268


STAGGERED = [STAGGERED_CENTRE, STAGGERED_LEFT, STAGGERED_RIGHT]


class _FakeBrowserProvider(UnsupportedGeometryProvider):
    """A geometry provider that answers about a browser, so these tests
    never depend on one actually being open.

    Subclasses the unsupported provider rather than the ABC: everything
    except the one question under test should keep answering "no", which is
    what the real thing does on a platform that cannot enumerate windows.
    """

    def __init__(self, viewport=None, title="Example — Brave"):
        self._viewport = viewport
        self._title = title

    def browser_viewport(self):
        return None if self._viewport is None else (self._title, self._viewport)


def _snipux_on_screen() -> bool:
    return any(widget.isVisible() for widget in QApplication.topLevelWidgets())


class _FakeFocusedWindowProvider(UnsupportedGeometryProvider):
    """Answers `active_window` with each of `answers` in turn, the last
    repeating, and records whether any snipux window was on screen at each
    ask. `available` is `is_available`'s answer."""

    def __init__(self, *answers, available=True):
        self._answers = list(answers)
        self._available = available
        self.asked_while_on_screen: list[bool] = []

    def is_available(self):
        return self._available

    def active_window(self):
        self.asked_while_on_screen.append(_snipux_on_screen())
        if len(self._answers) > 1:
            return self._answers.pop(0)
        return self._answers[0] if self._answers else None


# ---------------------------------------------------------------------------
# A monitor mounted above the others, offset (#49)
# ---------------------------------------------------------------------------
# Read off the reporting machine: three 2560x1440 monitors, two side by side
# and a third mounted above them 1164px in from the left. The frame's origin
# is that third monitor's top edge, so every window-local y is 1440 more than
# its absolute one, and a local-for-absolute slip is a whole monitor's error.
#
# The union has gaps -- x 0..1164 and 3724..5120 above y=0 are on no monitor
# -- and its centre, absolute (2560, 0), is the one point all three monitors
# touch.

ABOVE_MAIN = QRectF(0, 0, 2560, 1440)


ABOVE_SECOND = QRectF(2560, 0, 2560, 1440)


ABOVE_TOP = QRectF(1164, -1440, 2560, 1440)


MOUNTED_ABOVE = [ABOVE_MAIN, ABOVE_SECOND, ABOVE_TOP]


MOUNTED_ABOVE_ORIGIN = (0, -1440)


MOUNTED_ABOVE_SIZE = (5120, 2880)


def _point_the_os_at(monkeypatch, monitor: QRectF) -> None:
    """Put the pointer over `monitor` as far as the OS is concerned, without
    a move event ever reaching the overlay.

    That is the moment right after the shortcut: the OS knows where the
    pointer is and the overlay has not yet seen it move. Stubbed rather than
    driven because `QTest.mouseMove` moves the real global cursor, which every
    later test in the process would then inherit.
    """
    monkeypatch.setattr(
        placement,
        "QCursor",
        SimpleNamespace(pos=lambda: monitor.center().toPoint()),
    )


def click_tool(overlay, tool: str) -> None:
    """A click on the rail's button for `tool`, as the user makes it."""
    slot = next(s for s in overlay.bar._tool_buttons if overlay.bar.slot_tool(s) == tool)
    overlay.bar.pick_slot(slot)


def tray_open(overlay) -> bool:
    """Whether the style tray is up under the rail."""
    return overlay.popups.current is overlay.tools.popup
