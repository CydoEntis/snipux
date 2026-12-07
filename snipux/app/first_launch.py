"""Desktop integration, installed by the first launch rather than by a
`snipux --setup` somebody has to remember to run."""

from __future__ import annotations

from typing import Callable

from snipux import platform, setup_desktop


def set_up_once(say: Callable[[str], None]) -> bool:
    """Install desktop integration the first time this process is ever the
    resident instance. True when this was that first time -- the one launch
    the tour opens by itself on, so it is not shown again after an update.

    `setup_desktop.load_setup_complete()` is the record that it ran at
    all, and `load_integration_target()` is the record of *which build
    it ran for*. The second exists because the first is not enough:
    install the Windows installer over a pip install, or the .deb over
    a pipx one, and setup has certainly run -- for a binary that is
    still sitting on disk and is no longer the one you just installed.
    The Start Menu entry and the autostart entry both keep launching
    the old one, which is how an upgrade silently un-upgrades itself at
    the next login. Measured on a real machine doing exactly that.

    So a launch whose own path is not the one the entries name rewrites
    them, quietly: the user did not ask for a report, they asked for the
    version they installed. `--setup` stays the explicit way to redo it by
    hand, and `--remove` deletes the config file both records live in.
    """
    if setup_desktop.load_setup_complete():
        _repoint_if_stale(say)
        return False

    try:
        done = platform.current.install_desktop_integration() == 0
    except platform.UnimplementedPlatformError as exc:
        # Recorded anyway: retrying (and re-printing this note) on
        # every single launch would be worse than a user re-running
        # --setup once real support lands on this platform.
        setup_desktop.save_setup_complete(True)
        say(str(exc))
        return True

    # Recorded even when it was not done, or this would be said at every
    # launch from a checkout. No target is, so a launch that does find one
    # sets up then.
    setup_desktop.save_setup_complete(True)
    if not done:
        say(
            "Snipux could not add itself to the app menu or to what starts "
            "at login. Run `snipux --setup` to see why."
        )
        return True
    _record_integration(integration_target())
    _announce(say)
    return True


def integration_target() -> str:
    """The path the desktop entries would be written with right now.

    `find_console_script()` and not `sys.executable`, because it already
    answers this question per build: the AppImage file rather than the
    squashfs mount it is running from, the frozen exe rather than an
    interpreter, and pip's own console script rather than python.exe --
    which is what makes this comparable across launches of the *same*
    install while still differing between two different ones.
    """
    found = setup_desktop.find_console_script()
    return str(found) if found is not None else ""


def _record_integration(target: str) -> None:
    setup_desktop.save_integration_target(target)
    setup_desktop.save_integration_revision(setup_desktop.INTEGRATION_REVISION)


def _announce(say: Callable[[str], None]) -> None:
    problem = platform.current.shortcut_problem
    if problem is not None:
        # Announcing a shortcut that was never bound sent people looking
        # for what was wrong with their keyboard.
        say(f"Snipux is set up and starts at login, but its shortcut is not: {problem}")
        return
    shortcut = setup_desktop.human_shortcut(setup_desktop.load_shortcut())
    jobs = [f"{shortcut} starts a snip", *_optional_jobs()]
    listed = jobs[0] if len(jobs) == 1 else f"{', '.join(jobs[:-1])} and {jobs[-1]}"
    said = f"Snipux is set up and starts at login. {listed}. Change shortcuts any time in Settings."
    say(" ".join([said, *_unbound()]))


def _optional_jobs() -> list[str]:
    """What each optional shortcut that works does."""
    record = setup_desktop.load_record_shortcut()
    history = setup_desktop.load_history_shortcut()
    jobs = []
    if record is not None and platform.current.record_shortcut_problem is None:
        jobs.append(f"{setup_desktop.human_shortcut(record)} a recording")
    if history is not None and platform.current.history_shortcut_problem is None:
        jobs.append(f"{setup_desktop.human_shortcut(history)} shows your recents")
    text = setup_desktop.load_text_shortcut()
    if text is not None and _tool_problems()[setup_desktop.TEXT.noun] is None:
        jobs.append(f"{setup_desktop.human_shortcut(text)} copies text")
    return jobs


def _unbound() -> list[str]:
    problems = {
        setup_desktop.RECORD.noun: platform.current.record_shortcut_problem,
        setup_desktop.HISTORY.noun: platform.current.history_shortcut_problem,
        **_tool_problems(),
    }
    return [
        f"Its {noun} is not bound: {problem}"
        for noun, problem in problems.items()
        if problem is not None
    ]


def _repoint_if_stale(say: Callable[[str], None]) -> None:
    """Rewrite the desktop entries when they name a different build, or
    were written by a snipux that wrote fewer of them.

    Silent on the happy path, which is nearly every launch: the record
    matches and there is nothing to do. An empty record is the same
    answer -- it means the entries predate this record existing, and
    rewriting them to the build that is running is right either way.
    """
    target = integration_target()
    if not target:
        return
    moved = target != setup_desktop.load_integration_target()
    behind = setup_desktop.load_integration_revision() < setup_desktop.INTEGRATION_REVISION
    if not moved and not behind:
        return
    try:
        if moved:
            rewritten = _repoint_everything(say)
        else:
            # An upgrade from a snipux without the editors: only what is new.
            # Rerunning all of it would put back a shortcut rebound in
            # GNOME's own settings, or an autostart entry the user deleted.
            rewritten = platform.current.install_editor_integration() == 0
    except platform.UnimplementedPlatformError:
        # Nothing to re-point on a platform that never pointed anywhere.
        return
    if rewritten:
        # Otherwise not recorded, so the next launch tries again.
        _record_integration(target)


def _repoint_everything(say: Callable[[str], None]) -> bool:
    # Windows bound them before this, and has said so already.
    already_said = _shortcut_problems()
    if platform.current.install_desktop_integration() != 0:
        return False
    new = [
        f"The {noun} could not be pointed at this Snipux: {problem}"
        for noun, problem in _shortcut_problems().items()
        if problem is not None and problem != already_said[noun]
    ]
    if new:
        # The one thing here worth saying: the old binding names
        # a build that may be gone.
        say("\n".join(new))
    return True


def _shortcut_problems() -> dict[str, str | None]:
    return {
        "shortcut": platform.current.shortcut_problem,
        "record shortcut": platform.current.record_shortcut_problem,
        "recents shortcut": platform.current.history_shortcut_problem,
        **_tool_problems(),
    }


def _tool_problems() -> dict[str, str | None]:
    return {
        tool.noun: platform.current.tool_shortcut_problems.get(tool)
        for tool in setup_desktop.TOOLS
    }
