"""Is there a newer Snipux than this one, and can this build fetch it?

Two requests at most, both to GitHub and both public: one asking what the
newest release is, and -- only if the user then clicks Update -- one
downloading the file for this kind of build. (The app's other requests are
the daily count, `snipux.usage`, and the Pro key check, `snipux.pro`.)

What is downloaded gets run, silently, so it is checked first: the Releases
API publishes a SHA-256 for every file (`digest`), the check already has
it, and a download that does not hash to it is thrown away unwritten. A
release that publishes no digest for the file is not installed from here at
all -- see `Release.sha256`.

The check happens at most once a day, on the first launch after that day
turns over -- unless Settings has switched that off -- and otherwise when
someone picks it from the tray. It used to
happen only when asked, on the reasoning that a screenshot tool phoning
home unasked is one people stop trusting. That reasoning is about sending
something; this sends nothing but the request, and the alternative was a
tool that knew an update existed only if you thought to ask it. What is
still never automatic is *installing*: the daily check can only put a
sentence in the tray.

On the nightly channel (Settings, `update_channel`) the one GET asks for the
list of releases rather than the newest stable one, so pre-releases built
from `dev` are offered too -- see `channel.py`.

The whole check is one GET to the GitHub Releases API, which is public and
needs no token. `urllib` rather than anything new: CLAUDE.md's dependency
list is PySide6, jeepney and pytest, and one HTTPS request is not worth a
fourth.

Every failure returns rather than raises -- a network that is down, a
proxy that refuses, a rate limit, a JSON shape that changed. Not knowing
whether there is an update is a normal outcome of asking, not an error the
user did anything to cause.
"""

from .downloading import (
    Download,
    DownloadResult,
    download,
    new_download_dir,
    remove_old_downloads,
)
from .channel import CHANNELS, NIGHTLY, STABLE, should_offer
from .release import (
    LATEST_RELEASE_URL,
    RELEASES_PAGE_URL,
    RELEASES_URL,
    Release,
    UpdateCheck,
    fetch_latest_release,
    fetch_latest_version,
    fetch_newest_release,
)
from .request import OFFLINE
from .versions import is_newer, is_nightly, parse_version, shown
