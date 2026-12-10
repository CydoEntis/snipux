"""Pinning and unpinning: keeping a capture in Recents until it is let go.

A pinned file is the user's own and stays where it is. Something only copied is
written into the folder of pins, which is the one time snipux writes a copy to
disk, and is taken out of it again when it is unpinned.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import uuid
from pathlib import Path

from snipux import history, output
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder import takes
from snipux.config import pins as store
from snipux.history import Entry


class PinnedCaptures:
    """What is pinned, as entries Recents can show. The same pin is the same
    object from one look to the next, so it stays selected."""

    def __init__(self, saves: RecentSaves):
        self._saves = saves
        self._copies: dict[str, output.PinnedCopy] = {}

    def entries(self) -> list[Entry]:
        """Those that can be shown. A pin whose file is not there just now is
        kept: it may be on a disk that is away."""
        return [entry for entry in map(self._entry, store.load_pins()) if entry is not None]

    def is_pinned(self, entry: Entry) -> bool:
        return self._find(entry) is not None

    def pin(self, entry: Entry) -> Entry:
        """The pinned entry `entry` has become. Raises `OSError` where it
        could not be kept, and then nothing has changed."""
        path = _users_file(entry)
        pin = _pin_of_file(entry, path) if path is not None else _pin_of_copy(entry)
        if not store.save_pins([*store.load_pins(), pin]):
            _delete_own_file(pin)
            raise OSError(f"could not write {store.pins_path()}")
        if isinstance(entry, Path):
            return entry
        if path is not None:
            self._saves.describe(path, window=entry.window, duration=entry.duration)
        else:
            # It is the pin now, and a recent no longer.
            output.forget_copy(entry)
        return self._entry(pin)

    def unpin(self, entry: Entry) -> Entry:
        """The recent it has gone back to being. Raises `OSError` where it
        could not, and then it is still pinned."""
        pin = self._find(entry)
        if pin.kind == store.FILE:
            self._forget(pin)
            self._saves.add(Path(pin.file))
            return Path(pin.file)
        back = _as_copy(pin, self._entry(pin))
        self._forget(pin)
        _delete_own_file(pin)
        output.restore_copy(back)
        return back

    def drop(self, entry: Entry) -> None:
        """Thrown away: the pin, and the copy kept for it. A pinned file of
        the user's own is not touched here."""
        pin = self._find(entry)
        if pin is not None:
            self._forget(pin)
            _delete_own_file(pin)

    def saved(self, entry: output.PinnedCopy, path: Path) -> None:
        """A pinned picture was saved: the file is what is pinned from now."""
        pin = self._find(entry)
        if pin is None:
            return
        file_pin = dataclasses.replace(pin, kind=store.FILE, file=str(path))
        if store.save_pins([file_pin if each.id == pin.id else each for each in store.load_pins()]):
            self._copies.pop(pin.id, None)
            _delete_own_file(pin)

    def _find(self, entry: Entry) -> store.Pin | None:
        for pin in store.load_pins():
            if isinstance(entry, Path):
                if pin.kind == store.FILE and Path(pin.file) == entry:
                    return pin
            elif entry.pin_id == pin.id:
                return pin
        return None

    def _forget(self, pin: store.Pin) -> None:
        store.save_pins([each for each in store.load_pins() if each.id != pin.id])
        self._copies.pop(pin.id, None)

    def _entry(self, pin: store.Pin) -> Entry | None:
        if pin.kind == store.FILE:
            path = Path(pin.file)
            return path if path.exists() else None
        stored = None if pin.kind == store.TEXT else store.pinned_dir() / pin.file
        if stored is not None and not stored.exists():
            return None
        if pin.id not in self._copies:
            kind = {store.IMAGE: "image", store.TEXT: "text", store.VIDEO: "file"}[pin.kind]
            self._copies[pin.id] = output.PinnedCopy(
                pin.id, kind, pin.taken_at, stored=stored, text=pin.text,
                window=pin.window, duration=pin.duration, size=(pin.width, pin.height),
            )
        return self._copies[pin.id]


def _users_file(entry: Entry) -> Path | None:
    """The file of the user's that `entry` is, if it is one. A copied
    recording's is a temporary file, gone by the next start."""
    if isinstance(entry, Path):
        return entry
    if entry.kind != "file" or takes.recording_temp_dir() in entry.value.parents:
        return None
    return entry.value


def _pin_of_file(entry: Entry, path: Path) -> store.Pin:
    return store.Pin(
        uuid.uuid4().hex, store.FILE, history.taken_at(entry).isoformat(), file=str(path)
    )


def _pin_of_copy(item: output.CopiedItem) -> store.Pin:
    """Write what `item` holds into the folder of pins."""
    pin = store.Pin(
        uuid.uuid4().hex, store.TEXT, item.copied_at.isoformat(),
        window=item.window, duration=item.duration,
    )
    if item.kind == "text":
        return dataclasses.replace(pin, text=item.value)
    folder = store.pinned_dir()
    # What was pinned may hold anything that was on screen.
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if item.kind == "file":
        name = pin.id + item.value.suffix
        _copy_whole(item.value, folder / name)
        return dataclasses.replace(pin, kind=store.VIDEO, file=name)
    name = f"{pin.id}.png"
    output.write_image(item.value, folder / name)
    os.chmod(folder / name, 0o600)
    return dataclasses.replace(
        pin, kind=store.IMAGE, file=name,
        width=item.value.width(), height=item.value.height(),
    )


def _copy_whole(source: Path, destination: Path) -> None:
    """So that the name never holds half a recording."""
    part = destination.with_name(destination.name + ".part")
    try:
        shutil.copyfile(source, part)
        os.chmod(part, 0o600)
        os.replace(part, destination)
    finally:
        part.unlink(missing_ok=True)


def _as_copy(pin: store.Pin, entry: Entry | None) -> output.CopiedItem:
    """`pin` as something copied, held in memory again. A recording goes back
    among the temporary files the clipboard's are in."""
    if entry is None:
        raise OSError(f"{pin.file} is not there")
    if pin.kind == store.VIDEO:
        folder = takes.recording_temp_dir() / "copied"
        folder.mkdir(parents=True, exist_ok=True)
        value = folder / pin.file
        shutil.copyfile(store.pinned_dir() / pin.file, value)
    else:
        value = entry.value
        if entry.kind == "image" and value.isNull():
            raise OSError(f"{pin.file} could not be read")
    return output.CopiedItem(
        entry.kind, value, pin.taken_at, window=pin.window, duration=pin.duration
    )


def _delete_own_file(pin: store.Pin) -> None:
    """The copy snipux made for the pin, never a file of the user's."""
    if pin.kind in (store.IMAGE, store.VIDEO):
        (store.pinned_dir() / pin.file).unlink(missing_ok=True)
