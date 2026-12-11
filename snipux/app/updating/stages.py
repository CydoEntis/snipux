"""Where an update has got to, and the words for it."""

from __future__ import annotations

import dataclasses
import enum

from snipux import __version__, updates
from snipux.i18n import tr


class Offer(enum.Enum):
    """The one thing the update window has a button for, beside Close."""

    UPDATE = "Update now"
    RETRY = "Try again"
    CANCEL = "Cancel"
    PAGE = "Open Releases page"

    def label(self) -> str:
        """What its button says. The value stays English: it names the
        offer, and the words are only for showing."""
        return {
            Offer.UPDATE: tr("Update now"),
            Offer.RETRY: tr("Try again"),
            Offer.CANCEL: tr("Cancel"),
            Offer.PAGE: tr("Open Releases page"),
        }[self]


@dataclasses.dataclass(frozen=True)
class Stage:
    heading: str
    detail: str = ""
    offer: Offer | None = None
    # Whether something is under way: a bar is shown, and how far along it
    # is arrives separately.
    working: bool = False
    # What the tray says instead when the window is not open.
    notice: str = ""


def checking() -> Stage:
    said = tr("Checking for updates…")
    return Stage(said, working=True, notice=said)


def check_failed(why: str = "") -> Stage:
    return _failed(tr("Could not check for updates"), why)


def _failed(heading: str, why: str) -> Stage:
    why = why or updates.OFFLINE
    return Stage(heading, why, Offer.RETRY, notice=f"{heading}. {why}")


def newest() -> Stage:
    said = tr("Snipux {version} is the newest version.", version=__version__)
    return Stage(tr("Snipux is up to date"), said, notice=said)


def available(version: str) -> Stage:
    return Stage(
        tr("Snipux {version} is available", version=version),
        tr(
            "You have {version}. Snipux closes while it updates and opens "
            "again by itself.",
            version=__version__,
        ),
        Offer.UPDATE,
        notice=tr(
            "Snipux {version} is available -- pick Update in the tray "
            "menu to install it.",
            version=version,
        ),
    )


def available_by_hand(version: str, how: str) -> Stage:
    heading = tr("Snipux {version} is available", version=version)
    return Stage(heading, how, Offer.PAGE, notice=f"{heading}. {how}")


def unverifiable(version: str) -> Stage:
    said = tr(
        "Snipux {version} cannot be verified from here, so it was not "
        "downloaded. Install it from the Releases page.",
        version=version,
    )
    return Stage(tr("Could not update"), said, Offer.PAGE, notice=said)


def downloading(version: str) -> Stage:
    heading = tr("Downloading Snipux {version}…", version=version)
    return Stage(heading, tr("Starting the download…"),
                 Offer.CANCEL, working=True, notice=heading)


def upgrading(version: str) -> Stage:
    heading = tr("Updating to Snipux {version}…", version=version)
    return Stage(heading, tr("This can take a minute. Snipux opens again by "
                             "itself when it is done."), working=True, notice=heading)


def upgrade_failed(why: str, command: str) -> Stage:
    """`why` is what pip said; `command` what to run in a terminal instead."""
    said = tr("Nothing was changed. {why}", why=why)
    by_hand = tr("To update by hand, run: {command}", command=command)
    return Stage(tr("Could not update"), f"{said}\n\n{by_hand}", Offer.RETRY,
                 notice=f"{said} {by_hand}")


def nothing_newer(version: str) -> Stage:
    said = tr("Snipux {version} is not ready to install yet. Try again in a few "
              "minutes.", version=version)
    return Stage(tr("Could not update"), said, Offer.RETRY, notice=said)


def download_failed(why: str = "") -> Stage:
    return _failed(tr("Could not download the update"), why)


def not_the_published_file() -> Stage:
    said = tr("The update that was downloaded is not the file Snipux published, "
              "so it was not installed. Try again, or install it from the "
              "Releases page.")
    return Stage(tr("Could not update"), said, Offer.RETRY, notice=said)


def waiting(version: str, busy: str) -> Stage:
    said = f"{busy} " + tr("Snipux updates itself when you are done with it.")
    return Stage(tr("Snipux {version} is ready to install", version=version), said,
                 Offer.UPDATE, notice=said)


def installing(version: str) -> Stage:
    return Stage(tr("Installing Snipux {version}…", version=version),
                 tr("Snipux closes now and opens again by itself."), working=True)


def handing_over() -> Stage:
    return dataclasses.replace(_closing(), notice=tr("Updating Snipux…"))


def restarting(version: str) -> Stage:
    return dataclasses.replace(
        _closing(), notice=tr("Updated to Snipux {version}, restarting…", version=version)
    )


def _closing() -> Stage:
    return Stage(tr("Restarting Snipux…"), tr("It opens again by itself."), working=True)


def updated() -> Stage:
    return Stage(tr("Snipux is updated"), tr("You now have {version}.", version=__version__))


def stopped(said: str, offer: Offer | None = None) -> Stage:
    """`said` is the platform's own sentence: it knows whether this was a
    full disk or a folder it may not write to, and what to do about it."""
    return Stage(tr("Could not finish the update"), said, offer, notice=said)


def kept_waiting(said: str) -> Stage:
    return Stage(tr("Something in Snipux is still open"), said, notice=said)


def needs_restart(said: str) -> Stage:
    return Stage(tr("Restart Snipux to finish"), said, notice=said)


def progress_text(received: int, total: int) -> str:
    megabytes = received / 1_000_000
    if not total:
        return tr("{size} MB", size=f"{megabytes:.1f}")
    percent = min(100, received * 100 // total)
    return tr(
        "{percent}% — {received} of {total} MB",
        percent=percent, received=f"{megabytes:.1f}", total=f"{total / 1_000_000:.1f}",
    )
