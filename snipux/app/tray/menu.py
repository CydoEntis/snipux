"""The tray icon's menu. A view: the controller connects its actions."""

from __future__ import annotations

from PySide6.QtWidgets import QMenu

from snipux.i18n import tr
from snipux.pro import badge_text
from snipux.updates.versions import shown


class TrayMenu:
    """Its rows, in groups: capturing, what was captured, the app itself.
    The two lists of past things are submenus that put themselves in above
    `editor_action` while they have rows."""

    def __init__(self):
        self.qt = QMenu()
        self._add_capturing()
        self.qt.addSeparator()
        self._add_captured()
        self.qt.addSeparator()
        self._add_app()
        self.show_badges()
        self.qt.aboutToShow.connect(self.show_badges)

    def _add_capturing(self) -> None:
        # A single Snip item, not one per capture mode: the overlay's own
        # capture-mode popover is what picks between those.
        self.snip_action = self.qt.addAction(tr("Snip"))
        # Only there while a recording is: `RecordingBar`'s pill is
        # deliberately one click target, so a second, distinct way to end a
        # recording (discard, not stop-and-land) lives here.
        self.discard_action = self.qt.addAction(tr("Discard recording"))
        self._offer_discard(False)
        self.tools = self.qt.addMenu(tr("Tools"))
        self.text_action = self.tools.addAction(tr("Copy text from the screen"))
        self.measure_action = self.tools.addAction(tr("Screen ruler"))
        self.steps_action = self.tools.addAction(tr("Make a how-to guide"))
        self.draw_action = self.tools.addAction(tr("Draw on the live screen"))
        self._add_replay()

    def _add_replay(self) -> None:
        """Always there, so turning it on is as easy to find as turning it
        off: the menu is where a recording that runs unseen says so."""
        self.replay = self.qt.addMenu(tr("Instant replay"))
        self.replay_status = self.replay.addAction("")
        self.replay_status.setEnabled(False)
        self.replay_save_action = self.replay.addAction(tr("Save replay"))
        self.replay_toggle_action = self.replay.addAction("")
        self.replay_folder_action = self.replay.addAction(tr("Open replays folder"))
        self.show_replay(False)

    def show_replay(self, on: bool, keeping: str = "") -> None:
        """`keeping` is how long it keeps, as the user would say it."""
        self.replay.setTitle(tr("Instant replay: on") if on else tr("Instant replay"))
        self.replay_status.setText(
            tr("On, keeping the last {length}", length=keeping) if on else tr("Off")
        )
        self.replay_save_action.setEnabled(on)
        self._replay_on = on
        self._show_replay_toggle()

    def _show_replay_toggle(self) -> None:
        if self._replay_on:
            self.replay_toggle_action.setText(tr("Turn off and delete the buffer"))
        else:
            self.replay_toggle_action.setText(_badged(tr("Turn on"), "instant_replay"))

    def _add_captured(self) -> None:
        self.history_action = self.qt.addAction(tr("Show recents"))
        # The editor, reachable without taking a snip or recording first --
        # for something taken earlier, or by another tool.
        self.editor_action = self.qt.addAction(tr("Open editor"))

    def _add_app(self) -> None:
        # Also a click on the icon, but GNOME's indicator passes no clicks
        # on, so it needs a menu row as well.
        self.settings_action = self.qt.addAction(tr("Settings..."))
        # Asks now. Snipux also looks once a day by itself (see updates),
        # and all either can do is change this item's text: installing is
        # only ever a click. Not under Help, where an offer would go unseen.
        self.update_action = self.qt.addAction(tr("Check for updates"))
        self.help = self.qt.addMenu(tr("Help"))
        self.tour_action = self.help.addAction(tr("How to use Snipux"))
        # Opens the feedback page in the browser; snipux itself sends nothing.
        self.feedback_action = self.help.addAction(tr("Send feedback..."))
        self.qt.addSeparator()
        self.quit_action = self.qt.addAction(tr("Quit"))

    def show_badges(self) -> None:
        """"Pro" in the shortcut's column of what a locked feature is
        reached from."""
        self.steps_action.setText(_badged(tr("Make a how-to guide"), "record_steps"))
        self._show_replay_toggle()

    def _offer_discard(self, offered: bool) -> None:
        self.discard_action.setVisible(offered)
        self.discard_action.setEnabled(offered)

    def insert(self, submenu: QMenu, above) -> None:
        self.qt.insertMenu(above, submenu)

    def holds(self, submenu: QMenu) -> bool:
        return submenu.menuAction() in self.qt.actions()

    def remove(self, submenu: QMenu) -> None:
        self.qt.removeAction(submenu.menuAction())

    def show_recording(self) -> None:
        self._offer_discard(True)
        # Snip already stops a running recording, and where no bar can stay
        # up (Wayland) the tray is the only thing to click -- so it says
        # what it will do.
        self.snip_action.setText(tr("Stop recording"))

    def show_idle(self) -> None:
        self._offer_discard(False)
        self.snip_action.setText(tr("Snip"))

    def offer_update(self, version: str) -> None:
        self.update_action.setText(tr("Update to {version}", version=shown(version)))

    def show_downloading(self, version: str) -> None:
        self.update_action.setText(tr("Downloading {version}…", version=shown(version)))

    def offer_update_check(self) -> None:
        self.update_action.setText(tr("Check for updates"))


def _badged(text: str, feature: str) -> str:
    badge = badge_text(feature)
    return f"{text}\t{badge}" if badge else text
