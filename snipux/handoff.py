"""Hand a request to the resident snipux without loading Qt first.

Pressing the shortcut runs `snipux --snip` (or `--record`, for the record
shortcut), a fresh process whose only job is to tell the snipux already running
to take a snip. Through `app` that
process imported the whole application, PySide6 included, and built a
`QApplication` before it could send a single byte: about 160ms of a snip's
roughly 475ms, measured from the key press on an X11 GNOME desk. This module
imports nothing but the standard library, so a request to a resident that is
already up costs little more than starting Python.

It speaks the resident's own protocol and nothing more. On a POSIX system Qt's
`QLocalServer` listens on the Unix-domain socket `SERVER_NAME` is the path of
-- one per user, see `_server_name` -- and a request is one byte (see `app.QLocalSocketTransport`), or
that byte followed by a path to open. Where there is no such socket to reach
-- no resident yet, a stale socket file left by one that died, Windows'
named pipes -- `forward` says so, and the caller takes the full path, which
finds or becomes the resident exactly as it always has.

`--image-editor`/`--video-editor` open that editor empty, behind a byte
each. A lone argument naming an existing image or recording is a path to open
(`snipux shot.png`), forwarded the same way behind the `OPEN_REQUEST_PREFIX`
byte; the resident decides which editor it goes to. It travels as the bytes `os.fsencode` gives it,
made absolute first -- the resident's working directory is not this
process's -- so a name that isn't valid UTF-8 on Linux, or one with spaces on
Windows, arrives unharmed.
"""

from __future__ import annotations

import os
import socket
import sys

from snipux import trial

# A Unix socket's path has to fit in `sun_path`: 108 bytes on Linux, 104 on
# macOS, the terminating NUL included.
_SUN_PATH_MAX = 100
_BASE_NAME = "snipux-trial" if trial.is_on() else "snipux-resident"


def _server_name() -> str:
    """The resident's listening name: the path of a socket only this user's
    snipux uses. Everywhere else it is a named pipe, by its bare name.

    It was one name in `/tmp` for the whole machine, so a second person
    logged in on it had no resident of their own: the shortcut found the
    first one's socket and could neither use it nor replace it.

    `$TMPDIR` first: a launch given one has been put somewhere of its own,
    and is not to reach the resident outside it. Not `/tmp` itself, which
    some shells set and the session's shortcuts do not have: counting it
    left a snipux started from a terminal and one started by a shortcut
    unable to see each other. Otherwise the session's
    runtime folder, which no other user can write to, and `/tmp` with the
    user in the name where there is none.
    """
    if not hasattr(os, "getuid"):
        return _BASE_NAME
    named = f"{_BASE_NAME}-{os.getuid()}"
    temporary = os.environ.get("TMPDIR")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if temporary and os.path.normpath(temporary) != "/tmp":
        return os.path.abspath(os.path.join(temporary, named))
    if runtime and os.path.isdir(runtime) and not is_foreign(runtime):
        path = os.path.join(runtime, _BASE_NAME)
        if len(os.fsencode(path)) <= _SUN_PATH_MAX:
            return path
    return os.path.join("/tmp", named)


def is_foreign(path: str) -> bool:
    """Whether `path` exists and belongs to another user. In a folder anyone
    can write to, a socket under our name may be somebody else's, and what is
    sent to it -- paths -- is not for them."""
    try:
        return os.lstat(path).st_uid != os.getuid()
    except (AttributeError, OSError):
        return False


