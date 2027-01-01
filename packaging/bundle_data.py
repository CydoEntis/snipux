"""The data files every PyInstaller bundle carries, in one place.

Both specs (`packaging/windows/snipux.spec`, `packaging/linux/snipux.spec`)
read their `datas` from here rather than each listing the same assets.
The list is not arbitrary and not stable: it is every directory that
`snipux/design/__init__.py`'s `PACKAGE_DIR` resolves against at runtime, and
`PACKAGE_DIR` is what a frozen build redirects to `sys._MEIPASS`. Miss an
entry and the failure is not an import error at build time but a missing
icon, or a `.desktop` template that isn't there, on someone else's machine.
Two copies of that list is two chances to update only one of them. The
third-party notice and the licence texts it names go in every bundle too,
and `without` is how each spec leaves out the Qt files snipux never loads.
`ffmpeg_datas` is the Windows spec's alone: the AppImage adds its ffmpeg
after PyInstaller, so that the .deb, cut from the same bundle, carries none.

A spec is `exec`'d rather than imported, so it has no `__file__` to import
relative to -- each one puts this file's directory on `sys.path` using
`SPECPATH` (PyInstaller's own name for the spec's directory) before
importing it.
"""

from __future__ import annotations

from pathlib import Path


def bundle_datas(repo_root: Path) -> list[tuple[str, str]]:
    """PyInstaller `(source, destination)` pairs for every asset directory
    read through `PACKAGE_DIR` at runtime.

    Destinations are the `snipux/...`-relative paths `PACKAGE_DIR` resolves
    to under `sys._MEIPASS`, which is what makes the same asset-reading code
    work unchanged from a checkout, a wheel and a bundle.
    """
    snipux_dir = repo_root / "snipux"

    datas = [
        # design/__init__.py's icon() and the tray/window logo app loads.
        (str(snipux_dir / "design" / "icons"), "snipux/design/icons"),
        (str(snipux_dir / "design" / "logo"), "snipux/design/logo"),
        (str(snipux_dir / "design" / "sounds"), "snipux/design/sounds"),
        # i18n/catalog.py's translations, one JSON file per language.
        (str(snipux_dir / "i18n" / "catalogs"), "snipux/i18n/catalogs"),
        # The interface: one built page webui/ loads.
        (str(snipux_dir / "webui" / "page"), "snipux/webui/page"),
        # What is new, which Settings shows.
        (str(repo_root / "CHANGELOG.md"), "snipux"),
    ]
    # setup_desktop's .desktop templates (SNX-73), the app's and each
    # editor's. Bundled on every platform even though only Linux renders
    # them: teaching this list which OS it is building for costs more than
    # the handful of bytes.
    datas += [(str(entry), "snipux") for entry in sorted(snipux_dir.glob("*.desktop"))]

    # design/fonts/ is empty in this handoff (see design/__init__.py's own
    # docstring). Bundling an empty directory is a no-op PyInstaller does not
    # need telling about, so this pair only appears once there is something
    # in it for font_families() to find.
    fonts_dir = snipux_dir / "design" / "fonts"
    if fonts_dir.is_dir() and any(fonts_dir.iterdir()):
        datas.append((str(fonts_dir), "snipux/design/fonts"))

    # Qt and PySide6 are LGPLv3: a bundle that carries them says so, where
    # their source is, and carries the licence texts themselves.
    datas.append((str(repo_root / "THIRD-PARTY-NOTICES.md"), "."))
    datas.append((str(repo_root / "LICENSES"), "LICENSES"))
    return datas


# `snipux.ffmpeg.BUNDLED_FOLDER`, which a spec cannot import.
FFMPEG_FOLDER = "ffmpeg"


def ffmpeg_datas(fetched: Path) -> list[tuple[str, str]]:
    """The ffmpeg packaging/fetch_ffmpeg.py left in `fetched`, with its
    licence and source note, as the bundle's `ffmpeg/` folder -- or nothing,
    for a build that did not fetch it, which then works as a download
    without ffmpeg does. Data, not a binary: it is a program snipux starts,
    with nothing in it for PyInstaller to follow."""
    if not any((fetched / name).is_file() for name in ("ffmpeg.exe", "ffmpeg")):
        return []
    return [(str(fetched), FFMPEG_FOLDER)]


def without(entries: list, unneeded: tuple[str, ...]) -> list:
    """`entries` (PyInstaller TOC tuples) less those whose bundle-relative
    destination is in `unneeded`: a path, `/`-separated, or a folder ending
    in `/` that drops all it holds."""

    def needed(entry) -> bool:
        dest = entry[0].replace("\\", "/")
        return not any(
            dest.startswith(item) if item.endswith("/") else dest == item
            for item in unneeded
        )

    return [entry for entry in entries if needed(entry)]


# The languages snipux speaks besides English: `snipux.i18n.TRANSLATED`,
# written out because a spec cannot import snipux. tests/test_bundle_data.py
# keeps the two the same.
QT_LANGUAGES = ("es", "pt_BR", "de", "fr", "ja", "zh_CN")


def without_qt_translations(entries: list, folder: str) -> list:
    """`entries` less every Qt translation in `folder` (bundle-relative,
    ending in `/`) except Qt's own words in the languages snipux speaks,
    which `snipux.i18n.qt` loads. The rest -- other languages, and the
    catalogs of Qt modules snipux shows nothing from -- are never read.
    Chromium, inside Qt WebEngine, will not start without one of its own."""
    keep = {f"{folder}qtbase_{code}.qm" for code in QT_LANGUAGES}
    keep.add(f"{folder}qtwebengine_locales/en-US.pak")

    def needed(entry) -> bool:
        dest = entry[0].replace("\\", "/")
        return not dest.startswith(folder) or dest in keep

    return [entry for entry in entries if needed(entry)]
