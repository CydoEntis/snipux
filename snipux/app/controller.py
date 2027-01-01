"""The resident app: the pieces of it, and what each is told of the others."""

from __future__ import annotations

import shutil
from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRectF, QTimer
from PySide6.QtWidgets import QApplication, QWidget

from snipux import output, platform
from snipux.app import first_launch
from snipux.app.daily_count import DailyCount
from snipux.app.editors import EditorWindows
from snipux.app.looks import apply_accent
from snipux.app.notices import Notices
from snipux.app.pins import Pins
from snipux.app.pro import ProChecks
from snipux.app.recents.actions import EntryActions
from snipux.app.recents.copies import RecentCopies
from snipux.app.recents.menus import RecentCopiesMenu, RecentSavesMenu
from snipux.app.recents.saves import RecentSaves
from snipux.app.recents.shown import ShownRecents
from snipux.app.recorder.finished import TakeCard
from snipux.app.recorder.flow import RecordingFlow
from snipux.app.recorder.placement import screen_for, usable_area_for
from snipux.app.recorder.recovery import LeftoverTakes
from snipux.app.recorder.takes import sweep_recording_temp_dir
from snipux.app.registries import build_default_geometry_provider
from snipux.app.replay import InstantReplay
from snipux.app.screens import Screens
from snipux.app.scrolling.flow import ScrollFlow
from snipux.app.webcam import WebcamPhotoFlow
from snipux.lessons import model as lesson
from snipux.app.settings_window import SettingsWindow, send_feedback
from snipux.app.shortcut import CaptureShortcut
from snipux.app.snip.captured import CapturedSnips
from snipux.app.snip.flow import SnipFlow
from snipux.app.snip.open_overlay import OpenOverlay
from snipux.app.steps.flow import StepsFlow
from snipux.app.tools import Measuring, ScreenDrawing, TextCopy, ToolScreen
from snipux.app.tour import Tour
from snipux.app.transport import SnipReply, Transport
from snipux.app.tray.clicks import TrayClicks
from snipux.app.tray.icon import TrayIcon
from snipux.app.tray.menu import TrayMenu
from snipux.app.tray.recording_status import RecordingStatus
from snipux.app.updating import arrival
from snipux.app.updating.check import UpdateChecker
from snipux.app.updating.install import UpdateInstaller
from snipux.app.updating.restart import UpdateRestart
from snipux.app.updating.status import UpdateStatus
from snipux.capture import BackendRegistry, GeometryProvider
from snipux.history import Action
from snipux.i18n import tr
from snipux.recording import RecorderRegistry
from snipux.resultcard import ResultCards

# How long a compositor may take to fade a window out.
_TOOL_GONE_MS = 300


