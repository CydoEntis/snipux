"""Feedback: the feedback page on snipux.com, filled in and opened in the
user's browser.

Snipux sends nothing itself. A report is put together here as the page's
address, with everything in its fragment, and handed to the browser, where
the user reads all of it and decides whether to send it. The request is
made by the browser, with the user watching, never by snipux.

`form.py` builds the address, `about.py` says what this computer is, and
`opening.py` asks, opens the browser, and falls back to the clipboard.
The GitHub issue forms in `.github/ISSUE_TEMPLATE/` stay: the page links
to them for anyone who would rather post there.
"""
