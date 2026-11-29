"""The entry layer: the command line, the single-instance socket, the tray,
and the controller that decides what a click in a view means.

`snipux.handoff` is the console entry point and imports this package only when
no snipux is running to take the request, because importing it loads Qt.
"""

from snipux.app.entry import cli, gui

__all__ = ["cli", "gui"]
