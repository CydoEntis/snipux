"""What is to be exported, as it is handed from one process to the other."""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject

from ....i18n import language
from ..base import Export
from ...trim import TrimState


@dataclass(frozen=True)
class Job:
    """`edit` is what every exporter takes by name: the marks, the crop and
    the views."""

    source: Path
    destination: Path
    state: TrimState
    format_id: str
    muted: bool = False
    quality: str = "balanced"
    edit: dict[str, Any] = field(default_factory=dict)
    language: str = field(default_factory=language)

    def packed(self) -> bytes:
        return pickle.dumps(self)

    @staticmethod
    def unpacked(data: bytes) -> Job:
        """Only of what this very program has just packed."""
        return pickle.loads(data)

    def exporter(self, parent: QObject | None = None) -> Export:
        # Here, not at the top: the window's process only packs these.
        if self.format_id == "gif":
            from ..gif import GifExporter

            return GifExporter(
                self.source, self.destination, self.state, parent=parent, **self.edit
            )
        from ..mp4 import Mp4Exporter

        return Mp4Exporter(
            self.source, self.destination, self.state, muted=self.muted, quality=self.quality,
            parent=parent, **self.edit
        )
