# Architecture

How snipux is put together, and which way the dependencies are allowed to
point. `CLAUDE.md` has the short version; this is the long one.

## Goals

- One app, the same behaviour on Linux (Wayland and X11), Windows, and later
  macOS, from one PyQt6 codebase.
- Everything platform-specific in one package, `snipux/platform/`, so a new
  OS is a port and not a rewrite.
- Local by default. No accounts, no telemetry; the only network traffic is
  a daily update check, and a download if the user chooses to update.
- Three runtime dependencies: PyQt6, jeepney, and the standard library.

## The one rule

**Grab the whole virtual desktop once, then do everything else on that frozen
image in our own window.** The OS is asked for pixels at exactly one moment.
Selection, the bars, annotation and export are ordinary Qt drawing on an image
already in memory, so they behave the same everywhere.

Recording follows it too: the frozen frame is how you choose the region, and
the recorder starts only once you have chosen.

The one sanctioned exception is full-page browser capture, which has to scroll
and grab more than once (`docs/design/browser-capture.md`).

## Layers

```text
entry        handoff.py  ->  app.py (CLI, tray, controller)
               |
views        editor.py  (holds review.py and player.py)
             chooser.py  overlay.py  flowbars.py  review.py  player.py
             pin.py  history.py  settings.py  winchrome.py  glass.py
             toolbar.py  popovers.py  watermark.py  overlaychrome.py
             selectionframe.py  inklayers.py  loupe.py  sensitivecheck.py
               |
model        shapes.py  marks.py  sensitive.py  textsnap.py
               |
backends     capture.py  recording.py
               |
seam         platform/  (linux.py, tesseract_ocr.py, windows.py, windows_ocr.py, darwin.py)
               |
OS           D-Bus portals, GNOME Shell, X11 tools, Win32, WinRT, QtMultimedia
```

Dependencies point **down**. A view may use the model and the backends; the
model may not know about views; nothing below `app.py` should import it.

| Layer     | Owns                                                               | Must not                                            |
| --------- | ------------------------------------------------------------------ | --------------------------------------------------- |
| entry     | parsing the command line, the tray, the single-instance socket, deciding what a click *means* | draw anything beyond the tray                       |
| views     | painting and input; reporting what the user did                    | decide destinations, touch the filesystem directly, read `sys.platform` |
| model     | annotation data, undo/redo, text finding, flattening to an image   | import a view or `app.py`                           |
| backends  | turning "give me a frame / start recording" into pixels or a file  | assume one frame per session; stop at the first failing backend |
| seam      | every question whose answer depends on the OS                      | be bypassed                                         |

### Views report, the controller decides

`flowbars.py` and `chooser.py` emit what was clicked; `app.py` decides whether
that is Copy, Save, Open, Pin or Record, and what happens afterwards. Keep it
that way: a destination decided inside a view is a destination that cannot be
changed from Settings.

### Backends and registries

`capture.py` defines `Frame`, `CaptureBackend` and `BackendRegistry`.
`recording.py` mirrors it with `RecordingBackend` and `RecorderRegistry`. A
registry tries backends **in order**, collects every failure, and reports them
together if none works. One broken backend never hides the next.

Which backends a platform may even try is decided by
`platform.current.build_capture_registry()` / `build_recording_registry()`, not by the
backends themselves.

### The platform seam

`snipux/platform/__init__.py` defines the `Platform` ABC and picks the
implementation. `linux.py` adapts `setup_desktop.py`; `windows.py` is a full
implementation (COM `IShellLinkW` shortcuts, `RegisterHotKey`, capture
exclusion, QtMultimedia recording); `darwin.py` raises
`UnimplementedPlatformError` naming the platform and the operation.

A new OS should need changes only here. If it needs one anywhere else, that
is worth raising in the issue: it usually means something downstream of the
frozen frame has picked up a platform assumption.

## Where code lives

```text
snipux/
  app.py            controller, tray, CLI, socket
  output.py         clipboard and save helpers shared by app, overlay and pin
  handoff.py        forwards --snip/--settings/an editor/a file to a running snipux without Qt
  capture.py        Frame, capture backends and their registry
  recording.py      recording backends and their registry
  overlay.py        the frozen-frame overlay: selection and in-place annotation
  toolbar.py        the floating annotation bar, its buttons and hint strip
  popovers.py       the style popover, capture-mode popover and family menus
  watermark.py      the watermark's session choice, Settings content and menu
  overlaychrome.py  the hint HUD, toast, close button and delay countdown
  selectionframe.py handles, brackets, hit targets and chip placement, as geometry
  inklayers.py      the overlay's cached layers of frame and ink, and mark bounds
  loupe.py          the eyedropper's loupe: what it magnifies and where it goes
  sensitivecheck.py one Hide sensitive read: record, worker thread, rects to cover
  chooser.py        the pre-snip row
  flowbars.py       the post-selection bars (views only)
  shapes.py         annotation data model and flattening renderer
  marks.py          ink layer and undo/redo, shared by overlay and review
  sensitive.py      finding things to hide (passwords, keys) in recognised text
  textsnap.py       snapping the highlighter to lines of text
  editor.py         the editor window: every open screenshot and recording
  review.py         the image editor, a page of that window
  player.py         recording player, trim and export
  pin.py            a snip pinned on top of the screen
  history.py        the history panel of recent copies and saves
  settings.py       the Settings window
  setup_desktop.py  config.json, desktop entries, icons, the GNOME shortcut
  glass.py          cached blur behind bars and menus
  winchrome.py      frameless title bar, controls and the editors' canvas badges
  design/           icons, logo, fonts, design tokens
  platform/         the seam (see above)
tests/              pytest, one file per module
docs/               standards, design handoffs and their divergences
packaging/          the one-line installers, the Linux .deb and AppImage, the
                    Windows exe and Inno installer, and the winget manifests
```

