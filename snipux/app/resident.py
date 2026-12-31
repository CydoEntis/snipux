"""Becoming the resident snipux: the one process that holds the tray, the
shortcut and the socket every later launch forwards to."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtWidgets import QApplication

from snipux import design, platform, trial
from snipux.app.controller import AppController
from snipux.app.crash_notice import CrashNotice
from snipux.app.crashlog import crash_log_path, install_crash_log
from snipux.app.local_socket import QLocalSocketTransport
from snipux.app.looks import apply_accent
from snipux.app.preloading import (
    ask_about_ffmpeg, draw_the_first_bar_ahead, load_the_windows, warm_the_player,
)
from snipux.app.registries import build_default_registry
from snipux.app.takeover import hand_over_or_take_over
from snipux.app.transport import Transport
from snipux.capture import BackendRegistry
from snipux.i18n.qt import install_qt_translator
from snipux.winchrome.dialogs import style_message_boxes


# Long enough for a snip asked for at launch to be on screen first.
_PRELOAD_MS = 1000

# The process's QApplication, kept alive here for as long as the process
# lives. PySide6 collects a QApplication nothing holds a Python reference to,
# exactly like a parentless widget -- and a
# collected QApplication takes the thread's event dispatcher with it, which
# is precisely the state `ensure_qapplication` exists to avoid. A local
# variable is not enough: the one in `run_resident_app` goes out of scope
# between building the app and claiming the socket.
_QAPPLICATION: QApplication | None = None


def ensure_qapplication() -> QApplication:
    """The process's `QApplication`, building one if there isn't one yet.

    Must be called before `Transport.try_claim()`, never after. `try_claim`
    builds a `QLocalServer` and starts it listening, and Qt gives a socket
    notifier created with no `QApplication` alive a thread with no event
    dispatcher. Constructing the `QApplication` afterwards does not adopt
    it -- it orphans it, prints "QSocketNotifier: current thread's event
    dispatcher has already been destroyed", and `newConnection` never fires
    again for the life of the process.

    That is not a cosmetic warning. It meant the resident accepted no
    forwarded requests at all, so `snipux --snip` -- and therefore the
    keyboard shortcut, its only real caller -- did nothing, silently and
    always, while the tray's own Snip item (a direct call, no socket) kept
    working and made it look like the shortcut alone was cursed.

    Reuses an existing instance rather than constructing unconditionally:
    Qt refuses a second QApplication in one process, which is exactly
    what a test suite's shared fixture provides.
    """
    global _QAPPLICATION
    app = QApplication.instance()
    if app is None:
        platform.current.set_app_identity()
        # Qt WebEngine, which draws the windows, is loaded long after this
        # and refuses to start without it.
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        app = QApplication(sys.argv)
        style_message_boxes(app)
        install_qt_translator()
    # Held module-level, not merely returned: a caller that drops the
    # returned value -- which `run_resident_app` legitimately does, having
    # no further use for it before `become_resident` asks again -- would
    # otherwise let it be collected between here and `try_claim()`.
    _QAPPLICATION = app
    return app


def become_resident(
    registry: BackendRegistry,
    transport: Transport,
    start_capture_immediately: bool = False,
    start_recording_immediately: bool = False,
    **opening: object,
) -> int:
    """Build the `AppController` and run the event loop. The keyword
    arguments are what this launch came to ask for, done the same as if it
    had been forwarded: `opening` is `_open`'s.

    Assumes `transport.try_claim()` has already returned True: calling it a
    second time would have it probe its own not-yet-listening state and
    misreport itself as not primary.
    """
    # Already built by whoever called `try_claim()` -- see
    # `ensure_qapplication`, which must run before the claim, not after.
    app = ensure_qapplication()
    # First, so nothing below -- and nothing in the event loop after it --
    # can take the process down through an exception in a Qt handler. The
    # tray that tells the user does not exist yet, so it is attached below;
    # anything that fails before then is logged only.
    report: list[Callable[[str], None]] = []
    install_crash_log(notify=lambda message: report and report[0](message))

    # Ahead of first-launch setup, which points shortcuts at the copy this
    # puts in place: a portable Windows build relocates itself here, on every
    # launch, so a newer download replaces an older install.
    platform.current.ensure_stable_install()

    # Before anything that is built in it.
    apply_accent()
    controller = AppController(registry, transport)
    report.append(CrashNotice(controller.notices, crash_log_path).tell)
    app.aboutToQuit.connect(controller.finish_recording_work)
    _settle_in(controller)
    _snip_or_warm_up(controller, start_capture_immediately, start_recording_immediately)
    _open(controller, **opening)
    return app.exec()


def _open(
    controller: AppController,
    open_settings_immediately: bool = False,
    open_path_immediately: Path | None = None,
    open_editor_immediately: str | None = None,
    open_history_immediately: bool = False,
    use_tool_immediately: str | None = None,
) -> None:
    if open_settings_immediately:
        controller.open_settings()
    if open_path_immediately is not None:
        controller.open_path(open_path_immediately)
    if open_editor_immediately is not None:
        controller.open_editor(open_editor_immediately)
    if open_history_immediately:
        controller.open_history()
    if use_tool_immediately is not None:
        controller.use_tool(use_tool_immediately)


def _snip_or_warm_up(controller: AppController, snip: bool, record: bool) -> None:
    if record:
        controller.start_recording_capture()
    elif snip:
        controller.start_capture()
    else:
        # After the fonts, and never ahead of a snip already asked for.
        QTimer.singleShot(0, controller.warm_first_snip)


def _settle_in(controller: AppController) -> None:
    """What only the process that is really going to stay resident does, and
    not every `AppController` a test constructs: real, OS-level actions."""
    # In this order: on a first-ever launch the shortcut is already bound by
    # the time setup runs, so it works at once, with nothing left for a
    # restart to pick up. `WindowsPlatform.install_desktop_integration()`
    # depends on that too: it says nothing about when the shortcut takes
    # effect, because it never runs before this has.
    controller.install_hotkey_listener()
    if controller.run_first_launch_setup():
        # Here and not in `run_first_launch_setup`: only the process that
        # stays resident shows it, never a controller a test builds.
        controller.show_tour_after_first_launch()
    controller.recover_leftover_takes()
    # Before the replay starts, which may be about to record with it.
    platform.current.prepare_recording()
    controller.start_instant_replay()
    # Once a day, on the launch that becomes resident -- so at most one
    # request per day however many snips are taken, and none at all on a
    # day snipux is not opened. Says nothing unless there is something to
    # say (`check_for_updates_daily`).
    if not trial.is_on():
        controller.check_for_updates_daily()
    # The same once a day, but snipux stays resident for days, so it
    # looks again every hour (`DailyCount`).
    if not trial.is_on():
        controller.count_usage_daily()
    controller.warm_recent_thumbnails()
    # Reading the system font list is ~120ms on Windows and the first
    # overlay needs it. Once the loop is idle, so the first snip after
    # launch is not the one that pays for it.
    QTimer.singleShot(0, design.font_families)
    QTimer.singleShot(_PRELOAD_MS, load_the_windows)
    QTimer.singleShot(_PRELOAD_MS, warm_the_player)
    QTimer.singleShot(_PRELOAD_MS, ask_about_ffmpeg)
    QTimer.singleShot(_PRELOAD_MS, draw_the_first_bar_ahead)
    # From the event loop: reaching it is what "it started" means.
    QTimer.singleShot(0, controller.confirm_update)


def run_resident_app(
    registry: BackendRegistry | None = None, transport: Transport | None = None
) -> int:
    """The real, resident entry point: builds the `QApplication`, enforces
    single-instance, and runs the event loop until Quit.

    If another instance is already running, asks it to show Settings instead
    of starting a second tray icon, and returns without an event loop of its
    own. Not a capture: this is someone opening the app, from the Start Menu
    or a downloaded file, and `--snip` is how a snip is asked for. An older
    instance is asked to quit instead, and this one takes its place
    (`takeover`).
    """
    if registry is None:
        registry = build_default_registry()
    if transport is None:
        transport = QLocalSocketTransport()

    # Before try_claim(), never after -- see `ensure_qapplication`.
    ensure_qapplication()

    if not transport.try_claim():
        finished = hand_over_or_take_over(transport)
        if finished is not None:
            return finished

    return become_resident(registry, transport)
