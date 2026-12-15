"""Which updates are offered, stable releases or the nightly builds too, and
a check for one now."""

from __future__ import annotations

from .... import __version__, setup_desktop, updates
from ....design import tokens
from ....i18n import tr
from ... import kit
from ...page import Page


def channel_row(page: Page) -> kit.SettingRow:
    stable, nightly = tokens.UPDATE_CHANNELS
    page.update_channel = kit.Segmented(
        [(stable, tr("Stable")), (nightly, tr("Nightly"))],
        setup_desktop.load_update_channel(page.config_dir),
        tr("Updates"),
    )
    page.bind(page.update_channel, "update_channel")
    return kit.SettingRow(
        tr("Updates"),
        tr("Nightly builds are untested previews of the next version."),
        page.update_channel,
    )


def check_row(page: Page) -> kit.SettingRow:
    """Hidden by the window when nothing is there to do the check."""
    button = kit.Button(tr("Check now"))
    button.clicked.connect(page.update_requested)
    return kit.SettingRow(
        tr("Check for updates"),
        tr("You have {version}.", version=updates.shown(__version__)),
        button,
    )
