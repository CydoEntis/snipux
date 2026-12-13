"""Feedback: a GitHub issue form, prefilled and opened in the user's browser.

Snipux sends nothing itself. A report is put together here as a new-issue
URL and handed to the browser, where the user reads all of it and decides
whether to post it. That keeps the "no telemetry" promise in
PLATFORM-CAPABILITIES.md true: the request is made by the browser, with the
user watching, never by snipux.

The forms live in `.github/ISSUE_TEMPLATE/`; `form.py` fills their fields in
by id, `about.py` says what this computer is, and `opening.py` asks, opens
the browser, and falls back to the clipboard.
"""
