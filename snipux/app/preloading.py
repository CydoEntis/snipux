"""Loading the windows that were left out of starting up."""

from __future__ import annotations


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
