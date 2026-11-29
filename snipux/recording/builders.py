"""The registries a platform records with."""

from __future__ import annotations

from .registry import RecorderRegistry

# Each platform's recorders are imported by its own builder: the other's are
# never used, and QtMultimedia comes with some of them.


def build_linux_registry() -> RecorderRegistry:
    """Linux recorders in preference order: Wayland tool, then GNOME."""
    from .gnome import GnomeScreencastBackend
    from .gpu_screen_recorder import GpuScreenRecorderBackend

    registry = RecorderRegistry()
    registry.add(GpuScreenRecorderBackend())
    registry.add(GnomeScreencastBackend())
    return registry


def build_windows_registry() -> RecorderRegistry:
    """The real Windows `RecorderRegistry`.

    One backend today, mirroring `build_linux_registry()`'s shape.
    """
    from .windows import WindowsRecorderBackend

    registry = RecorderRegistry()
    registry.add(WindowsRecorderBackend())
    return registry
