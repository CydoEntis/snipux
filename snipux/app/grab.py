"""`snipux --grab`: the whole desktop as a PNG, for a script to work on."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice

from snipux.app.registries import build_default_registry
from snipux.app.resident import ensure_qapplication
from snipux.capture import BackendRegistry, CaptureError


def grab(target: str | None, registry: BackendRegistry | None = None) -> int:
    """To the file `target`, or to standard output for None or "-". Its own
    process: a resident has no way to hand a picture back."""
    ensure_qapplication()
    try:
        if registry is None:
            registry = build_default_registry()
        image = registry.capture().image
    except CaptureError as exc:
        return _failed(str(exc))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        return _failed("the picture could not be encoded")
    try:
        if target in (None, "-"):
            sys.stdout.buffer.write(bytes(data))
            sys.stdout.buffer.flush()
        else:
            Path(target).write_bytes(bytes(data))
    except OSError as exc:
        return _failed(str(exc))
    return 0


def _failed(reason: str) -> int:
    print(f"snipux: {reason}", file=sys.stderr)
    return 1
