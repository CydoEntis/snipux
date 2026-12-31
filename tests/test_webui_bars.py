"""The bars, menus and cards over the desktop, drawn by the one page none of
them holds."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys

import pytest
from PySide6.QtCore import QRect, QSize

from review_support import make_image, qapp  # noqa: F401
from snipux.flowbars import DrawBar, RecordingBar, ReplayBar
from snipux.livedraw.session import LIVE_TOOLS
from snipux.resultcard.card import ResultCard
from snipux.resultcard.content import CardAction, CardContent
from snipux.webui import paint_with_entis
from snipux.webui.atlas import Atlas
from snipux.webui.mirror import Mirror

PRESS_PAUSE = """
import os, sys
from PySide6.QtCore import QEvent, QEventLoop, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from snipux.app.resident import ensure_qapplication
from snipux.flowbars import RecordingBar
from snipux.webui import paint_with_entis, studio, wake

app = ensure_qapplication()
wake()
loop = QEventLoop()
bar = RecordingBar()
bar.set_live("0:12")
bar.pauseClicked.connect(lambda: (print("paused"), loop.quit()))

def press():
    if not studio.is_ready():
        return
    paint_with_entis(bar)
    bar.show()
    if not bar.painted.is_live:
        return
    at = QPointF(bar.pause_button.mapTo(bar, bar.pause_button.rect().center()))
    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    for kind, button, held in (
        (QEvent.Type.MouseMove, none, none),
        (QEvent.Type.MouseButtonPress, left, left),
        (QEvent.Type.MouseButtonRelease, left, none),
    ):
        app.sendEvent(bar.painted, QMouseEvent(
            kind, at, bar.mapToGlobal(at), button, held, Qt.KeyboardModifier.NoModifier))

again = QTimer(interval=300)
again.timeout.connect(press)
again.start()
def give_up():
    drawn = getattr(bar, "painted", None)
    print("ready:", studio.is_ready(), "live:", drawn and drawn.is_live, file=sys.stderr)
    loop.quit()

QTimer.singleShot(40000, give_up)
loop.exec()
sys.stdout.flush()
os._exit(0)
"""


@pytest.mark.skipif(
    importlib.util.find_spec("PySide6.QtWebEngineWidgets") is None, reason="no Qt WebEngine"
)
def test_a_press_on_the_picture_presses_the_bar():
    ran = subprocess.run(
        [sys.executable, "-c", PRESS_PAUSE], capture_output=True, text=True, timeout=60,
        env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
    )

    assert "paused" in ran.stdout, ran.stderr


class TestWithoutThePage:
    def test_the_qt_look_can_be_asked_for(self, qapp, monkeypatch):  # noqa: F811
        monkeypatch.setenv("SNIPUX_UI", "qt")
        bar = RecordingBar()

        paint_with_entis(bar)

        assert getattr(bar, "painted", None) is None


class TestWhatThePageIsTold:
    def test_a_recording_bar(self, qapp):  # noqa: F811
        bar = RecordingBar()
        bar.set_live("0:12")
        pressed = []
        bar.stopClicked.connect(lambda: pressed.append("stop"))
        mirror = Mirror(bar)
        node = mirror.describe()

        mirror.act(node["controls"]["stop"], "press", None)

        assert node["kind"] == "recording"
        assert pressed == ["stop"]

    def test_a_card_and_its_actions(self, qapp):  # noqa: F811
        copied = []
        card = ResultCard(CardContent(
            title="Copied and saved", picture=make_image(),
            actions=(CardAction("copy", "Copy", lambda _card: copied.append(True)),),
        ))
        mirror = Mirror(card)
        node = mirror.describe()

        mirror.act(node["actions"][0]["id"], "press", None)

        assert node["title"] == "Copied and saved"
        assert copied == [True]

    def test_every_control_is_where_qt_has_it(self, qapp):  # noqa: F811
        bar = ReplayBar([(15, "15 s"), (30, "30 s")], "No window here")
        bar.show()
        boxes = {node.get("text"): node["box"] for node in Mirror(bar).describe()["children"]}
        button = bar.length_buttons[15]
        corner = button.mapTo(bar, button.rect().topLeft())

        assert boxes["15 s"] == [corner.x(), corner.y(), button.width(), button.height()]
        bar.close()

    def test_a_colour_is_picked(self, qapp):  # noqa: F811
        bar = DrawBar(LIVE_TOOLS, None)
        picked = []
        bar.colourChosen.connect(picked.append)
        mirror = Mirror(bar)
        mirror.describe()

        mirror.act(mirror.known(bar.swatches[2]), "press", None)

        assert len(picked) == 1


class TestTheAtlas:
    def test_parts_do_not_overlap(self):
        places = Atlas(QSize(8, 8)).place({n: QSize(300 + n, 40) for n in range(9)})

        rects = [QRect(0, 0, 8, 8), *places.values()]
        assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[:i])

    def test_a_part_stays_where_it_is_when_another_goes(self):
        atlas = Atlas(QSize(8, 8))
        before = dict(atlas.place({1: QSize(300, 40), 2: QSize(200, 40)}))

        assert atlas.place({2: QSize(200, 40)})[2] == before[2]

    def test_a_part_of_another_size_gets_another_place(self):
        atlas = Atlas(QSize(8, 8))
        atlas.place({1: QSize(300, 40)})

        assert atlas.place({1: QSize(320, 40)})[1].size() == QSize(320, 40)
