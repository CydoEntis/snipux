"""The screen filmed while something is opened. Pictures taken by the window
itself miss what flashes while it is busy."""

from __future__ import annotations

import subprocess
from functools import partial
from pathlib import Path

from PySide6.QtGui import QGuiApplication

from snipux import platform
from snipux.app.snip.announcement import SnipAnnouncement

from . import samples
from .watching import spin

_RATE = 30
# The first picture of the desktop takes about a second.
_WARM_UP_MS = 1500
_TILE = "fps=12,scale=480:-1,tile=6x10"


def film(ffmpeg: str, out: Path, name: str, do, ms: int) -> None:
    """`do` is done, and `ms` from then on are kept: the film, and a sheet of
    its pictures."""
    path = out / f"{name}.mp4"
    recorder = subprocess.Popen(
        [ffmpeg, "-v", "error", "-y", "-f", "gdigrab", "-framerate", str(_RATE), "-i", "desktop",
         "-c:v", "libopenh264", "-b:v", "12M", "-pix_fmt", "yuv420p", str(path)],
        stdin=subprocess.PIPE,
    )
    spin(_WARM_UP_MS)
    do()
    spin(ms)
    recorder.communicate(b"q", timeout=20)
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-i", str(path),
         "-vf", _TILE, "-frames:v", "1", str(out / f"{name}.png")],
        check=False,
    )


def settings(controller, ffmpeg: str, out: Path, name: str) -> None:
    """From the editor's gear, and the window from the tray."""
    window = controller.editors.window
    window.resize(1000, 700)
    window.move(QGuiApplication.primaryScreen().availableGeometry().topLeft())
    spin(1500)
    film(ffmpeg, out, f"{name}-gear", window.sidebar.header.settings_button.click, 3000)
    if getattr(window, "settings", None) is not None:
        film(ffmpeg, out, f"{name}-gear-shut", partial(_shut_panel, window), 1000)
    if controller.settings.dialog is not None:
        controller.settings.dialog.close()
        spin(1500)
    film(ffmpeg, out, f"{name}-window", controller.open_settings, 3000)


def _shut_panel(window) -> None:
    window.settings.close_panel()
    window.entis.refresh()


def notifications(controller, ffmpeg: str, out: Path, name: str) -> None:
    """One comes in, its Save is pressed, another comes in, and that one's
    Edit is pressed."""
    say = SnipAnnouncement(
        controller.saves, controller.editors, controller.notices, controller.cards
    )

    # Kept out of every picture otherwise, and so of this film.
    platform.current.exclude_from_capture = lambda _window: None

    def all_of_it() -> None:
        picture = samples.picture("A snip", 3)
        say.show(picture, None, False)
        spin(1200)
        _press(controller, "save")
        spin(1000)
        say.show(picture, None, False)
        spin(1000)
        _press(controller, "edit")

    film(ffmpeg, out, f"{name}-notifications", all_of_it, 1500)


def _press(controller, icon: str) -> None:
    card = controller.cards.card
    if card is not None:
        next(each for each in card.buttons if each.icon_name == icon).click()


def recents(controller, ffmpeg: str, out: Path, name: str) -> None:
    film(ffmpeg, out, f"{name}-line", controller.toggle_history, 1700)
    film(ffmpeg, out, f"{name}-line-shut", controller.toggle_history, 900)
