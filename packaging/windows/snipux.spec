# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller build spec for snipux.exe (SNX-96): a standalone Windows
# executable that runs with no Python installed. Built via
# `packaging/windows/build.ps1`, which is the documented command --
# running `pyinstaller` on this file directly also works, provided
# `pip install .[build-windows]` (pyproject.toml) has already put
# PyInstaller itself somewhere on PATH; see build.ps1's own comments for
# why that stays out of requirements.txt.
#
# What ships in the bundle, and why, is entirely a data-placement problem:
# every design asset (icons, the app logo, the .desktop template) is
# ordinary Python code and data that already works from a source checkout
# and a plain `pip install` (`snipux/design/__init__.py`'s `PACKAGE_DIR`,
# SNX-96) -- PyInstaller just needs to be told to place that data at the
# same `snipux/...`-relative paths inside the bundle that `PACKAGE_DIR`
# resolves to under `sys._MEIPASS`. Nothing about capture, the overlay,
# annotation or the platform seam needs anything spec- or
# PyInstaller-specific at all.

import argparse
import sys
from pathlib import Path

# Two builds come out of this one spec, chosen by build.ps1:
#
#   python -m PyInstaller snipux.spec               -> dist\snipux.exe
#   python -m PyInstaller snipux.spec -- --onedir   -> dist\snipux\snipux.exe
#                                                      + dist\snipux\_internal\
#
# The onefile exe is the portable download. The onedir tree is what the
# installer ships, because a onefile exe unpacks the whole bundle -- ~300
# files, Qt included -- into %TEMP%\_MEI* on *every* launch, and Defender
# scans each DLL as it lands: about 2.2 s before main() on a real install,
# against ~0.25 s from source. An installed copy has no reason to pay that,
# and the portable one pays it only when the downloaded file itself is run:
# its first run installs it as this same onedir build (the EXEs, below).
_parser = argparse.ArgumentParser()
_parser.add_argument("--onedir", action="store_true")
_ONEDIR = _parser.parse_args().onedir

# SPECPATH is PyInstaller's own name for this file's directory, always
# defined in the namespace a .spec is exec'd in -- used instead of
# `Path(__file__)` because a .spec is exec'd as a string, not imported as a
# module, and so has no `__file__` of its own to read.
_PACKAGING_DIR = Path(SPECPATH).resolve().parent
_REPO_ROOT = _PACKAGING_DIR.parent
_SNIPUX_DIR = _REPO_ROOT / "snipux"

# One (source, destination) pair per asset directory PACKAGE_DIR-based code
# reads at runtime -- design/__init__.py's icons/fonts, app's tray/window
# logo, and setup_desktop's .desktop template (SNX-73). That list lives in
# packaging/bundle_data.py because the Linux spec needs exactly the same one,
# and an asset that reaches one bundle but not the other fails on a user's
# machine rather than at build time.
sys.path.insert(0, str(_PACKAGING_DIR))
from bundle_data import (  # noqa: E402
    bundle_datas,
    ffmpeg_datas,
    without,
    without_qt_translations,
)

# build.ps1 writes this from setup_desktop.render_ico() before invoking
# PyInstaller, the same vendored PNGs install_icons()/_write_icon() already
# use on Linux/Windows for every other icon -- so the .exe Explorer shows
# isn't the PyInstaller default. Entirely optional: a checkout that runs
# `pyinstaller` on this spec without that step still produces a working
# executable, just with a generic icon.
_icon_path = _REPO_ROOT / "build" / "snipux.ico"

# The LGPL ffmpeg build.ps1 fetches (packaging/fetch_ffmpeg.py), so the
# installer and the portable exe can record and export without one being
# installed. Both builds carry it in _internal\ffmpeg\, where
# snipux.ffmpeg.bundled_binary() looks; the portable exe's first run copies
# it there with the rest of _internal.
_ffmpeg_dir = _REPO_ROOT / "build" / "ffmpeg"

block_cipher = None