class AppController:
    """Builds and connects everything the resident process is made of, and
    answers what a later launch, or `resident.py`, asks of it.

    Testable without ever calling `QApplication.exec()`: nothing in
    `__init__` or its methods blocks. What is None in the arguments is built
    for real; a test injects its own.
    """

    def __init__(
        self,
        registry: BackendRegistry,
        transport: Transport,
        monitor_geometries: list[QRectF] | None = None,
        geometry_provider: GeometryProvider | None = None,
        recorder_registry: RecorderRegistry | None = None,
        disk_usage: Callable[[str], object] = shutil.disk_usage,
    ):
        # Before anything else, so a previous run of this same process that
        # died mid-recording never gets a chance to have its leftover temp
        # file mistaken for a live one.
        leftovers = sweep_recording_temp_dir()

        # Must happen before any overlay window is ever shown. Without it,
        # Qt's default behavior quits the whole application the moment the
        # last visible window closes — exactly what happens the first time
        # an overlay is dismissed without ink.
        QApplication.instance().setQuitOnLastWindowClosed(False)

        self._transport = transport
        self._build_tray()
        self._build_recents()
        self.editors = EditorWindows(self.saves, self.notices)
        self.pins = Pins()
        self._build_shown_recents()
        self.shortcut = CaptureShortcut(self.notices)
        self.tour = Tour(is_busy=self._is_snipping)
        self.settings = SettingsWindow(
            self.shortcut, self._on_settings_saved, on_show_tour=self.show_tour,
            on_check_updates=lambda: self.update_installer.on_menu_item(),
            update_status=lambda: self.update_status,
            on_try_lesson=self.try_from_lesson,
        )
        self.pro = ProChecks(self.notices, lambda: self.settings.open(page="pro"))
        self.leftover_takes = LeftoverTakes(self.notices, leftovers)
        self._build_snipping(
            registry, Screens(monitor_geometries), geometry_provider,
            recorder_registry, disk_usage,
        )
        self._build_updating()
        self._answer_the_tray()
        self._keep_the_lists_current()
        self.tray.appear()
        self._listen()

    def _build_tray(self) -> None:
        self.tray = TrayIcon()
        self.menu = TrayMenu()
        self.clicks = TrayClicks()
        self.notices = Notices(self.tray)

    def _build_recents(self) -> None:
        self.saves = RecentSaves(self.notices)
        self.copies = RecentCopies(self.notices)
        self.copies_menu = RecentCopiesMenu(self.menu, self.copies)
        self.saves_menu = RecentSavesMenu(self.menu, self.saves, self.copies_menu)

    def _build_shown_recents(self) -> None:
        self.entry_actions = actions = EntryActions(
            self.copies, self.saves, self.editors, self.pins, self.notices
        )
        self.history = ShownRecents(self.tray, self.copies, self.saves, actions)

    def _build_snipping(
        self,
        registry: BackendRegistry,
        screens: Screens,
        geometry_provider: GeometryProvider | None,
        recorder_registry: RecorderRegistry | None,
        disk_usage: Callable[[str], object],
    ) -> None:
        self.overlay = OpenOverlay()
        self.recording_status = RecordingStatus(self.tray, self.menu)
        self.recording = RecordingFlow(
            recorder_registry, screens, self.overlay, self.recording_status,
            self.notices, self.saves, self.editors,
            disk_usage=disk_usage, quit=self.quit,
        )
        self._build_result_cards(screens)
        self.captured = CapturedSnips(
            self.overlay, self.saves, self.editors, self.notices, self.cards
        )
        self.scrolling = ScrollFlow(registry, screens, self.captured, self.notices)
        self.webcam = WebcamPhotoFlow(self.captured, self.notices)
        if geometry_provider is None:
            geometry_provider = build_default_geometry_provider()
        self.snips = SnipFlow(
            registry, geometry_provider, screens, self.overlay, self.recording,
            self.scrolling, self.webcam, self.captured, self.pins, self.notices,
        )
        self._build_replay(geometry_provider)
        self._build_tools(registry, screens)

    def _build_replay(self, geometry_provider: GeometryProvider) -> None:
        self.replay = InstantReplay(
            lambda: self.recording.recorders, self.tray, self.menu, self.notices,
            self.saves, self.editors, self.cards, self.entry_actions, geometry_provider,
        )
        self.recording.starting.before_backend = self.replay.hold
        self.recording_status.on_ended = self.replay.release

    def _build_result_cards(self, screens: Screens) -> None:
        self._screens = screens
        self.cards = ResultCards(self._card_area, blocked=self._is_filming)
        take = TakeCard(self.cards, self.editors, self.saves, self.notices)
        self.recording.finished.card = take
        self.recording.lander.card = take

    def _build_tools(self, registry: BackendRegistry, screens: Screens) -> None:
        self.tool_screen = ToolScreen(registry, screens, self.notices)
        self.steps = StepsFlow(registry, screens, self.notices)
        self.drawing = ScreenDrawing(screens)
        self._tools = {
            "text": TextCopy(self.tool_screen, self.notices).start,
            "measure": Measuring(self.tool_screen).start,
            "steps": self.steps.start_or_take,
            "draw": self.drawing.start_or_stop,
        }

    def _build_updating(self) -> None:
        self.update_status = UpdateStatus(
            self.notices, self.cards, on_update=lambda: self.update_installer.on_menu_item()
        )
        self.update_checker = UpdateChecker(self.menu, self.update_status)
        self.update_restart = UpdateRestart(
            self.update_checker, self.update_status, self._transport,
            windows=self._ordinary_windows, listen=self._listen, quit=self.quit,
        )
        self.update_installer = UpdateInstaller(
            self.update_checker, self.update_status, self.menu,
            busy=self._busy_with_a_recording, on_screen=self._is_on_screen,
            restart=self.update_restart.restart,
        )
        self.update_status.accepted.connect(self.update_installer.on_offer)
        self.daily_count = DailyCount()

    def _answer_the_tray(self) -> None:
        self.menu.snip_action.triggered.connect(self.start_capture)
        self.menu.text_action.triggered.connect(lambda: self.use_tool("text"))
        self.menu.measure_action.triggered.connect(lambda: self.use_tool("measure"))
        self.menu.steps_action.triggered.connect(lambda: self.use_tool("steps"))
        self.menu.draw_action.triggered.connect(lambda: self.use_tool("draw"))
        self.menu.history_action.triggered.connect(self.open_history)
        self.menu.editor_action.triggered.connect(lambda checked=False: self.open_editor())
        self.menu.settings_action.triggered.connect(self.open_settings)
        self.menu.discard_action.triggered.connect(self.recording.discard)
        self.menu.update_action.triggered.connect(self.update_installer.on_menu_item)
        self.menu.tour_action.triggered.connect(self.show_tour)
        self.menu.feedback_action.triggered.connect(send_feedback)
        self.menu.quit_action.triggered.connect(self.quit)
        self.tray.set_menu(self.menu.qt)
        self.tray.qt.activated.connect(self.clicks.on_activated)
        self.clicks.clicked.connect(self.open_settings)

    def _keep_the_lists_current(self) -> None:
        self.saves.changed.connect(self.saves_menu.rebuild)
        self.saves_menu.rebuilt.connect(self.editors.refresh_recent)
        self.editors.exported.connect(self._on_exported)
        self.editors.settingsWanted.connect(self.open_editor_settings)
        self.editors.settingSaved.connect(self._on_settings_saved)
        self.menu.qt.aboutToShow.connect(self.saves_menu.rebuild)
        # A copy can come from the overlay, a review window or a pin, none
        # of which go through this controller, so output tells us
        # instead of the menu relying on `aboutToShow` alone.
        output.set_copy_history_listener(self._on_copies_changed)
        # Rows only. Their pictures mean decoding every recent save -- about
        # 70 ms for each 4K PNG -- and that was paid here, before the tray
        # icon was on screen. `warm_recent_thumbnails` adds them afterwards.
        self.saves_menu.rebuild(thumbnails=False)
        self._on_copies_changed()

    def _listen(self) -> None:
        self._transport.listen(
            self.start_capture,
            self.open_settings,
            self.open_path,
            self.open_editor,
            self.toggle_history,
            self.quit,
            self.start_recording_capture,
            self.use_tool,
            self.copy_path,
            self.ask_for_snip,
        )

    # -- what a later launch asks for --

    def start_capture(self) -> None:
        self._snip()

    def start_recording_capture(self) -> None:
        """The record shortcut: a snip with the overlay opened on its record
        side. One funnel on purpose -- everything the snip shortcut means
        while a recording or a scrolling screenshot is under way, this means
        too."""
        self._snip(kind="record")

    def _snip(self, **kind: str) -> None:
        self.history.close()
        if self.tool_screen.is_open or self.drawing.is_open:
            # It would be what the snip is a picture of.
            self._close_tools()
            QTimer.singleShot(_TOOL_GONE_MS, partial(self.snips.start, **kind))
        else:
            self.snips.start(**kind)

    def use_tool(self, tool: str) -> None:
        """One of `handoff.TOOL_REQUESTS`."""
        if tool == "replay":
            # Nothing on screen is closed for it: the replay is of the screen.
            self.replay.save()
            return
        if self._is_snipping():
            return
        self.history.close()
        self.cards.close()
        self.tool_screen.close()
        if tool != "draw":
            # Its own request again is what puts it away.
            self.drawing.close()
        self._tools[tool]()

    def try_from_lesson(self, action: str) -> None:
        """A lesson's Try it: one of `lessons.model`'s actions."""
        starts = {
            lesson.SNIP: self.start_capture,
            lesson.RECORD: self.start_recording_capture,
            lesson.EDITOR: self.open_editor,
        }
        if action in starts:
            starts[action]()
        elif action in lesson.TOOLS:
            self.use_tool(action)

    def open_settings(self) -> None:
        self.settings.open()

    def open_editor_settings(self) -> None:
        self.settings.open(page="editing")

    def show_tour(self) -> None:
        self.tour.open()

    def open_path(self, path: Path) -> None:
        self.editors.open_path(path)

    def open_editor(self, editor: str = "image") -> None:
        """`editor` is what an older launcher asked for, from when there were
        two; both are this one window now."""
        self.editors.open()

    def open_history(self) -> None:
        self.history.open()

    def toggle_history(self) -> None:
        """The recents' shortcut. Not over a snip being taken: that
        overlay has the screen and the keyboard."""
        if not self._is_snipping():
            self._close_tools()
            self.history.toggle()

    def copy_path(self, path: Path) -> None:
        """`snipux mcp`'s copy_to_clipboard: as Recents copies a saved file,
        a picture as its pixels and a recording as the file. Here, not in
        that process, because a clipboard on Linux dies with its owner."""
        self.entry_actions.do(Action.COPY, path)

    def ask_for_snip(self, asked_for: str, reply: SnipReply) -> None:
        """`snipux mcp`'s ask_user_to_snip: a snip like any other, whose
        picture also goes back to the AI tool that asked for it."""
        if self._is_filming():
            reply.failed(
                "The user is recording the screen or taking a scrolling screenshot "
                "with Snipux. Try again once they have finished."
            )
            return
        self.captured.asked.wait(reply)
        self._snip(asked_for=asked_for)

    def _close_tools(self) -> None:
        self.tool_screen.close()
        self.drawing.close()

    def _is_snipping(self) -> bool:
        overlay = self.overlay.window
        return overlay is not None and overlay.isVisible()

    def quit(self) -> None:
        # Here and not only in `aboutToQuit`, while there is still an event
        # loop to keep the screen alive and a tray to say where it went.
        self.recording.save_before_quitting()
        self.scrolling.open_before_quitting()
        self.steps.open_before_quitting()
        # Closes every window first, so one with work to lose can refuse.
        QApplication.instance().quit()

    # -- what becoming the resident asks for --

    def install_hotkey_listener(self) -> None:
        self.shortcut.listen(
            self.start_capture, self.start_recording_capture, self.toggle_history,
            self.use_tool,
        )

    def run_first_launch_setup(self) -> bool:
        """True on the very first launch."""
        return first_launch.set_up_once(self.notices.say)

    def show_tour_after_first_launch(self) -> None:
        self.tour.open_after_first_launch()

    def recover_leftover_takes(self) -> None:
        self.leftover_takes.recover()

    def start_instant_replay(self) -> None:
        self.replay.begin()

    def look_for_updates(self) -> None:
        self.update_checker.begin()

    def count_usage_daily(self) -> None:
        self.daily_count.start()

    def confirm_update(self) -> None:
        arrival.confirm(self.update_status)

    def warm_recent_thumbnails(self) -> None:
        self.saves_menu.warm_thumbnails()

    def warm_first_snip(self) -> None:
        self.snips.warm_up()

    def finish_recording_work(self) -> None:
        """`aboutToQuit`: leave nothing half-done. Quitting is settled by
        now, however it came about -- a session ending goes through neither
        `quit` nor any window's close. An export still running is stopped:
        the recording it is of is already safe."""
        self.recording.finish_work()
        self.editors.cancel_exports()
        self.replay.shut_down()

    # -- what one piece needs to know of the others --

    def _on_settings_saved(self, name: str | None = None) -> None:
        """Settings wrote `name`; None is anything at all."""
        if name in (None, "accent"):
            apply_accent()
            self.tray.follow_accent()
        self.editors.follow_settings()
        if name in (None, "tray_toggles"):
            self.tray.apply_settings()
            self.saves_menu.rebuild()
        # Only for a shortcut: one that failed to bind is tried again, and
        # says so, which must not happen for every unrelated change.
        if name is None or name.endswith("shortcut"):
            self.shortcut.bind_if_changed()
        if name == "update_channel":
            self.update_checker.on_channel_changed()
        self.replay.on_settings_saved(name)

    def _on_exported(self, written: str) -> None:
        """An export is a capture like any other: it goes in Recent, where
        the recording it was cut from already is. Without this the only
        trace of a trimmed clip was a status line that faded in seconds."""
        self.saves.add(Path(written))

    def _on_copies_changed(self) -> None:
        self.copies_menu.rebuild()
        self.history.refresh()

    def _card_area(self, near: QRectF | None) -> QRectF | None:
        """Where a result card may go: on the monitor `near` is on, or the one
        in use."""
        if near is None:
            active = platform.current.active_screen_geometry()
            near = None if active is None else QRectF(active)
        screen = screen_for(near, self._screens.geometries())
        return None if screen is None else usable_area_for(screen)

    def _is_filming(self) -> bool:
        """Whether a card would end up in a recording or a scrolling
        screenshot, or has nobody to show it to because snipux is quitting.
        One being stopped is over: that is when its card goes up."""
        state = self.recording.state
        filming = state.active is not None and not state.stopping
        return (
            filming or state.starting or state.armed is not None
            or state.save_before_quitting or self.scrolling.is_running
        )

    def _busy_with_a_recording(self) -> str | None:
        """Why snipux cannot be replaced by a new version just now."""
        if self.recording.state.is_running:
            return tr("A recording is running.")
        if self.scrolling.is_running:
            return tr("A scrolling screenshot is being taken.")
        if self.steps.is_running:
            return tr("Steps are being recorded.")
        if self.recording.is_converting or self.editors.is_exporting:
            return tr("A recording is still being exported.")
        return None

    def _ordinary_windows(self) -> list[QWidget]:
        windows = (
            self.settings.dialog, self.editors.window, self.tour.window, *self.steps.windows
        )
        return [window for window in windows if window is not None]

    def _is_on_screen(self) -> bool:
        more = (self.overlay.window, self.recording.bar.widget)
        windows = [*self._ordinary_windows(), *(w for w in more if w is not None)]
        return self.drawing.is_open or any(window.isVisible() for window in windows)
