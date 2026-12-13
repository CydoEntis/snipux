"""The monitors in the order ffmpeg's `ddagrab` numbers them.

`ddagrab=output_idx=N` is `IDXGIAdapter::EnumOutputs(N)` on the adapter of
the D3D11 device it creates for itself, with no adapter named -- which
`D3D11CreateDevice` takes to be the first one `IDXGIFactory1::EnumAdapters`
lists (vsrc_ddagrab.c, `init_dxgi_dda`). So the same walk, here, says which
N is which monitor: by `DesktopCoordinates`, in physical pixels.

Monitors on a second graphics card are not on that list, and cannot be
recorded this way; the Qt recorder still can.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass

from .com import com_call, guid

_IID_IDXGI_FACTORY1 = "{770aae78-f26f-4dba-a829-253c83d1b387}"
# Vtable slots: IUnknown is 0-2 and IDXGIObject 3-6 for all three.
_FACTORY_ENUM_ADAPTERS = 7
_ADAPTER_ENUM_OUTPUTS = 7
_OUTPUT_GET_DESC = 7
_RELEASE = 2


@dataclass(frozen=True)
class Output:
    """One monitor, in physical virtual-desktop pixels."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def size(self) -> tuple[int, int]:
        return self.right - self.left, self.bottom - self.top


class _Rect(ctypes.Structure):
    _fields_ = [(name, ctypes.c_long) for name in ("left", "top", "right", "bottom")]


class _OutputDesc(ctypes.Structure):
    _fields_ = [
        ("device_name", ctypes.c_wchar * 32),
        ("desktop", _Rect),
        ("attached", ctypes.c_int),
        ("rotation", ctypes.c_int),
        ("monitor", ctypes.c_void_p),
    ]


def outputs() -> list[Output]:
    """Every output of the first adapter, in `EnumOutputs` order; [] where
    DXGI cannot be asked."""
    try:
        dxgi = ctypes.windll.dxgi
    except (AttributeError, OSError):
        return []
    factory = ctypes.c_void_p()
    iid = guid(_IID_IDXGI_FACTORY1)
    if dxgi.CreateDXGIFactory1(ctypes.byref(iid), ctypes.byref(factory)) != 0:
        return []
    try:
        adapter = ctypes.c_void_p()
        enum_adapters = com_call(
            factory, _FACTORY_ENUM_ADAPTERS, ctypes.c_long, ctypes.c_uint, ctypes.c_void_p
        )
        if enum_adapters(factory, 0, ctypes.byref(adapter)) != 0:
            return []
        try:
            return _adapter_outputs(adapter)
        finally:
            _release(adapter)
    finally:
        _release(factory)


def _adapter_outputs(adapter: ctypes.c_void_p) -> list[Output]:
    enum_outputs = com_call(
        adapter, _ADAPTER_ENUM_OUTPUTS, ctypes.c_long, ctypes.c_uint, ctypes.c_void_p
    )
    found: list[Output] = []
    while True:
        output = ctypes.c_void_p()
        if enum_outputs(adapter, len(found), ctypes.byref(output)) != 0:
            return found
        try:
            found.append(_described(output))
        finally:
            _release(output)


def _described(output: ctypes.c_void_p) -> Output:
    desc = _OutputDesc()
    get_desc = com_call(output, _OUTPUT_GET_DESC, ctypes.c_long, ctypes.c_void_p)
    if get_desc(output, ctypes.byref(desc)) != 0:
        # Still counted, so the indices after it stay right.
        return Output(0, 0, 0, 0)
    rect = desc.desktop
    return Output(rect.left, rect.top, rect.right, rect.bottom)


def _release(interface: ctypes.c_void_p) -> None:
    if interface:
        com_call(interface, _RELEASE, ctypes.c_ulong)(interface)
