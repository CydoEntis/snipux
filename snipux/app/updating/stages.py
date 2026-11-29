"""Where an update has got to, and the words for it."""

from __future__ import annotations

import dataclasses
import enum

from snipux import __version__


class Offer(enum.Enum):
    """The one thing the update window has a button for, beside Close."""

    UPDATE = "Update now"
    RETRY = "Try again"
    CANCEL = "Cancel"
    PAGE = "Open Releases page"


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
    return Stage("Checking for updates…", working=True, notice="Checking for updates…")


def check_failed() -> Stage:
    said = "Could not check for updates. Try again when you are online."
    return Stage("Could not check for updates", "Try again when you are online.",
                 Offer.RETRY, notice=said)


def newest() -> Stage:
    said = f"Snipux {__version__} is the newest version."
    return Stage("Snipux is up to date", said, notice=said)


def available(version: str) -> Stage:
    return Stage(
        f"Snipux {version} is available",
        f"You have {__version__}. Snipux closes while it updates and opens "
        "again by itself.",
        Offer.UPDATE,
        notice=f"Snipux {version} is available -- pick Update in the tray "
               "menu to install it.",
    )


def available_by_hand(version: str, how: str) -> Stage:
    return Stage(f"Snipux {version} is available", how, Offer.PAGE,
                 notice=f"Snipux {version} is available. {how}")


def unverifiable(version: str) -> Stage:
    said = (f"Snipux {version} cannot be verified from here, so it was not "
            "downloaded. Install it from the Releases page.")
    return Stage("Could not update", said, Offer.PAGE, notice=said)


def downloading(version: str) -> Stage:
    return Stage(f"Downloading Snipux {version}…", "Starting the download…",
                 Offer.CANCEL, working=True,
                 notice=f"Downloading Snipux {version}…")


def download_failed() -> Stage:
    said = "Could not download the update. Try again when you are online."
    return Stage("Could not download the update", "Try again when you are online.",
                 Offer.RETRY, notice=said)


def not_the_published_file() -> Stage:
    said = ("The update that was downloaded is not the file Snipux published, "
            "so it was not installed. Try again, or install it from the "
            "Releases page.")
    return Stage("Could not update", said, Offer.RETRY, notice=said)


def waiting(version: str, busy: str) -> Stage:
    said = f"{busy} Snipux updates itself when you are done with it."
    return Stage(f"Snipux {version} is ready to install", said, Offer.UPDATE,
                 notice=said)


def installing(version: str) -> Stage:
    return Stage(f"Installing Snipux {version}…",
                 "Snipux closes now and opens again by itself.", working=True)


def handing_over() -> Stage:
    return dataclasses.replace(_closing(), notice="Updating Snipux…")


def restarting(version: str) -> Stage:
    return dataclasses.replace(
        _closing(), notice=f"Updated to Snipux {version}, restarting…"
    )


def _closing() -> Stage:
    return Stage("Restarting Snipux…", "It opens again by itself.", working=True)


def updated() -> Stage:
    return Stage("Snipux is updated", f"You now have {__version__}.")


def stopped(said: str, offer: Offer | None = None) -> Stage:
    """`said` is the platform's own sentence: it knows whether this was a
    full disk or a folder it may not write to, and what to do about it."""
    return Stage("Could not finish the update", said, offer, notice=said)


def kept_waiting(said: str) -> Stage:
    return Stage("Something in Snipux is still open", said, notice=said)


def needs_restart(said: str) -> Stage:
    return Stage("Restart Snipux to finish", said, notice=said)


def progress_text(received: int, total: int) -> str:
    megabytes = received / 1_000_000
    if not total:
        return f"{megabytes:.1f} MB"
    percent = min(100, received * 100 // total)
    return f"{percent}% — {megabytes:.1f} of {total / 1_000_000:.1f} MB"
