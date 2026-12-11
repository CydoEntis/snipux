"""What a screenshot is saved as, and for a JPEG how good."""

from __future__ import annotations

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit


class FileTypeRows:
    """Two rows at the foot of the saving card. Quality shows only for JPEG,
    and the filename preview takes the extension."""

    def __init__(self, page, saving: kit.SavingBlock):
        self._page = page
        self._saving = saving
        chosen = setup_desktop.load_screenshot_format(page.config_dir)
        self.format = kit.Segmented(tokens.FORMATS, chosen, tr("Format"))
        self.format_row = kit.SettingRow(tr("Format"), _note(chosen), self.format)
        self.quality = kit.Slider(
            *tokens.QUALITY_RANGE,
            setup_desktop.load_jpeg_quality(page.config_dir),
            tr("JPEG quality"),
            suffix="",
        )
        self.quality_row = kit.SettingRow(
            tr("JPEG quality"), tr("Higher looks better and makes bigger files."), self.quality
        )
        saving.add(self.format_row)
        saving.add(self.quality_row)
        self.quality_row.setVisible(chosen == "jpg")
        self.format.changed.connect(self._format_chosen)
        self.quality.changed.connect(lambda value: page.save_later("jpeg_quality", value))

    def _format_chosen(self, chosen: str) -> None:
        self.format_row.set_description(_note(chosen))
        self.quality_row.setVisible(chosen == "jpg")
        self._saving.set_extension(chosen)
        self._page.save("screenshot_format", chosen)


def _note(chosen: str) -> str:
    if chosen == "jpg":
        return tr("Smaller files. Fine detail softens, and transparent areas turn white.")
    return tr("Every pixel kept exactly. The clipboard is always PNG.")
