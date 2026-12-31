"""One run of the real app: it does what it is told, in order, and prints how
long each took. The first of a kind is the cold one, so one process a run.

    python -m tools.speed.one --do idle,snip,snip,settings,settings,idle

Run it with a home folder of its own: it is the resident, with its settings.
"""

from __future__ import annotations

import argparse
import cProfile
import json
import os
import pstats
import sys
import tempfile
import time
from pathlib import Path

from .. import throwaway

if os.environ.get("SNIPUX_THROWAWAY") != "1":
    throwaway.use()

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

from snipux import platform, setup_desktop, webui
from snipux.app import resident
from snipux.webui.studio import studio

from . import memory, samples, using
from .watching import FirstPaint, PageDrawn, Stalls, spin, until

_MOST_MS = 9000


class Run:
    def __init__(self, options: argparse.Namespace):
        self._options = options
        self._controller = None
        self.found: list[dict] = []

    def start(self) -> None:
        """The app as it is, asked from inside. Not its first launch, which
        opens the tour."""
        setup_desktop.save_setup_complete(True)
        real = resident._open

        def opened(controller, **asked):
            real(controller, **asked)
            self._controller = controller
            QTimer.singleShot(self._options.settle, self._do_all)

        resident._open = opened
        # Minutes, which nobody can wait for here.
        studio.KEEP_MS = self._options.keep
        if self._options.nothing_ahead:
            resident.draw_the_first_bar_ahead = lambda: None
        resident.run_resident_app()

    def _do_all(self) -> None:
        try:
            for name in self._options.do.split(","):
                found = getattr(self, f"_{name}")()
                self.found.append({"did": name, **found})
        finally:
            print(json.dumps(self.found), flush=True)
            # Not a quit, which asks about unsaved pictures.
            self._stop_children()
            os._exit(0)

    def _stop_children(self) -> None:
        studio.stop()

    # -- what it can be told to do -------------------------------------------

    def _idle(self) -> dict:
        spin(1500)
        return memory.measure()

    def _rest(self) -> dict:
        """Long enough for what is let go of when nothing uses it."""
        spin(self._options.rest)
        return memory.measure()

    def _forget(self) -> dict:
        """What the bars looked like, as after an update."""
        for picture in setup_desktop.config_path().parent.glob("bar-pictures/*"):
            picture.unlink()
        return {}

    def _snip(self) -> dict:
        stalls = Stalls()
        start = time.perf_counter()
        self._controller.start_capture()
        shown = time.perf_counter()
        overlay = self._controller.overlay.window
        screen, row = FirstPaint(overlay), overlay.chooser.row
        bar = _bar_drawn(row)
        spin(self._options.watch)
        found = {
            "shown": _ms(start, shown), "frozen": _ms(start, screen.at),
            "bar": _ms(start, bar("_picture")), "live": _ms(start, bar("is_live")),
            "stall": stalls.stop(), "look": _look_of(row),
        }
        self._picture("snip")
        found |= {f"in_use_{name}": value for name, value in memory.measure().items()}
        overlay.cancel()
        spin(600)
        return found

    def _settings(self) -> dict:
        return self._window("settings", self._controller.open_settings,
                            lambda: self._controller.settings.dialog)

    def _profile(self) -> dict:
        """What opening Settings spends its time on, for `problems.txt`."""
        profile = cProfile.Profile()
        profile.runcall(self._controller.open_settings)
        pstats.Stats(profile, stream=sys.stderr).sort_stats("tottime").print_stats(18)
        return {"look": "profile"}

    def _editor(self) -> dict:
        path = Path(tempfile.mkdtemp(), "Quarterly report.png")
        samples.picture().save(str(path))
        return self._window("editor", lambda: self._controller.open_path(path),
                            lambda: self._controller.editors.window)

    def _video(self) -> dict:
        path = samples.recording(Path(tempfile.mkdtemp(), "Recording.webm"))
        if path is None:
            return {"look": "no recording could be made"}
        return self._window("video", lambda: self._controller.open_path(path),
                            lambda: self._controller.editors.window)

    def _bars(self) -> dict:
        """The bars at work, for the pictures of them. The card of a snip is
        kept out of pictures on Windows, so that is let go of."""
        platform.current.exclude_from_capture = lambda _widget: False
        self._controller.start_capture()
        spin(self._options.watch)
        return using.the_bars(self._controller, self._picture)

    def _recents(self) -> dict:
        return self._window("recents", self._controller.open_history,
                            lambda: self._controller.history.overlay)

    def _window(self, name: str, open_it, window) -> dict:
        stalls = Stalls()
        start = time.perf_counter()
        open_it()
        returned = time.perf_counter()
        seen = until(lambda: window() is not None and window().isVisible(), _MOST_MS)
        shown = window()
        skin = getattr(shown, "entis", None)
        drawn = PageDrawn(skin) if skin is not None else FirstPaint(shown)
        until(lambda: drawn.at is not None, _MOST_MS)
        spin(self._options.watch)
        found = {
            "returned": _ms(start, returned), "visible": _ms(start, seen),
            "drawn": _ms(start, drawn.at), "stall": stalls.stop(),
            "look": "qt" if skin is None or not skin.is_drawing else "entis",
        }
        self._picture(name)
        found |= {f"in_use_{key}": value for key, value in memory.measure().items()}
        # Not held here: what is let go of on closing is part of the question.
        QTimer.singleShot(0, shown.close)
        del shown, skin, drawn
        spin(600)
        return found

    def _picture(self, name: str) -> None:
        if not self._options.pictures:
            return
        folder = Path(self._options.pictures)
        folder.mkdir(parents=True, exist_ok=True)
        grabbed = QGuiApplication.primaryScreen().grabWindow(0)
        grabbed.save(str(folder / f"{len(self.found):02}-{name}.png"))


def _bar_drawn(row):
    """Asked later, when the first bar was seen, and when the page had it."""
    painted = getattr(row, "painted", None)
    if painted is None:
        first = FirstPaint(row)
        return lambda _what: first.at
    seen: dict[str, float] = {}

    def look():
        for what in ("_picture", "is_live"):
            if what not in seen and getattr(painted, what):
                seen[what] = time.perf_counter()
        if len(seen) < 2:
            QTimer.singleShot(1, look)

    look()
    return seen.get


def _look_of(row) -> str:
    painted = getattr(row, "painted", None)
    return "entis" if painted is not None and not painted._gave_up else "qt"


def _ms(start: float, at: float | None) -> int | None:
    return None if at is None else round((at - start) * 1000)


def _check_the_look() -> None:
    """Qt's look because Entis could not be drawn is no measurement of it."""
    if os.environ.get("SNIPUX_UI") != "qt" and not webui.is_available():
        sys.exit("Entis cannot be drawn here: is PySide6-WebEngine installed?")


def _options() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--do", default="idle,snip,snip,settings,settings,idle")
    parser.add_argument("--pictures", default="")
    parser.add_argument("--settle", type=int, default=5000)
    parser.add_argument("--watch", type=int, default=2500)
    parser.add_argument("--rest", type=int, default=8000)
    parser.add_argument("--keep", type=int, default=studio.KEEP_MS)
    parser.add_argument("--nothing-ahead", action="store_true")
    options = parser.parse_args()
    sys.argv = sys.argv[:1]
    return options


if __name__ == "__main__":
    asked = _options()
    _check_the_look()
    Run(asked).start()
