"""Text that does not fit the widget it is in, in the windows and bars where
room is tight, for test_i18n_layout.py.

Run as `python -m tests.fits de` to list it for one language. A process of
its own, because the language has to be chosen before snipux is imported:
much of its text is translated as its module loads. Each measurement is
made with the font the widget itself uses, so the answer does not depend on
which fonts this machine has -- only on whether the widget made room for
what its font draws.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Callable, Iterator

ROOT = Path(__file__).resolve().parent.parent
_SETTLES_IN = 60


def _problems(top, where: str) -> Iterator[str]:
    from PySide6.QtGui import QFontMetrics
    from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

    top.grab()
    for child in top.findChildren(QWidget):
        if not child.isVisibleTo(top) or not isinstance(child, (QLabel, QAbstractButton)):
            continue
        text = child.text()
        if not text or "<" in text:
            continue
        said = f"{where}: {type(child).__name__} {text[:60]!r}"
        if isinstance(child, QAbstractButton):
            if child.sizeHint().width() > child.width() + 1:
                yield f"{said} wants {child.sizeHint().width()}px, has {child.width()}px"
        elif child.wordWrap():
            # The widget's own width: heightForWidth takes off its padding.
            needed = child.heightForWidth(child.width())
            if needed > child.height() + 1:
                yield f"{said} wraps to {needed}px, has {child.height()}px"
        else:
            metrics = QFontMetrics(child.font())
            needed = max(metrics.horizontalAdvance(line) for line in text.split("\n"))
            if needed > child.contentsRect().width() + 1:
                yield f"{said} needs {needed}px, has {child.contentsRect().width()}px"


def _squeezed(top, where: str) -> Iterator[str]:
    """The rail's buttons paint their own words, so `text()` is empty and
    only their size says whether they made room."""
    from PySide6.QtWidgets import QAbstractButton

    top.grab()
    if top.width() < top.sizeHint().width():
        yield f"{where}: wants {top.sizeHint().width()}px, has {top.width()}px"
    for button in top.findChildren(QAbstractButton):
        if button.isVisibleTo(top) and button.width() + 1 < button.sizeHint().width():
            yield (f"{where}: {button.accessibleName()!r} wants "
                   f"{button.sizeHint().width()}px, has {button.width()}px")


def _record_rail(folder: Path) -> Iterator[str]:
    from snipux.recordrail import RecordRail

    rail = RecordRail()
    states = {
        "ready": lambda: None,
        "delayed": lambda: rail.set_delay("10s"),
        "counting": lambda: rail.set_counting(10),
    }
    for state, show in states.items():
        show()
        rail.fit()
        yield from _squeezed(rail, f"record rail, {state}")


def _settings(folder: Path) -> Iterator[str]:
    from PySide6.QtWidgets import QApplication

    from snipux.settings import SettingsWindow

    window = SettingsWindow(config_dir=folder)
    # Shown, and its events run: a wrapped row takes its height, and drops
    # its control under the words, only once it has been given its width.
    window.show()
    for identifier in window.pages:
        window.show_page(identifier)
        QApplication.processEvents()
        yield from _once_settled(window, f"settings page {identifier}")
    window.close()


def _once_settled(window, where: str) -> list[str]:
    """A page is made as it is opened, and what it has to look up, as which
    recorder there is, comes a moment later: its rows then grow again."""
    from PySide6.QtTest import QTest

    for _turn in range(_SETTLES_IN):
        problems = list(_problems(window, where))
        if not problems:
            break
        QTest.qWait(50)
    return problems


def _tour(folder: Path) -> Iterator[str]:
    from snipux.tour import RECENTS, RECORD, SNIP, TEXT, TourWindow, tour_pages

    keys = {SNIP: "Control+Alt+S", RECORD: "Control+Alt+R", RECENTS: "Control+Alt+H",
            TEXT: "Control+Alt+C"}
    window = TourWindow(tour_pages(keys))
    for index in range(len(window.pages)):
        window.index = index
        window._show()
        yield from _problems(window, f"tour page {index}")


def _bars(folder: Path) -> Iterator[str]:
    from snipux.flowbars import RecordingBar
    from snipux.toolbar import FloatingBar

    bar = RecordingBar()
    states = {
        "live": lambda: bar.set_live("00:12", size="3.4 MB"),
        "paused": lambda: bar.set_paused("00:12", "00:03"),
        "saving": bar.set_saving,
    }
    for state, show in states.items():
        show()
        bar.adjustSize()
        yield from _problems(bar, f"recording bar, {state}")
    tools = FloatingBar()
    tools.adjustSize()
    yield from _problems(tools, "tool bar")


def _menus(folder: Path) -> Iterator[str]:
    from snipux.popovers import CaptureModePopover, FamilyMenu
    from snipux.popovers.stampmenu import StampMenu
    from snipux.watermark import WatermarkMenu

    menus = {
        "capture mode": CaptureModePopover(), "shapes": FamilyMenu("shapes"),
        "redaction": FamilyMenu("redact"), "stamps": StampMenu(), "watermark": WatermarkMenu(),
    }
    for name, menu in menus.items():
        menu.resize(menu.sizeHint())
        yield from _problems(menu, f"{name} menu")


def _editors(folder: Path) -> Iterator[str]:
    """At the smallest each will go."""
    from PySide6.QtGui import QColor, QImage

    from snipux.player import PlayerWindow
    from snipux.review import ReviewWindow

    clip = folder / "clip.webm"
    clip.write_bytes(b"")
    picture = QImage(900, 600, QImage.Format.Format_ARGB32)
    picture.fill(QColor("#336699"))
    for name, window in (("video editor", PlayerWindow(clip)), ("image editor", ReviewWindow(picture))):
        window.resize(window.minimumSizeHint().expandedTo(window.minimumSize()))
        yield from _problems(window, name)


def _update(folder: Path) -> Iterator[str]:
    from snipux.app.updating import stages
    from snipux.app.updating.window import UpdateWindow

    window = UpdateWindow()
    for stage in (stages.available("9.9.9"), stages.downloading("9.9.9"), stages.updated()):
        window.show_stage(stage)
        yield from _problems(window, "update window")


CHECKS: list[Callable[[Path], Iterator[str]]] = [
    _settings, _tour, _bars, _record_rail, _menus, _editors, _update,
]


def main(language: str) -> None:
    sys.path.insert(0, str(ROOT))
    from snipux import i18n

    i18n.set_language(language)
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841
    folder = Path(tempfile.mkdtemp())
    for check in CHECKS:
        for problem in check(folder):
            print(problem)


if __name__ == "__main__":
    main(sys.argv[1])