# The resident's listening name and its request bytes. `app.QLocalSocketTransport`
# reads these rather than repeating them, so the two ends cannot drift apart.
SERVER_NAME = _server_name()
# What every version to 1.4.1 listened on. Only ever asked, never listened on
# or removed: an upgrade leaves the old resident running, and it must be found
# rather than joined by a second one.
LEGACY_SERVER_NAME = _BASE_NAME
SNIP_REQUEST = b"S"
SETTINGS_REQUEST = b"T"
# The overlay, opened on the record side -- what the record shortcut sends.
# A resident from before it drops the byte without a word, like any other
# it does not know; only a new snipux ever binds the key that sends it.
RECORD_REQUEST = b"R"
OPEN_REQUEST_PREFIX = b"O"
HISTORY_REQUEST = b"H"
QUIT_REQUEST = b"Q"
# What Snipux does besides snipping.
TOOL_REQUESTS = {
    "text": b"X", "measure": b"M", "steps": b"G", "draw": b"D", "replay": b"Y",
}
EDITOR_REQUESTS = {"image": b"I", "video": b"V"}
# A path to open in the editor its type calls for. Not `O`: a resident from
# before the editors opens every `O` path as an image, so a recording sent
# that way would fail there with a confusing message instead of not at all.
ROUTED_OPEN_PREFIX = b"P"
# What a resident sends back for the requests above that the editors, and
# then history and quit, added. One from before them ignores those without a word, and an upgrade leaves
# exactly that resident running -- the ack is how a launcher can tell.
ACK = b"K"
# What `snipux mcp` asks of the resident, which has the clipboard and the
# overlay: a path to copy, and a snip for the user to take, behind the words
# the AI tool asked it with. Nothing in this module sends either.
COPY_REQUEST_PREFIX = b"C"
ASK_REQUEST_PREFIX = b"A"
# How the resident answers an ask, after its ack and once the snip is over:
# the path of the picture taken, the user having closed the overlay without
# one, or why it could not be taken, in a sentence -- each ended by a NUL,
# which neither a path nor a sentence holds.
ASK_TAKEN = b"F"
ASK_CANCELLED = b"N"
ASK_FAILED = b"E"
ASK_END = b"\0"
# Which version the resident is, asked by a launch that found it running: it
# answers the ack, its version and `ASK_END`. One from before this hangs up on
# the byte, as on any it does not know, and that is how a newer launch knows
# it is older (`app.takeover`). Not S, R or T: 1.6.1 acted on any message that
# only began with one of those.
VERSION_REQUEST = b"W"
ACKED_REQUESTS = (
    *EDITOR_REQUESTS.values(), ROUTED_OPEN_PREFIX, HISTORY_REQUEST, QUIT_REQUEST,
    *TOOL_REQUESTS.values(), COPY_REQUEST_PREFIX, ASK_REQUEST_PREFIX,
)

# The two from when there were two editors stay, for the shortcuts and file
# associations that pass them. `--editor` asks with the image editor's byte,
# so a resident from before it is still a resident that understands.
_TOOL_FLAGS = {
    "--copy-text": "text", "--measure": "measure", "--steps": "steps", "--draw": "draw",
    "--save-replay": "replay",
}
_EDITOR_FLAGS = {"--editor": "image", "--image-editor": "image", "--video-editor": "video"}
_REQUESTS = {
    "--snip": SNIP_REQUEST,
    "--settings": SETTINGS_REQUEST,
    "--record": RECORD_REQUEST,
    "--history": HISTORY_REQUEST,
    "--quit": QUIT_REQUEST,
    **{flag: EDITOR_REQUESTS[editor] for flag, editor in _EDITOR_FLAGS.items()},
    **{flag: TOOL_REQUESTS[tool] for flag, tool in _TOOL_FLAGS.items()},
}

# A resident that is up accepts at once; this only bounds a wedged one.
_CONNECT_TIMEOUT_S = 0.5
# How long to wait for the ack. A resident from before the editors hangs up
# straight after reading, so that case is over in milliseconds whatever
# this says; only a busy resident -- one still starting up, or held by a
# capture subprocess -- ever runs this down, and it answers once its event
# loop is free.
ACK_TIMEOUT_S = 10.0
BUSY_MESSAGE = (
    "snipux: Snipux is busy and did not answer in time. If nothing opens in "
    "a moment, try again."
)


def socket_path(server_name: str = SERVER_NAME) -> str:
    """Where `QLocalServer` puts `server_name` on a POSIX system: there, when
    it is a path, and otherwise in `QDir::tempPath()`, which is `$TMPDIR`
    when set and `/tmp` when not.
    """
    return os.path.join(os.environ.get("TMPDIR") or "/tmp", server_name)


def listening_place(server_name: str = SERVER_NAME) -> str:
    """Where the resident listens, as a person should be told it: the
    socket's path where there is one, and the bare name where Qt uses a
    named pipe instead (Windows).
    """
    return socket_path(server_name) if hasattr(socket, "AF_UNIX") else server_name


