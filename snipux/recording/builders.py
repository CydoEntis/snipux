"""The registries a platform records with."""

from __future__ import annotations

from .gnome import GnomeScreencastBackend
from .gpu_screen_recorder import GpuScreenRecorderBackend
from .registry import RecorderRegistry
from .windows import WindowsRecorderBackend


def build_linux_registry() -> RecorderRegistry:
    """Linux recorders in preference order: Wayland tool, then GNOME."""
    registry = RecorderRegistry()
    registry.add(GpuScreenRecorderBackend())
    registry.add(GnomeScreencastBackend())
    return registry


def build_windows_registry() -> RecorderRegistry:
    """The real Windows `RecorderRegistry`.

    One backend today, mirroring `build_linux_registry()`'s shape.
    """
    registry = RecorderRegistry()
    registry.add(WindowsRecorderBackend())
    return registry
