"""The command line's arguments."""

from __future__ import annotations

import argparse

from snipux import setup_desktop

# The flags that each ask for one thing, of which a command names at most one.
_ACTIONS = (
    (
        "--list-backends",
        "print each registered capture and recording backend's name, "
        "availability, and reason if unavailable -- the way to ask whether "
        "this machine can snip and whether it can record, which are "
        "separate questions with separate answers",
    ),
    (
        "--snip",
        "ask an already-running Snipux instance to start a capture, "
        "starting one first if none is running yet (for binding to a "
        "key such as Print Screen)",
    ),
    (
        "--record",
        "the same as --snip, with the overlay already switched to "
        "Record: drag a region and it is armed for recording rather than "
        "taken as a screenshot (for binding to a second key)",
    ),
    (
        "--settings",
        "open the Settings window -- asking an already-running Snipux "
        "instance to raise its own if there is one, starting one first if "
        "not (same rule --snip follows). The way in on a machine with no "
        "tray icon, e.g. stock GNOME without the AppIndicator extension",
    ),
    (
        "--history",
        "show what Snipux recently copied and saved, or put it away "
        "if it is up (for binding to a third key)",
    ),
    (
        "--copy-text",
        "drag a box over anything on the screen and copy the words in it",
    ),
    (
        "--measure",
        "hover over anything on the screen to see its size, or drag to "
        "measure a distance",
    ),
    (
        "--steps",
        "start recording steps -- a numbered picture at each click, for a "
        "how-to guide -- or finish the recording that is running",
    ),
    (
        "--draw",
        "draw over the screen, for showing something on a call or in a "
        "recording -- or stop drawing, if you are",
    ),
    (
        "--save-replay",
        "save the last minutes Instant replay has kept, when it is on "
        "(Settings, Recordings)",
    ),
    (
        "--grab",
        "write a picture of the whole desktop to PATH as a PNG, or to standard "
        "output with no PATH or with -, showing nothing -- for scripts",
    ),
    ("--quit", "stop the Snipux that is running. Does nothing when none is"),
    (
        "--editor",
        "open the editor window, to open or drop a screenshot or a "
        "recording into -- or, with PATH, open PATH -- asking an "
        "already-running Snipux instance to do it if there is one (same "
        "rule --snip follows)",
    ),
    # From when there were two editors. Not listed, but shortcuts and file
    # associations made then still pass them.
    ("--image-editor", argparse.SUPPRESS),
    ("--video-editor", argparse.SUPPRESS),
    (
        "--setup",
        "install desktop integration for this installed copy of "
        "Snipux -- no repository checkout needed. On Linux: the desktop "
        "entry, the autostart entry and the GNOME shortcuts. On Windows: a "
        "Start Menu shortcut, a Startup entry and the registered hotkeys. "
        f"The shortcut is {setup_desktop.DEFAULT_SHORTCUT} unless "
        "--shortcut says otherwise",
    ),
    # What the Windows installer runs before it starts Snipux, so the Start
    # menu names the copy it installed even when that start fails.
    ("--repair-shortcuts", argparse.SUPPRESS),
    (
        "--remove",
        "undo everything --setup did -- the desktop/Start Menu entry, "
        "autostart entry, installed icons and bound shortcut -- and delete "
        "Snipux's settings, watermark image and logs. Your snips, recordings "
        "and Hide sensitive word list are kept. Run this before `pipx "
        "uninstall snipux` so nothing else is left behind",
    ),
    (
        "--update",
        "fetch and install the newest Snipux from PyPI, then report "
        "what to restart -- the same pip command the README gives, without "
        "anyone having to keep a URL",
    ),
)

_PATH_HELP = (
    "open this file in its editor -- a recording (.mp4, .webm, "
    ".mkv, .mov) in the player, an image in Edit with the "
    "full toolbar -- forwarded to an already-running Snipux instance the way --snip "
    "already is, starting one first if none is running yet"
)

_SHORTCUT_HELP = (
    "with --setup, bind this accelerator instead of the default "
    f"{setup_desktop.DEFAULT_SHORTCUT}, and remember it so later "
    "--setup runs (every install.sh does one) keep it. Either "
    "spelling is accepted -- the readable 'Super+Shift+X' or "
    "gsettings' '<Super><Shift>x' -- since normalise_shortcut() "
    "reduces both to the same canonical form"
)

_RECORD_SHORTCUT_HELP = (
    "with --setup, bind this accelerator to --record instead of "
    f"the default {setup_desktop.DEFAULT_RECORD_SHORTCUT}, and remember "
    "it; 'off' leaves recording without a shortcut. It cannot be the "
    "combination the snip shortcut uses"
)

_HISTORY_SHORTCUT_HELP = (
    "with --setup, bind this accelerator to --history instead of the "
    f"default {setup_desktop.DEFAULT_HISTORY_SHORTCUT}, and remember it; "
    "'off' leaves it without a shortcut"
)

# `snipux mcp`: a command rather than a flag, as AI tools' own setup lines
# spell such servers. `app.entry` takes it before argparse sees anything.
MCP_COMMAND = "mcp"
# A bundle starting itself to draw the bars (`webui.studio`). Not in `--help`:
# nobody else has a use for it.
STUDIO_FLAG = "--studio"
# And starting itself to write an export (`player.export.apart`).
EXPORT_FLAG = "--export-apart"

_EPILOG = (
    f"snipux {MCP_COMMAND}: serve the Model Context Protocol on standard input "
    "and output, so an AI tool can take screenshots and recordings and annotate "
    "pictures with Snipux. See docs/MCP.md."
)

# A desktop entry's `Exec` passes the file it was opened with after these.
_TAKES_A_PATH = ("--grab", "--editor", "--image-editor", "--video-editor")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="snipux",
        description="Snip, annotate and record your screen -- a Snipping Tool "
        "workalike for Linux and Windows.",
        epilog=_EPILOG,
    )
    group = parser.add_mutually_exclusive_group()
    for flag, explanation in _ACTIONS:
        group.add_argument(flag, action="store_true", help=explanation)
    parser.add_argument("path", nargs="?", metavar="PATH", help=_PATH_HELP)
    parser.add_argument("--shortcut", metavar="ACCELERATOR", help=_SHORTCUT_HELP)
    parser.add_argument(
        "--record-shortcut", metavar="ACCELERATOR", help=_RECORD_SHORTCUT_HELP
    )
    parser.add_argument(
        "--history-shortcut", metavar="ACCELERATOR", help=_HISTORY_SHORTCUT_HELP
    )
    return parser


def refuse_what_does_not_go_together(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> None:
    """What the mutually exclusive group cannot say: argparse has no way to
    put a positional in one, and the shortcut flags modify `--setup`
    rather than being actions of their own."""
    if args.shortcut is not None and not args.setup:
        parser.error("--shortcut only means anything alongside --setup")
    if args.record_shortcut is not None and not args.setup:
        parser.error("--record-shortcut only means anything alongside --setup")
    if args.history_shortcut is not None and not args.setup:
        parser.error("--history-shortcut only means anything alongside --setup")
    if args.path is None:
        return
    for flag, _explanation in _ACTIONS:
        named = getattr(args, flag.lstrip("-").replace("-", "_"))
        if named and flag not in _TAKES_A_PATH:
            parser.error(f"argument PATH: not allowed with argument {flag}")
