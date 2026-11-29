"""Loading the windows that were left out of starting up."""

from __future__ import annotations


def load_the_windows() -> None:
    """The editors and Settings, once the tray is up and nothing is waiting,
    so that the first to be opened is no slower than the next. Loaded now
    too, rather than whenever that is, because an update may by then have
    replaced the files under this process.
    """
    import snipux.editor  # noqa: F401
    import snipux.player  # noqa: F401
    import snipux.review  # noqa: F401
    import snipux.scrolling.joining  # noqa: F401
    import snipux.settings  # noqa: F401
