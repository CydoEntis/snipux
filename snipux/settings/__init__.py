"""The Settings window: a sidebar of pages over `snipux.config`.

`kit/` is what the pages are built from, `pages/` has a package for each,
and every change is written at once by `writer.py`.

The config package is still where a shortcut is validated and everything is
stored, and it deliberately builds no window: `--setup` runs with no display.
This is the Qt in front of it, and goes through those same functions, so the
CLI and the window can never disagree about what a valid shortcut is.
"""

from .window import SettingsDialog, SettingsWindow
