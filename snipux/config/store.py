"""`config.json`: where it is, and reading and writing one key of it."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Collection

from .. import log, trial


def default_config_dir() -> Path:
    """Where `config.json` is for this user: the one seam everything that says
    `config_dir=None` goes through, and the one the tests and the marketing
    shots point somewhere else.
    """
    folder = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
    return _checked(folder / ("snipux-trial" if trial.is_on() else "snipux"))


def _checked(folder: Path) -> Path:
    """`folder`, or an error where only a temporary one will do: the tests and
    the tools that take pictures say so with `SNIPUX_THROWAWAY=1`, and have
    once written their own settings over somebody's."""
    if os.environ.get("SNIPUX_THROWAWAY") == "1":
        temporary = Path(tempfile.gettempdir()).resolve()
        if temporary not in folder.resolve().parents:
            raise RuntimeError(f"{folder} is somebody's own settings, not a throwaway folder")
    return folder


def config_path(config_dir: Path | None = None) -> Path:
    """Where the settings are remembered.

    `--setup` runs on every `install.sh`, so without somewhere to write the
    choice down a custom shortcut would survive exactly until the next
    reinstall stomped it back to the default.
    """
    if config_dir is None:
        config_dir = default_config_dir()
    return _checked(config_dir) / "config.json"


def read(config_dir: Path | None = None) -> dict:
    """The config document, or `{}` for any reason it can't be read.

    Every failure -- no file, unreadable file, malformed JSON, a document
    that isn't an object -- is `{}` rather than an exception. A corrupt
    config must not be able to break `--setup`, which `install.sh` runs on
    every install.
    """
    try:
        return _parsed_config(config_path(config_dir).read_text())
    except (OSError, ValueError):
        return {}


def _parsed_config(text: str) -> dict:
    """The document in `text`, or `{}` for one that is not an object.
    Raises `ValueError` for one that is not JSON."""
    document = json.loads(text)
    return document if isinstance(document, dict) else {}


def read_choice(
    key: str, choices: Collection[str], default: str, config_dir: Path | None = None
) -> str:
    """One key that names one of `choices`, or `default` where the document
    holds anything else -- a list or an object, in one edited by hand."""
    stored = read(config_dir).get(key)
    return stored if isinstance(stored, str) and stored in choices else default


def read_document(path: Path) -> dict:
    """Another JSON object snipux keeps beside `config.json`, or `{}`."""
    try:
        return _parsed_config(path.read_text())
    except (OSError, ValueError):
        return {}


def write_document(path: Path, document: dict) -> bool:
    """Replace such a file, as carefully as `write` replaces a key: one that
    is there and cannot be read is left alone, and one that is not JSON is
    set aside first. Readable by the user alone: these hold window titles and
    pinned words."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not _set_aside_if_unreadable(path):
            return False
        _replace(path, json.dumps(document, indent=2) + "\n", private=True)
    except OSError:
        return False
    return True


def write(key: str, value, config_dir: Path | None = None) -> bool:
    """Set one key. False (never an exception) if it can't be written -- a
    read-only config directory is the caller's to report, not a crash.

    Reads and rewrites the whole document rather than replacing it, so one
    setting is never dropped by writing another.
    """
    path = config_path(config_dir)
    document: dict = {}
    try:
        document = _parsed_config(path.read_text())
    except FileNotFoundError:
        pass
    except OSError as exc:
        # There is a file and it could not be read just now -- permissions,
        # a disk error, a network home that is away. Writing what is known
        # of it, which is nothing, would replace every setting with one.
        log.note(f"Note: {path} could not be read, so {key} was not saved: {exc}")
        return False
    except ValueError:
        # Not JSON, or not text at all: set aside below.
        pass
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not document and not _set_aside_if_unreadable(path):
            return False
        document[key] = value
        _replace(path, json.dumps(document, indent=2) + "\n")
    except OSError:
        return False
    return True


def _replace(path: Path, contents: str, *, private: bool = False) -> None:
    """Written beside the file and moved over it, so a process killed
    part-way leaves the old file rather than half of a new one -- which the
    next write would then have read as empty and replaced with a single key.
    """
    scratch = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        if private:
            # Before there is anything in it to read.
            scratch.touch(mode=0o600)
        scratch.write_text(contents)
        os.replace(scratch, path)
    finally:
        scratch.unlink(missing_ok=True)


def _set_aside_if_unreadable(path: Path) -> bool:
    """Keep a config file that exists but cannot be parsed, as
    `config.json.unreadable`, before it is written over. False when it
    could not be kept, and so must not be.

    `read` answers `{}` for such a file, so the next write of any
    one key -- the last region, on every snip -- used to replace all of it
    with that key alone: one stray comma from a hand edit and the shortcut,
    folders and tool settings were gone, with nothing left to recover them
    from.
    """
    try:
        # Bytes: a file saved in another encoding is unreadable too, and
        # decoding it to find that out raised from every setting saved.
        contents = path.read_bytes()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if not contents.strip():
        return True
    try:
        if isinstance(json.loads(contents.decode("utf-8")), dict):
            return True
    except ValueError:
        pass
    try:
        os.replace(path, path.with_name(path.name + ".unreadable"))
    except OSError:
        return False
    return True
