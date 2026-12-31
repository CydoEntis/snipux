"""A real window drawn by the real page, in a process of its own: Qt WebEngine
has to be asked for before there is a QApplication, and the tests have one."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from snipux.webui import dressing

needs_webengine = pytest.mark.skipif(
    importlib.util.find_spec("PySide6.QtWebEngineWidgets") is None, reason="no Qt WebEngine"
)

PRESS_THE_SWITCH = """
import sys
from pathlib import Path
from PySide6.QtCore import QEventLoop, QTimer
from snipux.app.resident import ensure_qapplication
from snipux.settings import SettingsWindow
from snipux.webui import dress

app = ensure_qapplication()
window = SettingsWindow(config_dir=Path(sys.argv[1]))
dress(window, "settings")
window.show()
loop = QEventLoop()
switch = window.pages["general"].confirmations.control
switch.toggled.connect(lambda on: (print("pressed", on), loop.quit()))
press = "document.querySelectorAll('[role=switch]').forEach(each => each.click())"
again = QTimer(interval=300)
again.timeout.connect(lambda: window.entis.page().runJavaScript(press))
again.start()
QTimer.singleShot(20000, loop.quit)
loop.exec()
sys.stdout.flush()
import os; os._exit(0)
"""


@needs_webengine
def test_a_switch_pressed_on_the_page_is_pressed_in_the_window(tmp_path):
    ran = subprocess.run(
        [sys.executable, "-c", PRESS_THE_SWITCH, str(tmp_path)],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
    )

    assert "pressed" in ran.stdout, ran.stderr


THE_PAGE_DIES = """
import sys
from pathlib import Path
from PySide6.QtCore import QEventLoop, QTimer
from snipux.app.resident import ensure_qapplication
from snipux.settings import SettingsWindow
from snipux.webui import dress

app = ensure_qapplication()
window = SettingsWindow(config_dir=Path(sys.argv[1]))
restyled = []
window.restyle = lambda: restyled.append(True)
dress(window, "settings")
window.show()
loop = QEventLoop()
wait = QTimer(interval=50)
wait.timeout.connect(lambda: window.entis.is_drawing and loop.quit())
wait.start()
QTimer.singleShot(20000, loop.quit)
loop.exec()
window._saved("accent")
print("while drawn", len(restyled))
window.entis.page().loadFinished.emit(False)
print("fallen back", len(restyled), window.entis.isVisible())
sys.stdout.flush()
import os; os._exit(0)
"""


@needs_webengine
def test_the_widgets_under_the_page_take_the_accent_when_they_are_seen(tmp_path):
    ran = subprocess.run(
        [sys.executable, "-c", THE_PAGE_DIES, str(tmp_path)],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
    )

    assert "while drawn 0" in ran.stdout, ran.stderr
    assert "fallen back 1 False" in ran.stdout, ran.stderr


THE_GROUND = """
import sys
from pathlib import Path
from PySide6.QtCore import QEventLoop, QTimer
from snipux.app.resident import ensure_qapplication
from snipux.settings import SettingsWindow
from snipux.webui import dress

painted = []
SettingsWindow._paint_bands = lambda self, _painter: painted.append(self.entis.is_seen)
app = ensure_qapplication()
window = SettingsWindow(config_dir=Path(sys.argv[1]))
dress(window, "settings")
window.show()
loop = QEventLoop()
wait = QTimer(interval=50)
wait.timeout.connect(lambda: painted and loop.quit())
wait.start()
QTimer.singleShot(25000, loop.quit)
loop.exec()
print("painted", painted[:1])
sys.stdout.flush()
import os; os._exit(0)
"""


@needs_webengine
def test_the_ground_of_the_window_is_not_seen_before_the_page(tmp_path):
    ran = subprocess.run(
        [sys.executable, "-c", THE_GROUND, str(tmp_path)],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
    )

    assert "painted [True]" in ran.stdout, ran.stderr


def test_the_qt_look_can_be_asked_for(monkeypatch):
    monkeypatch.setenv("SNIPUX_UI", "qt")

    assert not dressing.is_available()


def test_without_the_page_the_qt_look_stays():
    assert not dressing.is_available(Path("nowhere") / "index.html")


def test_the_page_is_built_and_asks_the_internet_for_nothing():
    page = dressing.PAGE.read_text("utf-8")

    assert "fonts.googleapis.com" not in page
    assert "fonts.gstatic.com" not in page


CLOSE_LATE = """
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWebEngineWidgets import QWebEngineView
from shiboken6 import delete
from snipux.app.resident import ensure_qapplication
from snipux.webui import pages
from snipux.webui.bridge import Bridge, connect_bridge
app = ensure_qapplication()
view, bridge, page = QWebEngineView(), Bridge(), pages.new_page()
view.setPage(page)
connect_bridge(page, bridge)
view.show()
def close():
    delete(bridge)
    view.close()
    print("closed", flush=True)
    import os; os._exit(0)
QTimer.singleShot(800, close)
app.exec()
"""


@needs_webengine
def test_a_page_closes_after_what_it_talked_to_is_gone():
    run = subprocess.run(
        [sys.executable, "-c", CLOSE_LATE], env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
        capture_output=True, text=True, timeout=60,
    )
    assert "closed" in run.stdout, run.stderr[-800:]


OPEN_TWICE = """
import gc, os, sys
from pathlib import Path
from PySide6.QtCore import QEventLoop, QTimer
from snipux.app.resident import ensure_qapplication
from snipux.settings import SettingsWindow
from snipux.webui import dress, undress

app = ensure_qapplication()

def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()

for time in range(2):
    window = SettingsWindow(config_dir=Path(sys.argv[1]))
    dress(window, "settings")
    window.show()
    for wait in range(150):
        if window.entis._drawn:
            break
        spin(100)
    window.close()
    undress(window)
    del window
    spin(0)
    gc.collect()
    spin(300)
print("closed", flush=True)
os._exit(0)
"""


@needs_webengine
def test_a_window_let_go_of_does_not_take_snipux_with_it(tmp_path):
    ran = subprocess.run(
        [sys.executable, "-c", OPEN_TWICE, str(tmp_path)], capture_output=True, text=True,
        timeout=60,
        env={**os.environ, "QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox", "SNIPUX_UI": ""},
    )

    assert "closed" in ran.stdout, ran.stderr[-800:]
