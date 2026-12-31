"""What a person waits for with real files: a large recording opened and
exported, and Recents with many pictures. Prints and keeps one JSON.

    python -m tools.speed.real --out somewhere --ffmpeg path/to/ffmpeg

`--without` hides that ffmpeg from the app, as in a checkout that has none.
A runner has its animations turned off, and somebody's computer has not: the
page is told to move as it does there.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

from .. import throwaway

throwaway.use()
# Before `rail.motion` is read: a server of Windows asks for less of it.
os.environ["SNIPUX_REDUCED_MOTION"] = "0"

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication

from snipux import ffmpeg, setup_desktop
from snipux.app import resident
from snipux.webui.studio import studio

# Before anything starts Chromium.
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = "--force-prefers-no-reduced-motion"

from . import editing, filming, moving
from .watching import spin

_SETTLE_MS = 4000
_OPENINGS = {"short": ("24 s", "4 min"), "long": ("4 min", "24 s")}


class RealRun:
    def __init__(self, options: argparse.Namespace):
        self._out = Path(options.out)
        self._out.mkdir(parents=True, exist_ok=True)
        self._ffmpeg = options.ffmpeg
        self._name = options.name or ("without" if options.without else "with")
        self._parts = options.parts.split(",")
        self.found: dict[str, dict] = {}
        ffmpeg.find_binary = lambda *_a, **_k: None if options.without else options.ffmpeg

    def start(self) -> None:
        setup_desktop.save_setup_complete(True)
        real = resident._open

        def opened(controller, **asked):
            real(controller, **asked)
            QTimer.singleShot(_SETTLE_MS, lambda: self._all(controller))

        resident._open = opened
        resident.run_resident_app()

    def _all(self, controller) -> None:
        try:
            if "recents" in self._parts:
                self._recents(controller)
            if "editor" in self._parts:
                self._editor(controller)
            if "film" in self._parts:
                self._film(controller)
            for part in _OPENINGS.keys() & set(self._parts):
                self._opening(controller, part)
        except Exception:  # noqa: BLE001 -- what was measured is still told
            traceback.print_exc()
        finally:
            studio.stop()
            os._exit(0)

    def _recents(self, controller) -> None:
        moving.many(Path(tempfile.mkdtemp()))
        for turn in ("recents, first", "recents, again", "recents, third"):
            self._keep(turn, moving.put_up(controller, self._picture))

    def _recordings(self) -> tuple[Path, Path]:
        """24 seconds and 4 minutes, both among the recent files."""
        made = editing.recordings(Path(tempfile.gettempdir(), "snipux-speed"), self._ffmpeg)
        editing.remember(list(reversed(made)))
        return made

    def _opening(self, controller, part: str) -> None:
        """One from Recents into an editor that is not there yet, and the
        other into the one that then is."""
        files = dict(zip(("24 s", "4 min"), self._recordings()))
        first, second = _OPENINGS[part]
        self._keep(f"{first}, Recents", editing.open_from_recents(controller, files[first]))
        self._keep(f"{second}, side list", editing.open_from_the_side(controller, files[second]))

    def _editor(self, controller) -> None:
        short, long = self._recordings()
        self._keep("open, from Recents", editing.open_from_recents(controller, short))
        self._picture("opened")
        self._keep("open 4 min, side list", editing.open_from_the_side(controller, long))
        spin(500)
        self._keep("export a cut", editing.export_a_cut(controller, short, self._picture))

    def _film(self, controller) -> None:
        """What a person sees flash, or does not."""
        moving.many(Path(tempfile.mkdtemp()))
        short, _long = self._recordings()
        controller.open_path(short)
        spin(6000)
        filming.settings(controller, self._ffmpeg, self._out, self._name)
        controller.settings.dialog.close()
        controller.editors.window.hide()
        spin(1500)
        filming.recents(controller, self._ffmpeg, self._out, self._name)
        spin(1000)
        filming.notifications(controller, self._ffmpeg, self._out, self._name)

    def _keep(self, name: str, found: dict) -> None:
        self.found[name] = found
        (self._out / f"{self._name}.json").write_text(
            json.dumps(self.found, indent=1), encoding="utf-8"
        )
        print(self._name, name, json.dumps(found), flush=True)

    def _picture(self, name: str) -> None:
        grabbed = QGuiApplication.primaryScreen().grabWindow(0)
        grabbed.save(str(self._out / f"{self._name}-{len(self.found)}-{name}.png"))


def _options() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--ffmpeg", required=True)
    parser.add_argument("--without", action="store_true")
    parser.add_argument("--parts", default="recents,editor")
    parser.add_argument("--name", default="", help="of the JSON, instead of with or without")
    options = parser.parse_args()
    sys.argv = sys.argv[:1]
    return options


if __name__ == "__main__":
    RealRun(_options()).start()
