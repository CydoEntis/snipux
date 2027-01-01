"""Which updates are offered: stable releases, or the nightly builds too."""

from __future__ import annotations

from .... import setup_desktop
from ....design import tokens
from ....i18n import tr
from ... import kit
from ...page import Page


def channel_row(page: Page) -> kit.SettingRow:
    stable, nightly = tokens.UPDATE_CHANNELS
    page.update_channel = kit.Segmented(
        [(stable, tr("Stable")), (nightly, tr("Nightly"))],
        setup_desktop.load_update_channel(page.config_dir),
        tr("Which versions"),
    )
    page.bind(page.update_channel, "update_channel")
    return kit.SettingRow(
        tr("Which versions"),
        tr("Nightly builds are untested previews of the next version."),
        page.update_channel,
    )
