"""Where a launch that `snipux.handoff` could not forward ends up."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from snipux import hostenv, platform
from snipux.app.commands import main
from snipux.app.parser import EXPORT_FLAG, MCP_COMMAND, STUDIO_FLAG
from snipux.app.resident import run_resident_app
from snipux.app.transport import ClaimError
from snipux.platform.windows import reattach_console


def cli() -> int:
    """The full CLI: what `snipux` and `python -m snipux` reach whenever
    `snipux.handoff` cannot forward their request to a running snipux, and
    what the windowed PyInstaller build runs directly.

    A `console_scripts` entry point calls `module:function()` directly, so
    it cannot execute an `if __name__ == "__main__":` block -- this
    reproduces `__main__.py`'s dispatch rule (arguments present -> the
    display-free CLI diagnostics in `main()`; none -> the resident,
    tray-icon app) as an importable function instead.

    With no arguments, `platform.current.relaunch_without_console()` gets
    the launch first (#52). On Windows this process is running inside a
    console, and closing that console would close the tray app with it, so
    it starts `snipuxw` detached and this process returns, taking the
    console with it. Anywhere there is nothing to hand off to -- Linux,
    macOS, a frozen build, a checkout, or an install whose `snipuxw` cannot
    be found -- it becomes the resident app itself, as it always has.
    """
    return _dispatch(may_relaunch=True)


def gui() -> int:
    """What `snipuxw` reaches through `snipux.handoff`: what the Windows
    Start Menu and Startup shortcuts run, and what a bare `snipux` hands off
    to (#52).

    `cli()`'s dispatch without the relaunch. This process already has no
    console for anything to close, and relaunching would only start
    another copy of itself.
    """
    return _dispatch(may_relaunch=False)


def _dispatch(*, may_relaunch: bool) -> int:
    """The body `cli()` and `gui()` share.

    `reattach_console()` (SNX-100) runs first, before anything else here
    has a chance to `print()` -- every launch path goes through this, which
    is what makes it the right place for a step that has to happen before
    anything can safely write to stdout/stderr at all.

    It only joins the parent's console when there are arguments. A command
    has output someone in that terminal is waiting to read. The resident
    app has none, runs until Quit, and a console it had attached itself to
    would take it down when closed -- #52's bug, reached from the inside
    instead of through a console-stub launcher.
    """
    arguments = sys.argv[1:]
    if arguments == [MCP_COMMAND]:
        return _serve_mcp()
    if arguments[:1] == [STUDIO_FLAG]:
        return _draw_for_the_resident(arguments[1])
    if arguments == [EXPORT_FLAG]:
        return _export_for_the_editor()
    # Ahead of the console on purpose: see the Windows implementation.
    handed_off = platform.current.hand_off_to_stable_install(arguments)
    if handed_off is not None:
        return handed_off
    reattach_console(attach=bool(arguments))
    # Before anything starts a program: from inside a bundle they would
    # inherit its libraries and fail -- see snipux/hostenv.py.
    hostenv.install()
    try:
        if arguments:
            return main()
        if may_relaunch and platform.current.relaunch_without_console():
            return 0
        return run_resident_app()
    except ClaimError as error:
        _say_snipux_cannot_start(str(error))
        return 1


def _serve_mcp() -> int:
    """`snipux mcp`, ahead of everything else `_dispatch` does to a launch.

    Its stdin and stdout are the protocol, so nothing may take them: not
    `reattach_console`, which would point stdout at the terminal a client was
    started from instead of at the client's pipe, and not the Windows
    portable exe's hand-off to its installed copy, a second process the
    client never started. Never the resident either, and nothing forwards
    it to one (`handoff.forward` takes only flags and files).
    """
    hostenv.install()
    # Here, not at the top: starting the tray loads no shapes or backdrop.
    from snipux.mcp import run

    return run()


def _export_for_the_editor() -> int:
    """The editor's own helper, which writes one export."""
    from snipux.player.export.apart.writing import run

    return run()


def _draw_for_the_resident(name: str) -> int:
    """The resident's own helper, which draws its bars. Ahead of everything
    that would make a Snipux of its own of it."""
    from snipux.webui.studio.helper import run

    return run(name)


def _say_snipux_cannot_start(message: str) -> None:
    """Tell the user this launch is giving up, and why.

    On stderr for a terminal, and in a dialog as well: a launch from the
    shortcut or the app grid has no terminal, and giving up where nobody
    can see it is the failure this exists to end. The `QApplication` is
    already up -- every path builds it before `try_claim()`.
    """
    if sys.stderr is not None:
        print(message, file=sys.stderr)
    if QApplication.instance() is not None:
        QMessageBox.warning(None, "Snipux", message)
