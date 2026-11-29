"""Writing a `.lnk`, through COM's `IShellLinkW`/`IPersistFile` -- the actual
mechanism behind every Windows shortcut.
"""

from __future__ import annotations

import ctypes
from pathlib import Path

from .com import GUID, com_call, guid

# CLSID_ShellLink and the two interfaces `create_shortcut` queries for
# (shobjidl_core.h/objidl.h) -- COM identifies classes and interfaces by
# GUID, not name, and ctypes has no registry of either.
_CLSID_SHELL_LINK = "{00021401-0000-0000-C000-000000000046}"

_IID_ISHELLLINKW = "{000214F9-0000-0000-C000-000000000046}"

_IID_IPERSISTFILE = "{0000010B-0000-0000-C000-000000000046}"

_CLSCTX_INPROC_SERVER = 0x1

# The taskbar groups windows, and picks their icon, by AppUserModelID. With
# none set it uses the executable's -- pythonw.exe's, the Python logo -- so
# the process and its shortcuts all carry this one. Changing it splits
# existing pinned shortcuts from the running app until `--setup` reruns.
APP_USER_MODEL_ID = "CydoEntis.Snipux"

_IID_IPROPERTYSTORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"

# PKEY_AppUserModel_ID (propkey.h): the shortcut's copy of the ID above.
_PKEY_APP_USER_MODEL_ID = ("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}", 5)

_VT_LPWSTR = 31

# IShellLinkW/IPersistFile vtable slot indices -- the offsets `com_call`
# below reads a function pointer out of, in the order shobjidl_core.h and
# objidl.h declare them. Every COM interface is-a IUnknown, so slot 0 is
# always QueryInterface and slot 2 is always Release, on both interfaces;
# the rest are IShellLinkW's or IPersistFile's own methods, and only the
# handful this module actually calls are named here -- there is no
# vtable/interface concept in ctypes to read the rest from, so an unused
# slot has no reason to be enumerated.
_QUERY_INTERFACE = 0

_RELEASE = 2

_ISHELLLINKW_SET_DESCRIPTION = 7

_ISHELLLINKW_SET_ARGUMENTS = 11

_ISHELLLINKW_SET_ICON_LOCATION = 17

_ISHELLLINKW_SET_PATH = 20

_IPERSISTFILE_SAVE = 6

_IPROPERTYSTORE_SET_VALUE = 6

_IPROPERTYSTORE_COMMIT = 7


class PropertyKey(ctypes.Structure):
    """`PROPERTYKEY` (wtypes.h)."""

    _fields_ = [("fmtid", GUID), ("pid", ctypes.c_uint32)]


class PropVariant(ctypes.Structure):
    """Just enough of `PROPVARIANT` (propidl.h) to carry one string: the
    16-bit type tag, three reserved words, then the value. The trailing
    pointer pads it to the real 16/24-byte size, which `SetValue` copies.
    """

    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("reserved1", ctypes.c_uint16),
        ("reserved2", ctypes.c_uint16),
        ("reserved3", ctypes.c_uint16),
        ("pwszVal", ctypes.c_wchar_p),
        ("padding", ctypes.c_void_p),
    ]


def set_shortcut_app_id(shell_link: ctypes.c_void_p, app_id: str) -> bool:
    """Stamp `app_id` on a shortcut being built, so the taskbar treats it
    and the running process as one app. False, never an exception, if the
    shell refuses: the shortcut still works, it just groups separately.
    """
    query_interface = com_call(
        shell_link, _QUERY_INTERFACE, ctypes.c_long,
        ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
    )
    store = ctypes.c_void_p()
    if query_interface(shell_link, ctypes.byref(guid(_IID_IPROPERTYSTORE)), ctypes.byref(store)) != 0 or not store:
        return False
    try:
        fmtid, pid = _PKEY_APP_USER_MODEL_ID
        key = PropertyKey(guid(fmtid), pid)
        value = PropVariant(vt=_VT_LPWSTR, pwszVal=app_id)
        set_value = com_call(
            store, _IPROPERTYSTORE_SET_VALUE, ctypes.c_long,
            ctypes.POINTER(PropertyKey), ctypes.POINTER(PropVariant),
        )
        if set_value(store, ctypes.byref(key), ctypes.byref(value)) != 0:
            return False
        return com_call(store, _IPROPERTYSTORE_COMMIT, ctypes.c_long)(store) == 0
    finally:
        com_call(store, _RELEASE, ctypes.c_ulong)(store)


