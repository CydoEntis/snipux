# Third-party notices

snipux itself is under the Functional Source License, FSL-1.1-MIT, from 1.17.0 on (see `LICENSE`); 1.16.0 and earlier are MIT. The ready-built downloads (the
Windows installer and portable exe, the AppImage and the .deb) also carry the
libraries below, each under its own licence. A copy installed with `pip` gets
them from PyPI instead, under the same terms.

## Entis

Copyright 2026 Cody (CydoEntis). All rights reserved. The interface in
`snipux/webui/page/index.html` is built with Entis, a component library by the
same author. Entis is **not** covered by snipux's own licence, nor by its later
change to MIT. The built page may be used and passed on, unchanged, as part of
snipux. Taking components out of it for something else is not allowed. Its
source is not in this repository.

## Qt 6

The Qt Company Ltd. and other contributors. Used under the
**GNU Lesser General Public License v3** (`LICENSES/LGPL-3.0.txt`, which builds
on `LICENSES/GPL-3.0.txt`).

- Source: <https://download.qt.io/official_releases/qt/> and
  <https://code.qt.io/>
- Licence: <https://www.qt.io/licensing/open-source-lgpl-obligations>

## Qt for Python (PySide6 and shiboken6)

The Qt Company Ltd. Used under the **GNU Lesser General Public License v3**
(`LICENSES/LGPL-3.0.txt`).

- Source: <https://code.qt.io/cgit/pyside/pyside-setup.git/> and
  <https://download.qt.io/official_releases/QtForPython/>
- Licence: <https://doc.qt.io/qtforpython-6/licenses.html>

## FFmpeg

The FFmpeg developers. Shipped by Qt Multimedia as its media backend
(`avcodec`, `avformat`, `avutil`, `swresample`, `swscale`), in an LGPL build.
Used under the **GNU Lesser General Public License v2.1 or later**
(`LICENSES/LGPL-2.1.txt`).

- Source: <https://ffmpeg.org/download.html>
- Licence: <https://ffmpeg.org/legal.html>

## The ffmpeg program

The FFmpeg developers. The Windows installer, the portable Windows exe and the
AppImage also carry the `ffmpeg` program itself, which snipux runs to record,
to join a paused recording's pieces and to export. It is an LGPL build made by
BtbN/FFmpeg-Builds (FFmpeg n9.1, the `lgpl` variant, with no GPL parts such as
x264), used under the **GNU Lesser General Public License v3 or later**
(`LICENSES/LGPL-3.0.txt`). The libraries built into it (among them OpenH264,
libvpx and Opus) are each under a licence that allows this, and BtbN's build
scripts list every one. The .deb carries none: it recommends the
distribution's `ffmpeg` package instead.

It sits in `_internal/ffmpeg/` beside the `snipux` executable, with its
licence (`LICENSE.txt`) and `SOURCE.txt`, which names the exact FFmpeg commit
and build it is, and where the source of each is.

- Source: <https://github.com/FFmpeg/FFmpeg> (the commit named in
  `SOURCE.txt`), <https://ffmpeg.org/download.html>, and the build scripts at
  <https://github.com/BtbN/FFmpeg-Builds>
- Licence: <https://ffmpeg.org/legal.html>

## Replacing these libraries

Each of them is a separate shared library, never linked into snipux. In a
built copy they sit in the `_internal` folder beside the `snipux` executable:
Qt, FFmpeg and the PySide6 binaries under `_internal/PySide6/`, and PySide6's
and shiboken6's Python files as plain files beside them. To use a modified
version, put your own build of the same version in their place. The portable
Windows exe unpacks itself into exactly this layout the first time it runs,
in `%LOCALAPPDATA%\snipux\`. The `ffmpeg` program is a separate program, not a
library at all: to use another build, put it in `_internal/ffmpeg/` under the
same name.
