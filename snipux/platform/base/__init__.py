"""The interface itself, one file per reason to ask the OS for something."""

from .capabilities import Capabilities
from .desktop import DesktopOperations
from .errors import UnimplementedPlatformError, UpdateError
from .install import InstallOperations
from .notification import CLICKED, ActionNotification
from .processes import ProcessOperations
from .windows import WindowOperations

__all__ = [
    "CLICKED",
    "ActionNotification",
    "Platform",
    "UnimplementedPlatformError",
    "UpdateError",
]


class Platform(
    DesktopOperations, InstallOperations, WindowOperations, ProcessOperations, Capabilities
):
    """What the app needs from the OS it's running on. See the package's
    own docstring for why these operations are the whole interface.
    """
