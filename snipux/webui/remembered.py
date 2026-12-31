"""What the bars looked like, kept from one use to the next: the page that
draws them takes a second or two to start, and they are wanted at once.

Only for what looks the same every time. A card shows what was on the screen,
and that is not for a folder of Snipux's.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QWidget

from .. import config
from ..i18n import language
from .dressing import PAGE
from .look import current_look

_MOST = 80
# A widget goes by its address, which is another one each time.
_ADDRESS = re.compile(r'"\d{5,}"')


def folder() -> Path:
    return config.bar_pictures_folder()


def name_of(widget: QWidget, node: dict) -> str:
    """What a picture of `widget`, described as `node`, is kept under:
    everything it depends on. What is no state of it comes first, so that one
    like it can be found."""
    seen: dict[str, str] = {}

    def numbered(found: re.Match) -> str:
        return seen.setdefault(found[0], f'"#{len(seen)}"')

    said = _ADDRESS.sub(numbered, json.dumps(node, sort_keys=True))
    kind = f"{type(widget).__name__}-{widget.width()}x{widget.height()}"
    return f"{kind}-{_look(widget.devicePixelRatioF())}-{_short(said)}.png"


def _look(ratio: float) -> str:
    return _short(json.dumps([_page(), current_look(), language(), ratio]))


def _short(said: str) -> str:
    return hashlib.sha1(said.encode("utf-8")).hexdigest()[:12]


@lru_cache(maxsize=1)
def _page() -> str:
    """Another build of the page may draw it otherwise."""
    return _short(PAGE.read_text("utf-8"))


def has_any() -> bool:
    """Whether a bar has been drawn before, by this page."""
    ratios = {screen.devicePixelRatio() for screen in QGuiApplication.screens()}
    return any(any(folder().glob(f"*-{_look(ratio)}-*.png")) for ratio in ratios)


def recall(name: str, *, like_it: bool = True) -> QImage | None:
    """The picture kept as `name`, or the newest of the same thing in another
    state: it is right again a moment later."""
    exact = folder() / name
    if exact.is_file():
        return _read(exact)
    if not like_it:
        return None
    alike = f"{name.rsplit('-', 1)[0]}-*.png"
    newest = max(folder().glob(alike), key=_changed, default=None)
    return None if newest is None else _read(newest)


def keep(name: str, picture: QImage) -> None:
    path = folder() / name
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_file():
            # Newest again, for `recall` and for what is thrown away.
            path.touch()
            return
        picture.save(str(path), "PNG")
        for old in sorted(folder().glob("*.png"), key=_changed, reverse=True)[_MOST:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass  # drawn a moment later next time, and nothing worse


def _changed(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _read(path: Path) -> QImage | None:
    picture = QImage(str(path))
    return None if picture.isNull() else picture
