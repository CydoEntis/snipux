"""The portable `snipux.exe` installs itself as a folder build, once.

The portable download is a PyInstaller single-file build: its bootloader
unpacks every library it carries into `%TEMP%\\_MEI*` before Python starts,
on every launch, and nothing PyInstaller offers keeps that folder between
runs. Copying the single file to `%LOCALAPPDATA%\\snipux` (what
`windows._ensure_stable_copy()` did on its own until now) made the path
stable and left the cost where it was: every login and every launch from
the Start Menu unpacked the lot again.

So the single file also carries the *folder* build's exe -- the same one
the installer ships, a few megabytes, as plain data at `FOLDER_EXE` -- and
the first run turns what the bootloader has just unpacked into a folder
build:

    <install dir>\\snipux.exe     the bundled folder-build exe
    <install dir>\\_internal\\    a copy of this run's unpacked libraries

That is the layout, and the folder, the installer uses. The shortcuts
already name `<install dir>\\snipux.exe`, so they never move, and the
installer run later over a portable install upgrades it like any other.
Every launch of the single file then ends by starting that exe with the
same arguments; launches of the folder build itself unpack nothing.

Three rules keep it from making anything worse than the single-file copy
it replaces:

- **Nothing half-written is ever startable.** The new build is assembled
  in a staging folder beside the old one, started once there to prove it
  runs, and only then moved in -- the exe last, so a folder holding
  `snipux.exe` always holds the libraries that go with it.
- **The installer's install is the installer's.** A folder with its
  uninstaller in it is left exactly as it is.
- **Every failure falls back.** `hand_off()` answers None, with the reason
  in snipux.log, and the launch carries on inside the single-file process
  the way it always has.

`build.py` is which build this process is, `install.py` puts one in place,
and `launch.py` is an ordinary run of the download. Updating from the tray
is that same install: `update.py` is the running version's half of it and
`finish.py` the downloaded one's.

Standard library only, and nothing here reads the environment or decides
where the install lives: `windows/` passes that in.
"""

from .build import FOLDER_EXE, is_folder_build, is_this_process, owned_by_installer
from .finish import finish_update, is_update
from .install import confirm, remove_libraries
from .launch import hand_off
from .update import (
    ASSET_NAME,
    can_update,
    is_portable_install,
    manual_hint,
    start_update,
)

__all__ = [
    "ASSET_NAME",
    "FOLDER_EXE",
    "can_update",
    "confirm",
    "finish_update",
    "hand_off",
    "is_folder_build",
    "is_portable_install",
    "is_this_process",
    "is_update",
    "manual_hint",
    "owned_by_installer",
    "remove_libraries",
    "start_update",
]
