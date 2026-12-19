"""Counting the people who use Snipux: one GET a day to snipux.com.

The request is the whole message. It names this version, the OS
(`windows` or `linux`), the update channel and how this copy was installed
(`platform.current.build_kind()`), and nothing else: no ID, no file name,
nothing about the person or what they captured. With no ID in it, the
server can count requests a day, not follow anyone from one day to the
next.

At most once a calendar day, and only while Settings leaves "Count me as
a user" on. `app/daily_count.py` decides when; this package only builds
the address and sends it, off the UI thread, through the same `open_url`
the update check uses so certificates work the same way. Every failure
returns quietly: a count that did not arrive is not the user's problem.
"""

from .ping import PING_URL, UsagePing, ping_url, send_ping, this_ping_url