a = Analysis(
    [str(_SNIPUX_DIR / "__main__.py")],
    pathex=[str(_REPO_ROOT)],
    binaries=[],
    datas=bundle_datas(_REPO_ROOT) + ffmpeg_datas(_ffmpeg_dir),
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    # PySide6 is LGPL: its Python files stay plain files beside its
    # binaries, where they can be replaced, not sealed in the archive.
    module_collection_mode={"PySide6": "py", "shiboken6": "py"},
    noarchive=False,
    cipher=block_cipher,
)

# What PySide6's hooks collect but snipux never loads. Every entry is bytes
# both builds carry and, in the onefile one, a file unpacked and scanned on
# every launch. Paths are bundle-relative, `/`-separated; a trailing `/`
# drops the whole directory. On Windows PySide6 keeps Qt's DLLs in its own
# folder, with plugins/ and translations/ under it.
_UNNEEDED = (
    # Qt's software OpenGL fallback (~20 MB). Nothing here renders through
    # OpenGL -- the overlay, player and bars are QPainter on QWidget.
    "PySide6/opengl32sw.dll",
    # The PDF image-format plugin, and the Qt6Pdf it alone pulls in.
    "PySide6/plugins/imageformats/qpdf.dll",
    "PySide6/Qt6Pdf.dll",
    # Qt's TLS backends and any OpenSSL copy (libssl/libcrypto-3-x64) that
    # only qopensslbackend loads. QtNetwork is here for QLocalServer, the
    # single-instance socket, which never touches TLS. The update check is
    # Python's urllib, whose _ssl/_hashlib link Python's own libssl-3.dll /
    # libcrypto-3.dll -- different files, and those stay.
    "PySide6/plugins/tls/",
    "libssl-3-x64.dll",
    "libcrypto-3-x64.dll",
    # The on-screen keyboard input method and the Qt libraries behind it.
    # Nothing in snipux is typed into with one.
    "PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
    "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/Qt6VirtualKeyboardQml.dll",
)

a.binaries = without(a.binaries, _UNNEEDED)
a.datas = without(a.datas, _UNNEEDED)
# Qt's own translations: only its common words, and only in the languages
# snipux speaks (snipux/i18n/qt.py).
a.datas = without_qt_translations(a.datas, "PySide6/translations/")

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

_EXE_OPTIONS = dict(
    name="snipux",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    # Windowed, not console (SNX-100): a tray app popping a black terminal
    # window behind it on every launch -- double-click, Start Menu, or
    # Startup -- looked broken rather than merely quiet, and was the first
    # thing a new user saw. This used
    # to be console=True specifically so --setup/--remove/--snip/
    # --list-backends could still print (SNX-96's own acceptance
    # criterion), but that traded away silence in the one case that
    # actually mattered (the resident tray app, launched with no
    # arguments) to keep it in the ones that don't need a window at all --
    # a terminal running one of those flags is still there to attach to.
    # `snipux.platform.windows.reattach_console()`, called first thing by
    # `app`'s `cli()`, is what makes both halves true at once:
    # `AttachConsole(ATTACH_PARENT_PROCESS)` reattaches to a real caller's
    # console when there is one (a terminal), and points stdout/stderr at
    # `os.devnull` instead when there isn't (Explorer, a shortcut) -- so
    # print() never crashes, and no window ever appears on its own.
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(_icon_path) if _icon_path.is_file() else None,
)

# The onedir exe carries only the scripts, with the binaries and data
# beside it in _internal\ (COLLECT, at the bottom). Both builds make one:
# an EXE that excludes its binaries is written to the work directory, not
# to dist\, so the one the onefile build makes here never lands on the
# portable exe of the same name.
folder_exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **_EXE_OPTIONS)

if not _ONEDIR:
    # The onefile exe carries everything inside itself -- and the onedir
    # exe too, as plain data. On first run it copies what its bootloader
    # has just unpacked to %LOCALAPPDATA%\snipux\_internal, puts this exe
    # beside it, and from then on starts from there with nothing to unpack
    # (snipux/platform/windows_portable, whose FOLDER_EXE is this path).
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas + [("_folder_build/snipux.exe", folder_exe.name, "DATA")],
        [],
        exclude_binaries=False,
        **_EXE_OPTIONS,
    )

if _ONEDIR:
    coll = COLLECT(
        folder_exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name="snipux",
    )
