"""Settings: a window with a page for each area, over `snipux.config`.

The config package is still where a shortcut is validated and everything is
stored, and it deliberately builds no window: `--setup` runs with no display.
This is the Qt in front of it, and goes through those same functions, so the
CLI and the window can never disagree about what a valid shortcut is.
"""

from .window import SettingsDialog, SettingsWindow
