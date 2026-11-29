"""The per-user registrations that offer Snipux under "Open with"."""

from __future__ import annotations

import ctypes
from pathlib import Path

from snipux import log
from snipux.design import tokens

try:
    import winreg
except ImportError:
    # Not Windows. Nothing reaches the registry there, and the tests put a
    # fake in its place on every OS.
    winreg = None

# The editor, as the Start Menu lists it.
EDITOR_NAME = "Snipux Editor"

# What puts it under "Open with": a ProgID, the flag its command passes, and
# the suffixes it opens. Two, from when there were two editors, and kept
# under those names: a user who made Snipux the default for a type has that
# stored against the ProgID, and renaming it would quietly undo the choice.
_PROGIDS = (
    ("Snipux.ImageEditor", "--image-editor", tokens.EDITOR_IMAGE_SUFFIXES),
    ("Snipux.VideoEditor", "--video-editor", tokens.EDITOR_RECORDING_SUFFIXES),
)

_CLASSES_KEY = r"Software\Classes"

# Both names a launcher can have: pip's GUI stub, and the frozen build.
# `--remove` clears both, since it cannot know which one --setup saw.
_LAUNCHER_NAMES = ("snipuxw.exe", "snipux.exe")


def open_with_values(exec_path: Path, icon_path: Path | None) -> list[tuple[str, str, str]]:
    r"""Every `(key, value name, data)` `--setup` writes under HKCU so
    Explorer offers Snipux in "Open with" for images and recordings.

    Per user, under `HKCU\Software\Classes`, so no elevation is needed.
    A ProgID for images and one for recordings, named in each suffix's `OpenWithProgids`, is how an
    app joins the list without becoming the default: since Windows 8 the
    default is the user's own `UserChoice`, which nothing may write.
    `Applications\<launcher>` gives the entry its name -- pip's stub would
    otherwise read as "snipuxw".
    """
    app_key = rf"{_CLASSES_KEY}\Applications\{exec_path.name}"
    values = [
        (app_key, "FriendlyAppName", "Snipux"),
        (rf"{app_key}\shell\open\command", "", f'"{exec_path}" "%1"'),
    ]
    for progid, flag, suffixes in _PROGIDS:
        progid_key = rf"{_CLASSES_KEY}\{progid}"
        values.append((progid_key, "", EDITOR_NAME))
        if icon_path is not None:
            values.append((rf"{progid_key}\DefaultIcon", "", str(icon_path)))
        values.append((rf"{progid_key}\shell\open\command", "", f'"{exec_path}" {flag} "%1"'))
        for suffix in suffixes:
            values.append((rf"{app_key}\SupportedTypes", suffix, ""))
            values.append((rf"{_CLASSES_KEY}\{suffix}\OpenWithProgids", progid, ""))
    return values


def _owned_keys(exec_name: str) -> list[str]:
    """The keys `open_with_values` creates that are Snipux's alone, deepest
    first, the order `DeleteKey` -- which refuses a key with subkeys --
    needs them in. The suffix keys are shared with every other app and are
    never deleted; only Snipux's value under each one is.
    """
    app_key = rf"{_CLASSES_KEY}\Applications\{exec_name}"
    keys = [
        rf"{app_key}\shell\open\command",
        rf"{app_key}\shell\open",
        rf"{app_key}\shell",
        rf"{app_key}\SupportedTypes",
        app_key,
    ]
    for progid, _flag, _suffixes in _PROGIDS:
        progid_key = rf"{_CLASSES_KEY}\{progid}"
        keys += [
            rf"{progid_key}\shell\open\command",
            rf"{progid_key}\shell\open",
            rf"{progid_key}\shell",
            rf"{progid_key}\DefaultIcon",
            progid_key,
        ]
    return keys


def announce_association_change() -> None:
    """Tell Explorer the associations changed, so "Open with" shows the
    change now rather than after the next sign-in."""
    _SHCNE_ASSOCCHANGED = 0x08000000
    ctypes.windll.shell32.SHChangeNotify(_SHCNE_ASSOCCHANGED, 0, None, None)


def register_open_with(exec_path: Path, icon_path: Path | None) -> bool:
    try:
        for key, name, data in open_with_values(exec_path, icon_path):
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE) as handle:
                winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, data)
    except OSError as exc:
        log.note(f"Note: could not add Snipux to Open with: {exc}")
        return False
    announce_association_change()
    print("Added Snipux to Open with for images and recordings")
    return True


def _delete_if_empty(key: str) -> bool:
    """Delete `key` when it holds no values and no subkeys -- left behind
    once Snipux's value is gone. An empty key is no app's data, whoever
    created it, so this can never take another app's association with it.
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            subkeys, values, _modified = winreg.QueryInfoKey(handle)
        if subkeys == 0 and values == 0:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        return True
    except OSError as exc:
        log.note(f"Note: could not tidy up HKCU\\{key}: {exc}")
        return False
    return True


def _release_suffix(progid: str, suffix: str) -> bool:
    """Take `progid` out of the apps offered for `suffix`."""
    ok = True
    key = rf"{_CLASSES_KEY}\{suffix}\OpenWithProgids"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as handle:
            winreg.DeleteValue(handle, progid)
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.note(f"Note: could not remove Snipux from Open with for {suffix}: {exc}")
        ok = False
    ok = _delete_if_empty(key) and ok
    return _delete_if_empty(rf"{_CLASSES_KEY}\{suffix}") and ok


def _delete_key(key: str) -> bool:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        pass
    except OSError as exc:
        log.note(f"Note: could not remove HKCU\\{key}: {exc}")
        return False
    return True


def unregister_open_with() -> bool:
    """The counterpart to `register_open_with()`. Whatever is already gone
    is skipped; any other failure is a note, and the rest still runs."""
    ok = True
    for progid, _flag, suffixes in _PROGIDS:
        for suffix in suffixes:
            ok = _release_suffix(progid, suffix) and ok
    for exec_name in _LAUNCHER_NAMES:
        for key in _owned_keys(exec_name):
            ok = _delete_key(key) and ok
    announce_association_change()
    print("Removed Snipux from Open with")
    return ok