def addresses(server_name: str = SERVER_NAME) -> list[str]:
    """The sockets a resident of this user's may be listening on, as names
    for `QLocalSocket`: its own, then the one an older version used."""
    names = [server_name]
    if server_name == SERVER_NAME != LEGACY_SERVER_NAME:
        names.append(LEGACY_SERVER_NAME)
    if not hasattr(socket, "AF_UNIX"):
        return names
    return [name for name in names if not is_foreign(socket_path(name))]


# A copy of `tokens.EDITOR_IMAGE_SUFFIXES` + `EDITOR_RECORDING_SUFFIXES`,
# since importing those would load Qt. Only a speed-up: a file this misses
# takes the full path, which opens it all the same.
_OPENABLE_SUFFIXES = (
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif",
    ".mp4", ".webm", ".mkv", ".mov",
)


def _is_quick_to_open(argument: str) -> bool:
    """Whether a path can be forwarded without the full CLI looking at it
    first: one that exists, with a suffix an editor opens. Anything else --
    a typo, a text file -- goes to `app.main`, which says what is wrong in
    the terminal it was typed into.
    """
    return (
        not argument.startswith("-")
        and os.path.splitext(argument)[1].lower() in _OPENABLE_SUFFIXES
        and os.path.isfile(argument)
    )


def forward(arguments: list[str], server_name: str = SERVER_NAME) -> bool:
    """Send the request `arguments` names to a running resident, and say
    whether it was delivered.

    Only a lone `--snip`, `--record`, `--settings`, `--history`, `--quit`,
    `--copy-text`, `--measure`, `--steps`, `--draw`, `--save-replay`, `--editor` (or the older
    `--image-editor`, `--video-editor`), or the path of an existing file an editor opens
    (alone, or after one of the editor flags) is a request; anything else
    belongs to the full CLI. False whenever the
    resident cannot be reached this way, or hangs up on a request that
    expects an ack, which is never an error -- it is the caller's cue to
    take the full path. A resident that is reached but too busy to answer
    counts as delivered: it has the request.
    """
    if (
        len(arguments) == 2
        and arguments[0] in _EDITOR_FLAGS
        and not arguments[1].startswith("-")
    ):
        # `--editor %f` from a desktop entry, given a file: the file
        # opens in whichever editor its type calls for, as a bare path does.
        arguments = arguments[1:]
    if len(arguments) != 1:
        return False
    argument = arguments[0]
    if argument in _REQUESTS:
        payload = _REQUESTS[argument]
    elif _is_quick_to_open(argument):
        # Made absolute here, before it travels anywhere -- the resident's
        # working directory is not this process's.
        payload = ROUTED_OPEN_PREFIX + os.fsencode(os.path.abspath(argument))
    else:
        return False
    if not hasattr(socket, "AF_UNIX"):
        return False
    return any(
        _deliver(payload, socket_path(name)) for name in addresses(server_name)
    )


def _deliver(payload: bytes, path: str) -> bool:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(_CONNECT_TIMEOUT_S)
            connection.connect(path)
            connection.sendall(payload)
            if payload[:1] not in ACKED_REQUESTS:
                return True
            connection.settimeout(ACK_TIMEOUT_S)
            try:
                reply = connection.recv(len(ACK))
            except TimeoutError:
                # Busy, not old: the request is in its queue. Handing this
                # to the full CLI would send it a second time.
                print(BUSY_MESSAGE, file=sys.stderr)
                return True
            # A hang-up without the ack is a resident from before the
            # editors, and the full CLI knows what to do about one; this
            # module cannot without loading Qt.
            return reply == ACK
    except OSError:
        return False


def cli() -> int:
    """The `snipux` console script: a request is forwarded from here, and
    everything else goes through `app.cli`.
    """
    if forward(sys.argv[1:]):
        return 0
    from snipux.app import cli as full_cli

    return full_cli()


def gui() -> int:
    """The `snipuxw` GUI script: the same, through `app.gui`."""
    if forward(sys.argv[1:]):
        return 0
    from snipux.app import gui as full_gui

    return full_gui()
