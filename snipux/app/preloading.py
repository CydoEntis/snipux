"""Loading the windows that were left out of starting up."""

from __future__ import annotations

import threading


def load_the_windows() -> None:
    """The editors, Settings and the rest, once the tray is up and nothing is waiting,
    so that the first to be opened is no slower than the next. Loaded now
    too, rather than whenever that is, because an update may by then have
    replaced the files under this process.
    """
    import snipux.app.updating.window  # noqa: F401
    import snipux.camera  # noqa: F401
    import snipux.copytext  # noqa: F401
    import snipux.editor  # noqa: F401
    import snipux.guide  # noqa: F401
    import snipux.livedraw  # noqa: F401
    import snipux.measure  # noqa: F401
    import snipux.player  # noqa: F401
    import snipux.review  # noqa: F401
    import snipux.scrolling.joining  # noqa: F401
    import snipux.settings  # noqa: F401
    import snipux.tour  # noqa: F401
    import snipux.webui.painted  # noqa: F401


def warm_the_player() -> None:
    """Start Qt's media backend once while nobody is waiting on it.

    The first media player a process makes loads the backend and asks the
    system for its audio devices: most of a second here, longer on Windows,
    and every recording the editor opens makes one. Made and thrown away
    now, the editor's first player costs what every later one does.
    """
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

    player = QMediaPlayer()
    player.setAudioOutput(QAudioOutput(player))
    player.deleteLater()


def ask_about_ffmpeg() -> None:
    """What it can encode, off this thread and before a recording is opened:
    the editor waited for the answer each first time, longer still where a
    virus scanner looks at the program first."""
    from snipux.player.export.systemffmpeg import ask_ahead

    threading.Thread(target=ask_ahead, name="snipux-ffmpeg", daemon=True).start()


def draw_the_first_bar_ahead() -> None:
    """Start what draws the bars, where they have not been drawn before: after
    an install or an update. Every later start leaves it until it is wanted,
    and shows them as they were until it is there."""
    from snipux import webui

    if webui.is_new_here():
        webui.wake()