def _new_shell_link(ole32) -> ctypes.c_void_p | None:
    shell_link = ctypes.c_void_p()
    hresult = ole32.CoCreateInstance(
        ctypes.byref(guid(_CLSID_SHELL_LINK)),
        None,
        _CLSCTX_INPROC_SERVER,
        ctypes.byref(guid(_IID_ISHELLLINKW)),
        ctypes.byref(shell_link),
    )
    if hresult != 0 or not shell_link:
        return None
    return shell_link


def _fill_in(
    shell_link: ctypes.c_void_p,
    target: Path,
    icon_path: Path | None,
    description: str,
    arguments: str,
) -> bool:
    """Say what the shortcut launches, and as what. False if the shell
    refuses what it cannot work without."""
    set_path = com_call(shell_link, _ISHELLLINKW_SET_PATH, ctypes.c_long, ctypes.c_wchar_p)
    if set_path(shell_link, str(target)) != 0:
        return False

    if description:
        set_description = com_call(
            shell_link, _ISHELLLINKW_SET_DESCRIPTION, ctypes.c_long, ctypes.c_wchar_p
        )
        set_description(shell_link, description)
    if arguments:
        set_arguments = com_call(
            shell_link, _ISHELLLINKW_SET_ARGUMENTS, ctypes.c_long, ctypes.c_wchar_p
        )
        if set_arguments(shell_link, arguments) != 0:
            return False
    if icon_path is not None:
        set_icon = com_call(
            shell_link, _ISHELLLINKW_SET_ICON_LOCATION, ctypes.c_long, ctypes.c_wchar_p, ctypes.c_int
        )
        set_icon(shell_link, str(icon_path), 0)
    return True


def _save(shell_link: ctypes.c_void_p, lnk_path: Path) -> bool:
    query_interface = com_call(
        shell_link,
        _QUERY_INTERFACE,
        ctypes.c_long,
        ctypes.POINTER(GUID),
        ctypes.POINTER(ctypes.c_void_p),
    )
    persist_file = ctypes.c_void_p()
    hresult = query_interface(
        shell_link, ctypes.byref(guid(_IID_IPERSISTFILE)), ctypes.byref(persist_file)
    )
    if hresult != 0 or not persist_file:
        return False
    try:
        save = com_call(
            persist_file, _IPERSISTFILE_SAVE, ctypes.c_long, ctypes.c_wchar_p, ctypes.c_int
        )
        return save(persist_file, str(lnk_path), 1) == 0
    finally:
        com_call(persist_file, _RELEASE, ctypes.c_ulong)(persist_file)


def create_shortcut(
    lnk_path: Path,
    target: Path,
    *,
    icon_path: Path | None = None,
    description: str = "",
    arguments: str = "",
    app_id: str = APP_USER_MODEL_ID,
) -> bool:
    """Write a Windows `.lnk` shortcut at `lnk_path` that launches `target`
    with `arguments` (none, for Snipux itself; an editor flag for the two
    editors' shortcuts) -- via COM's
    `IShellLinkW`/`IPersistFile`, the actual mechanism behind every Windows
    shortcut: a `.lnk` is a serialised COM object, not a text file the way
    Linux's `.desktop` is. Reached through bare `ctypes` rather than
    `pywin32`/`comtypes`: CLAUDE.md already rules out a fourth runtime
    dependency for a screenshot tool, and this needs three method calls on
    one COM object, not a general-purpose COM binding.

    Never raises. Every failure -- `CoCreateInstance` refusing the class,
    `QueryInterface` refusing `IPersistFile`, `Save` itself failing (e.g. a
    read-only Start Menu folder) -- is a plain `False`, exactly like a
    setup_desktop.py step that can't run; the caller (`write_shortcut`)
    is what turns that into a reported note rather than a crash.
    """
    ole32 = ctypes.windll.ole32
    ole32.CoInitialize(None)
    try:
        shell_link = _new_shell_link(ole32)
        if shell_link is None:
            return False
        try:
            if not _fill_in(shell_link, target, icon_path, description, arguments):
                return False
            set_shortcut_app_id(shell_link, app_id)
            return _save(shell_link, lnk_path)
        finally:
            com_call(shell_link, _RELEASE, ctypes.c_ulong)(shell_link)
    finally:
        ole32.CoUninitialize()