## Rules that are easy to break

- **Only `platform/` reads `sys.platform`.** Anything else asks
  `platform.is_windows()`, `platform.is_linux()` or `platform.os_name()`, or
  better, a `platform.current` operation. Those helpers are defined above
  `current = _select()` so `capture.py` and `recording.py` can use them
  despite the import cycle.
- **Views don't import `app.py`.** Clipboard and save helpers live in
  `output.py`, below the views; `app.py` re-exports them.
- `shapes.py` imports `capture.py` for `Frame`, which `apply_crop()` builds
  at runtime. That is a model using a lower layer's data type, and allowed.

## Known drift

Where the code does not yet match the rules above. Each is a refactor
ticket, not a precedent: do not add to one, and take an entry off this list
in the change that fixes it.

`setup_desktop.py` owns `config.json` and sits beside the seam
(`platform/linux.py` adapts it). The entry layer and `settings.py`, which
is the window in front of it, are its intended callers. The backends and
the model do not import it: a recorder is handed what it needs as
`recording.RecordingOptions`.

- **Views read settings themselves.** `overlay.py` has about twenty
  `setup_desktop` calls (most `load_*`, some `save_*` for remembered
  choices), `watermark.py` the seven that moved out of it, `review.py`
  three, and `pin.py` and `player.py` one each. The rule is that the
  controller reads a setting and hands it to the view.
- **Views write files and pick where.** `review.py`'s Save and Save As
  call `QImage.save()` and `mkdir()` directly instead of going through
  `output.py`. `pin.py` saves through `output.save_image()` but chooses
  the folder itself, and `player.py` holds its exporters and copies the
  recording on an untrimmed export.
- **`setup_desktop.py` imports `handoff.py`**, an entry-layer module, for
  the socket name and the snip request byte that the Hyprland shortcut
  writes directly. `handoff.py` imports only the standard library, so
  nothing comes with it, but the two constants belong somewhere both can
  reach without pointing up.
- **`settings.py` imports `player.py`** for `export_availability()`, to
  grey the GIF destination with the player's wording. That question, with
  `system_ffmpeg()` and `EXPORT_UNAVAILABLE` (which `app.py` also takes
  from the player), belongs in `ffmpeg.py`, below the views.
- **`output.py` imports `setup_desktop.py`**, inside `save_image()`, for
  the filename pattern.
- **Private names cross modules.** `review.py`, `player.py` and
  `history.py` import `_ui_font` and `_mono_font` from `winchrome.py`.
  `overlay.py` takes `_STEP_KEY_CODES` from `popovers.py`,
  `_CloseButton` from `overlaychrome.py`, `_hex_of` from `loupe.py`,
  `_SensitiveCheck` and its worker from `sensitivecheck.py`, and
  the handle tables (`_CORNER_HANDLES`, `_HANDLE_CURSORS` and the rest)
  from `selectionframe.py`; `popovers.py`, `watermark.py`
  and `overlaychrome.py` build on `toolbar._Chrome`; and `overlay.py`
  re-exports a handful of the bar's and the menus' private widgets for
  the tests that still import them from it.
- **`marks.py` is listed as model and holds a widget**:
  `TextLabelEditor` drives a `QLineEdit`.

## Security and privacy

- **Almost no network.** The only socket in normal operation is a local
  `QLocalServer`, so a second `snipux --snip` hands its request to the
  running one. What reaches the internet is `updates.py`: a check against
  the GitHub Releases API, at most once a day plus whenever the tray asks,
  and the release file itself only after the user clicks Update. Plus
  `snipux --update`, which runs `pip` (or, from an AppImage, the same
  download the tray's Update makes). Nothing is installed without a
  click.
- Pixels leave memory only when the user chooses Copy, Save, Pin or Record.
- OCR (Hide sensitive) runs on the device. On Windows the image goes to a
  temp file that PowerShell reads through `Windows.Media.Ocr`; on Linux to
  temp files a system `tesseract` reads. Both are deleted afterwards.
- Screenshots and recordings are user content: never log them, never put them
  in test fixtures or bug reports without the user's say-so.
- See `docs/PLATFORM-CAPABILITIES.md` for every OS facility snipux touches.
