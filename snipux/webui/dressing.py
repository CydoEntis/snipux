"""Whether windows are drawn by Entis, and doing it."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QWidget

from .. import log
from ..design import PACKAGE_DIR

PAGE = PACKAGE_DIR / "webui" / "page" / "index.html"
_A_TURN_MS = 150


def is_available(page: Path = PAGE) -> bool:
    """False leaves every window in the look Qt gives it: an install whose
    Qt came without WebEngine, a build without the page, or
    `SNIPUX_UI=qt`."""
    if os.environ.get("SNIPUX_UI") == "qt":
        return False
    return page.is_file() and importlib.util.find_spec("PySide6.QtWebEngineWidgets") is not None


def dress(window: QWidget, scene: str, *, window_has_the_keys: bool = False) -> None:
    """Draw `window` with Entis, as the page's `scene`. Once per window.
    `window_has_the_keys` is for one whose own keys do things."""
    if not is_available() or getattr(window, "entis", None) is not None:
        return
    try:
        from .skin import Skin

        window.entis = Skin(window, scene, window_has_the_keys)
    except ImportError as error:
        # QtWebEngine is there and one of its libraries is not.
        log.note(f"entis: {error}")


def undress(window: QWidget | None) -> None:
    """Close the page over a window that will not be shown again."""
    skin = getattr(window, "entis", None)
    if skin is not None:
        window.entis = None
        skin.let_go()


def let_it_draw(window: QWidget) -> None:
    """For when this thread is about to be busy for seconds: the page is
    another process, and needs a turn of this one to be shown."""
    skin = getattr(window, "entis", None)
    if skin is None or not skin.isVisible():
        return
    skin.refresh()
    turn = QEventLoop()
    QTimer.singleShot(_A_TURN_MS, turn.quit)
    turn.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)


def paint_with_entis(widget: QWidget, *, looks_the_same: bool = False) -> None:
    """The same for a bar, a menu or a card that floats over the desktop: it
    stays the widget it is, and paints what Entis drew of it. Once per
    widget, and called like `dress` by whoever puts it up. `looks_the_same`
    is for one worth remembering from one use to the next, with nothing of
    the user's in it."""
    if not is_available() or getattr(widget, "painted", None) is not None:
        return
    from .painted import Painted
    from .studio import the_studio

    if not the_studio().is_hopeless:
        widget.painted = Painted(widget, looks_the_same=looks_the_same)


def wake() -> None:
    """Something is about to be put up: have what draws it started. It is
    another process, so nothing here waits for it."""
    if is_available():
        from .studio import wake as wake_the_studio

        wake_the_studio()


def is_new_here() -> bool:
    """Whether no bar has been drawn yet that could be shown again."""
    if not is_available():
        return False
    from .remembered import has_any

    return not has_any()
