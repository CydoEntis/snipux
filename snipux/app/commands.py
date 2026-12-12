"""What each thing on the command line does."""

from __future__ import annotations

import argparse
import os
import sys
from functools import partial
from pathlib import Path

from snipux import handoff, platform
from snipux.app.grab import grab
from snipux.app.delivery import after_delivery, report_delivery
from snipux.app.first_launch import repoint_now
from snipux.app.local_socket import QLocalSocketTransport
from snipux.app.openable import unopenable_reason
from snipux.app.parser import build_parser, refuse_what_does_not_go_together
from snipux.app.registries import build_default_registry
from snipux.app.resident import become_resident, ensure_qapplication
from snipux.app.transport import Delivery, Transport
from snipux.app.update_command import run_update
from snipux.capture import BackendRegistry

# Where argparse puts each tool's flag.
_TOOL_ARGUMENTS = {
    "text": "copy_text", "measure": "measure", "steps": "steps", "draw": "draw",
    "replay": "save_replay",
}


def main(
    argv: list[str] | None = None,
    registry: BackendRegistry | None = None,
    transport: Transport | None = None,
    recorder_registry=None,
) -> int:
    """CLI entry point. Accepts an optional `registry` to stay testable
    without needing real backend availability on the machine running the
    tests, and an optional `transport` (same DI shape) for `--snip`.

    `recorder_registry` is the same DI shape again, for `--list-backends`.
    Injected rather than always built from `platform.current` so the tests
    assert against backends they name themselves: a test must not pass or
    fail by what the machine running it happens to have.

    Never the resident app on a bare launch: `entry.py` dispatches that to
    `run_resident_app()`, and this returns at once for everything but a
    request nothing was running to take.
    """
    if argv is None:
        argv = sys.argv[1:]

    parser = build_parser()
    if not argv:
        parser.print_help()
        return 0

    args = parser.parse_args(argv)
    refuse_what_does_not_go_together(parser, args)

    answered = _without_a_display(args)
    if answered is not None:
        return answered
    request = _request_for(args)
    if request is not None:
        return request(args, registry, transport)

    if registry is None:
        registry = build_default_registry()
    if args.list_backends:
        return _list_backends(registry, recorder_registry)
    parser.print_help()
    return 0


def _without_a_display(args: argparse.Namespace) -> int | None:
    """The actions that need no registry, transport or display, done before
    any is built. None when `args` asks for none of them.

    Desktop integration goes through the platform seam rather than calling
    setup_desktop directly, so a run on Windows reaches its own and macOS
    raises `UnimplementedPlatformError` naming itself, instead of either
    writing `.desktop` files under fake XDG paths.
    """
    if args.setup:
        return platform.current.install_desktop_integration(
            shortcut=args.shortcut,
            record_shortcut=args.record_shortcut,
            history_shortcut=args.history_shortcut,
        )
    if args.repair_shortcuts:
        return repoint_now()
    if args.remove:
        return platform.current.remove_desktop_integration()
    if args.update:
        return run_update()
    return None


def _request_for(args: argparse.Namespace):
    """The command that asks the resident for what `args` names, or becomes
    it, or None when they name nothing of the kind."""
    if args.snip:
        return _snip
    if args.record:
        return _record
    if args.settings:
        return _settings
    if args.history:
        return _history
    for tool in handoff.TOOL_REQUESTS:
        if getattr(args, _TOOL_ARGUMENTS[tool]):
            return partial(_tool, tool)
    if args.quit:
        return _quit
    if args.grab:
        return _grab
    if args.path is not None:
        return _open_path
    if args.editor or args.image_editor or args.video_editor:
        return _editor
    return None


def _claimed(transport: Transport) -> bool:
    """Whether this launch is now the resident.

    Every request below forwards to the resident when there is one and
    becomes it when there is not. Giving the claim up instead is what made
    the capture shortcut depend on invisible state: nothing starts a resident
    on its own, so the first press after login -- or after any crash -- did
    nothing, silently. And a window opened in a short-lived process of its
    own would be a second, disconnected one, beside the instance that holds
    the live hotkey registration and every other window.
    """
    # Before try_claim(), never after -- see `ensure_qapplication`.
    ensure_qapplication()
    return transport.try_claim()


def _become(registry: BackendRegistry | None, transport: Transport, **opening) -> int:
    if registry is None:
        registry = build_default_registry()
    return become_resident(registry, transport, **opening)


def _snip(_args, registry, transport) -> int:
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, start_capture_immediately=True)
    transport.send_snip_request()
    return 0


def _record(_args, registry, transport) -> int:
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, start_recording_immediately=True)
    transport.send_record_request()
    return 0


def _settings(_args, registry, transport) -> int:
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, open_settings_immediately=True)
    transport.send_settings_request()
    return 0


def _history(_args, registry, transport) -> int:
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, open_history_immediately=True)
    return report_delivery(transport.send_history_request())


def _tool(tool: str, _args, registry, transport) -> int:
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, use_tool_immediately=tool)
    return report_delivery(transport.send_tool_request(tool))


def _grab(args, registry, _transport) -> int:
    return grab(args.path, registry)


def _quit(_args, _registry, transport) -> int:
    # Never claims: asking for a Snipux to stop must not start one.
    transport = transport if transport is not None else QLocalSocketTransport()
    ensure_qapplication()
    delivery = transport.send_quit_request()
    if delivery is Delivery.UNREACHABLE:
        print("Snipux is not running.")
        return 0
    return report_delivery(delivery)


def _editor(args, registry, transport) -> int:
    editor = "video" if args.video_editor else "image"
    transport = transport if transport is not None else QLocalSocketTransport()
    if _claimed(transport):
        return _become(registry, transport, open_editor_immediately=editor)
    return after_delivery(transport.send_editor_request(editor))


def _open_path(args, registry, transport) -> int:
    # Made absolute before it travels anywhere: the resident may not share
    # this process's working directory.
    target = Path(os.path.abspath(args.path))
    transport = transport if transport is not None else QLocalSocketTransport()
    ensure_qapplication()
    reason = unopenable_reason(target)
    if reason is not None:
        print(f"snipux: {reason}", file=sys.stderr)
        return 1
    if _claimed(transport):
        return _become(registry, transport, open_path_immediately=target)
    return after_delivery(transport.send_open_request(target), path=target)


def _list_backends(registry, recorder_registry) -> int:
    _print_backends(registry, heading="capture backends:")
    if recorder_registry is None:
        recorder_registry = platform.current.build_recording_registry()
    print()
    _print_backends(recorder_registry, heading="recording backends:")
    return 0


def _print_backends(registry, heading: str) -> None:
    """Print one registry's backends. `registry` is a `BackendRegistry` or
    a `RecorderRegistry` -- this only needs `__len__`/`__iter__` and the
    name/availability trio both already satisfy, so recording backends are
    reportable without a second copy of this.
    """
    print(heading)
    if len(registry) == 0:
        # The output must never be silently empty in a way that looks like
        # a bug.
        print("no backends registered")
        return
    for backend in registry:
        if backend.is_available():
            print(f"{backend.name()}: available")
            continue
        reason = backend.unavailable_reason()
        if reason:
            print(f"{backend.name()}: unavailable ({reason})")
        else:
            print(f"{backend.name()}: unavailable")
