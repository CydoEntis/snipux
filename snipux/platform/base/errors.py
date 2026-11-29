"""What goes wrong at the seam."""

from __future__ import annotations


class UpdateError(Exception):
    """`Platform.install_update` could not install the update, and nothing
    was changed. The message is a sentence for the user: what happened and
    what to do instead.
    """


class UnimplementedPlatformError(NotImplementedError):
    """Raised by a stub platform implementation (`windows.py`/`darwin.py`
    today) for an operation that platform doesn't support yet. Names both
    the platform and the operation, rather than a bare
    `NotImplementedError` that gives no clue which operation
    was actually called.
    """

    def __init__(self, platform_name: str, operation: str):
        self.platform_name = platform_name
        self.operation = operation
        super().__init__(f"{operation} is not implemented on {platform_name} yet")
