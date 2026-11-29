"""Just enough COM to write a shortcut, through bare `ctypes`.

COM identifies classes and interfaces by GUID, and calls methods by their
slot in a vtable; ctypes has no notion of either.
"""

from __future__ import annotations

import ctypes


class GUID(ctypes.Structure):
    """The Win32 `GUID` struct (guiddef.h) -- ctypes has no symbolic
    version of this one either, same as every other struct hand-rolled in
    this package and the capture backends. Used only to address the two COM classes/
    interfaces `create_shortcut` needs (`CLSID_ShellLink`,
    `IID_IShellLinkW`, `IID_IPersistFile`); nothing here parses an
    arbitrary GUID at runtime.
    """

    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_uint8 * 8),
    ]


def guid(literal: str) -> GUID:
    """`"{00021401-0000-0000-C000-000000000046}"` -> the `GUID` struct
    `CoCreateInstance`/`QueryInterface` want. Only ever called on this
    package's own literals, which is why this doesn't validate its input -- a
    malformed one is a bug here, not something to handle politely.
    """
    hexed = literal.strip("{}").replace("-", "")
    data4 = (ctypes.c_uint8 * 8)(*bytes.fromhex(hexed[16:32]))
    return GUID(int(hexed[0:8], 16), int(hexed[8:12], 16), int(hexed[12:16], 16), data4)


def com_call(interface: ctypes.c_void_p, index: int, restype, *argtypes):
    """Read the `index`th function pointer out of `interface`'s vtable and
    wrap it as a callable -- ctypes can call a COM method (it's just
    another native function, stdcall on x86 and the one true convention on
    x64, exactly what `WINFUNCTYPE` builds) but has no notion of interfaces
    or virtual dispatch to do it *through*, so this is that dispatch done
    by hand: `interface` -> its vtable pointer (the struct's first field,
    per COM's memory layout) -> the `index`th entry in that vtable.

    The returned callable still takes `interface` itself as its first
    argument (`argtypes` here never includes it) -- the same "self" every
    one of these methods implicitly takes in C++, made explicit because
    ctypes has no bound-method concept for a raw function pointer either.
    """
    vtable = ctypes.cast(interface, ctypes.POINTER(ctypes.c_void_p))[0]
    function_ptr = ctypes.cast(vtable, ctypes.POINTER(ctypes.c_void_p))[index]
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(function_ptr)
