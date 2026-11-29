"""Everything `--setup` puts on this machine, and `--remove` takes off (SNX-92).

Windows-native rather than a pretense of Linux's `.desktop`/gsettings
mechanism.

Startup-folder shortcut, not the Run registry key, for autostart:
it is a plain file, inspectable in Explorer and removable by
deleting it, the same properties that make Linux's autostart
`.desktop` file (rather than some registry-like GNOME setting)
the right analogue to reuse -- and it lets `write_shortcut()`
be called twice with the same arguments rather than needing
a second, registry-flavoured code path for what is otherwise the
exact same step.

`shortcut`, if given, is validated and remembered (like Linux's
`run_setup`) but not bound here -- Windows has no persistent,
setup-time keybinding mechanism the way GNOME's custom-keybindings
are; `bind_shortcut()` (SNX-91) registers it fresh, in-process,
every time snipux actually starts, so that is when it takes effect
and this only has to make sure the right value is on record for it
to read.

`install()` used to end by printing "<shortcut> will be registered the
next time snipux starts" -- true of a bare `snipux --setup` run,
which never holds a `RegisterHotKey` registration of its own, but
false of the one caller that actually matters (SNX-101):
`AppController.run_first_launch_setup()` calls this from the
already-resident process, and only after `install_hotkey_listener()`
has already bound the shortcut in that same process -- so the
shortcut this note claimed was still pending had, in fact, already
been working since before it was even called. Printing
it anyway was also a console line a windowed build has no console
to show (SNX-100), so it was silent noise on top of being wrong.
It says nothing about the shortcut at all now;
`bind_shortcut()`'s own return value, surfaced through
`AppController._report_shortcut()` (the tray, or Settings), is the
one place that ever reports whether it actually took.

Both shortcuts launch `snipuxw.exe` (#52), pip's GUI-stub launcher,
never the `snipux.exe` console script: a shortcut to that opens a
console window that stays for as long as Snipux runs, and closing
it closes Snipux. `windowless_launcher()` is asked first, because it
reads where pip actually put the launcher instead of hoping PATH
includes that folder; `find_console_script()` is the fallback, and
is also what still recognises a frozen build as its own launcher.
"""

from __future__ import annotations

import sys

from snipux import log, setup_desktop

from . import editor_entry, launcher
from .editor_entry import remove_editor_shortcuts
from .folders import icon_path, portable_exe_path, start_menu_dir, startup_dir
from .open_with import unregister_open_with
from .shortcuts import remove_icon, remove_shortcut, write_icon, write_shortcut
from .stable_copy import remove_stable_copy


def _remember(shortcut: str) -> bool:
    """Put `shortcut` on record for `bind_shortcut()` to read. False, said
    on stderr, only for one that cannot be bound at all."""
    problem = setup_desktop.validate_shortcut(shortcut)
    if problem is not None:
        print(f"error: {problem}", file=sys.stderr)
        return False
    if not setup_desktop.save_shortcut(shortcut):
        log.note(
            f"Note: could not remember {setup_desktop.human_shortcut(shortcut)} -- "
            "it will be bound this run, but a future --setup will revert it.",
            to_stderr=True,
        )
    return True


def install(shortcut: str | None) -> int:
    """Write everything, pointing at the stable copy of a portable build.

    Returns 1 (and prints why, to stderr) only when no launcher can
    be found -- every other step can still report its own
    outcome without it, mirroring `setup_desktop.run_setup()`'s own
    "one missing prerequisite is fatal, everything else is a note" split.

    `ensure_stable_copy()` (SNX-103) runs next, before either
    shortcut is written: a portable `snipux.exe` relocates itself to
    `portable_exe_path()` at this point, and the shortcuts below are
    pointed at that stable copy rather than at `exec_path` itself
    whenever relocation actually happened -- which is also what
    `ensure_stable_install()` (called separately, once per launch, by
    `app._become_resident()`) has usually already done by the time
    this runs, so the second call here is normally the cheap,
    already-in-place no-op `ensure_stable_copy()`'s own docstring
    describes. A no-op for anything that isn't a portable build (a
    pip/pipx install, a source checkout), which is what leaves
    `exec_path` -- the launcher found above -- untouched for those.
    """
    if shortcut is not None and not _remember(shortcut):
        return 1

    exec_path = launcher.launcher_for_integration()
    if exec_path is None:
        return 1

    icon = icon_path()
    has_icon = write_icon(icon)

    write_shortcut(
        start_menu_dir() / "snipux.lnk", exec_path, icon if has_icon else None, "Start Menu"
    )
    if setup_desktop.load_tray_toggles()["startup"]:
        write_shortcut(
            startup_dir() / "snipux.lnk", exec_path, icon if has_icon else None, "Startup"
        )
    else:
        # Turned off in Settings -- see `setup_desktop.run_setup`.
        print("Startup entry not written: starting with the session is off in Settings")
    editor_entry.write_editor_integration(exec_path, icon if has_icon else None)

    return 0


def install_editor() -> int:
    """The editor's Start Menu shortcut, "Open with" and the app icon,
    alone -- see `Platform.install_editor_integration`. Points at the
    same launcher `install_desktop_integration()` would, without
    rewriting the Startup shortcut.
    """
    exec_path = launcher.launcher_for_integration()
    if exec_path is None:
        return 1
    icon = icon_path()
    # Rewritten too: the .ico is built from the bundled PNGs, so an
    # upgrade that redrew the icon is not seen until it is.
    has_icon = write_icon(icon)
    editor_entry.write_editor_integration(exec_path, icon if has_icon else None)
    return 0


def remove() -> int:
    """The exact counterpart to `install_desktop_integration()`:
    deletes the Start Menu shortcut, the Startup shortcut, the editor's
    Start Menu shortcut and "Open with" registrations, the generated
    `.ico`, the relocated portable-build copy (SNX-103), and
    snipux's own settings and logs -- mirroring `setup_desktop.
    run_remove()` step for step. Always returns 0, the same reasoning
    `run_remove()` states for its own return: every step already
    reports its own failure or absence as a note rather than raising.

    `portable_exe_path()` is attempted unconditionally, the same as
    the icon and both shortcuts above it -- it reports "nothing to
    remove" and moves on when there was never a portable copy to
    begin with (a pip/pipx install, a source checkout), rather than
    this method first checking `sys.frozen` to decide whether to try.
    """
    remove_shortcut(start_menu_dir() / "snipux.lnk", "Start Menu")
    remove_shortcut(startup_dir() / "snipux.lnk", "Startup")
    remove_editor_shortcuts()
    unregister_open_with()
    remove_icon(icon_path())
    remove_stable_copy(portable_exe_path())
    setup_desktop.remove_own_files()

    return 0


def starts_at_login() -> bool:
    return (startup_dir() / "snipux.lnk").exists()


def set_start_at_login(enabled: bool) -> bool:
    lnk = startup_dir() / "snipux.lnk"
    if not enabled:
        return remove_shortcut(lnk, "Startup")
    exec_path = launcher.launcher_for_integration()
    if exec_path is None:
        return False
    icon = icon_path()
    return write_shortcut(
        lnk, exec_path, icon if write_icon(icon) else None, "Startup"
    )
