"""The tray icon's menu. A view: the controller connects its actions."""

from __future__ import annotations

from PySide6.QtWidgets import QMenu


class TrayMenu:
    """Its rows, in order. The two lists of past things are submenus that
    put themselves in above `editor_action` while they have rows."""

    def __init__(self):
        self.qt = QMenu()
        # A single Snip item, not one per capture mode: the overlay's own
        # capture-mode popover is what picks between those.
        self.snip_action = self.qt.addAction("Snip")
        self.text_action = self.qt.addAction("Copy text from the screen")
        self.measure_action = self.qt.addAction("Measure the screen")
        self.steps_action = self.qt.addAction("Record steps")
        self.draw_action = self.qt.addAction("Draw on screen")
        # This is also a click on the icon, but GNOME's
        # indicator passes no clicks on, so it needs a menu row as well.
        self.history_action = self.qt.addAction("Show recents")
        # The editor, reachable without taking a snip or recording first --
        # for something taken earlier, or by another tool.
        self.editor_action = self.qt.addAction("Open editor")
        self.qt.addSeparator()
        self.settings_action = self.qt.addAction("Settings...")
        # Only ever enabled while a recording is active: `RecordingBar`'s pill
        # is deliberately one click target, so a second, distinct way to end a
        # recording (discard, not stop-and-land) lives here.
        self.discard_action = self.qt.addAction("Discard recording")
        self.discard_action.setEnabled(False)
        # Asks now. Snipux also looks once a day by itself (see updates),
        # and all either can do is change this item's text: installing is
        # only ever a click.
        self.update_action = self.qt.addAction("Check for updates")
        self.tour_action = self.qt.addAction("Show the tour")
        self.report_action = self.qt.addAction("Report a problem...")
        self.quit_action = self.qt.addAction("Quit")

    def insert(self, submenu: QMenu, above) -> None:
        self.qt.insertMenu(above, submenu)

    def holds(self, submenu: QMenu) -> bool:
        return submenu.menuAction() in self.qt.actions()

    def remove(self, submenu: QMenu) -> None:
        self.qt.removeAction(submenu.menuAction())

    def show_recording(self) -> None:
        self.discard_action.setEnabled(True)
        # Snip already stops a running recording, and where no bar can stay
        # up (Wayland) the tray is the only thing to click -- so it says
        # what it will do.
        self.snip_action.setText("Stop recording")

    def show_idle(self) -> None:
        self.discard_action.setEnabled(False)
        self.snip_action.setText("Snip")

    def offer_update(self, version: str) -> None:
        self.update_action.setText(f"Update to {version}")

    def show_downloading(self, version: str) -> None:
        self.update_action.setText(f"Downloading {version}…")

    def offer_update_check(self) -> None:
        self.update_action.setText("Check for updates")
