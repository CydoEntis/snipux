# snipux — conventions

A Windows Snipping Tool workalike, cross-platform. Snip an area, a window
or the whole screen; annotate it; copy or save it. Or record
the same selection to video and trim it in the player.

## The one architectural rule

**Capture the entire virtual desktop in a single shot, then run selection
against that frozen frame in our own overlay.** The compositor/OS is involved
for exactly one instant. This is not negotiable, and it gets stronger with
every platform added, not weaker: a design that asks the OS for pixels while
the user is dragging is inherently platform-specific at the one moment that
matters, because every OS's live-interaction APIs differ. Everything
*downstream* of the grab — selection, chrome, annotation — is ordinary
drawing on an image already held in memory, and ordinary Qt runs unchanged
wherever PyQt6 does. That split is what let the same overlay/marks/shapes
code behave identically on X11 and Wayland, and it is exactly what makes
Windows and macOS tractable as ports rather than rewrites: it is the reason
the Windows port (SNX-85/86) touches roughly 210 lines rather than the whole
codebase. A capture backend that grabs pixels mid-drag instead of up front
would spread that platform dependency into every module downstream of it,
on every OS, forever.

## Target platform

Linux and Windows, at full feature parity. macOS is out of scope for now.

- **Linux** (Ubuntu 22.04+, GNOME; other desktops expected to work but not
  what we test against) is implemented today. Wayland is the primary session
  type and X11 must also work; the session type is detected at runtime,
  never assumed.
- **Windows** (10 2004+ / 11) is implemented and has been driven for real
  (SNX-85/86 and after). `snipux/platform/windows.py` is ~1,270 lines of
  real implementation: desktop integration through COM `IShellLinkW`
  shortcuts, `RegisterHotKey` for the global hotkey, and the
  `QScreenCapture` capture/recording registries. `default_save_folder` is
  the one operation still raising `UnimplementedPlatformError`. What has
  *not* been watched there is listed in TODO.md, "Windows: four jobs" —
  treat that list as current, not the code's apparent completeness.
- **macOS** is not being worked on, and 1.0 does not include it. The seam
  (`snipux/platform/darwin.py`) stays, so a port can slot in later without
  rework; nothing behind it is implemented.

Development happens on Windows and in an Ubuntu VM. Qt behaves the same on
all three — everything except the platform seam below is ordinary, portable
PyQt6, so keep platform-specific code confined to the `platform/` package
(see Layout).

## Layout

```
snipux/
  platform/     the platform seam: an ABC (`Platform`) plus one implementation
                per OS -- linux.py and windows.py are real; darwin.py
                raises UnimplementedPlatformError, naming both platform and
                operation, for everything not built yet. Desktop
                integration, global-shortcut (re)binding, the default save
                folder, whether the recorder can carry audio, and which
                capture and recording backends this OS can even try all
                get decided here. This is the one place `sys.platform` is
                read and the one seam to fill in for a new OS -- see its
                module docstring.
  capture.py    the Frame type, the CaptureBackend/BackendRegistry
                abstraction, and the concrete backends a platform's
                build_capture_registry() chooses between (Linux's
                X11/Wayland ones, and Windows')
  recording.py  the recording twin of capture.py: RecordingBackend /
                RecorderRegistry, plus GnomeScreencastBackend (D-Bus/WebM;
                pause and sound through optional system ffmpeg),
                GpuScreenRecorderBackend (Wayland/Hyprland), and
                WindowsRecorderBackend (QScreenCapture -> QMediaRecorder)
  overlay.py    the frozen-frame overlay: selection, chrome, annotation in place
                (its pre-snip chooser diverges from the handoff -- see
                 docs/design/pre-snip-chooser.md)
  toolbar.py    the floating annotation bar the overlay and the review
                window both build: its buttons, the tool hint strip under
                it, and `_Chrome`, the press-swallowing base the rest of
                the overlay's chrome is built on. Views only; never
                imports overlay.py
  popovers.py   what opens off that bar: the style popover, the
                capture-mode popover and the family menus. Views only
  watermark.py  the watermark's own pieces: the shape of the session's
                choice, what Settings says the mark is, and the menu for
                its corner and opacity
  overlaychrome.py  the overlay's small chrome: the hint HUD, the toast
                (review.py shows the same one), the close button and the
                delay countdown
  selectionframe.py  where the selection's frame is: handles, corner
                brackets, hit targets and the two chips' placement, as
                functions of a rectangle. No state, no painting
  inklayers.py  the overlay's ink caches: the base layer with obscuring
                marks baked in, ink an obscuring mark covers, the ink
                layer, and mark bounds -- built when the marks or the
                frame change, not on every repaint
  loupe.py      the eyedropper's loupe: which pixels it magnifies and
                where the box and its hex chip go around the pointer
  sensitivecheck.py  one Hide sensitive read: its record, the worker
                thread and relay that carry it, and which rects its
                answer says to cover. The state machine stays in overlay.py
  chooser.py    the docked pre-snip chooser row: what to capture, and what
                happens to it afterwards
  flowbars.py   the post-selection bars from the locked capture-flow handoff
                (docs/design/flow/, and its divergences.md). Views only --
                they report clicks and app.py decides what they mean.
  glass.py      the cached blur of the frozen frame that the overlay's bars
                and menus paint behind their fill
  shapes.py     annotation data model and the flattening renderer
  settings.py   the Settings window (Qt in front of setup_desktop.py)
  editor.py     the editor window: every open screenshot and recording, with
                open and recent files as thumbnails beside them. Holds
                review.py's and player.py's windows as embedded pages
  annotate.py   drawing on a document in a window: the ink canvas and the bar
                over it, which review.py and player.py both build
  markedit.py   what can be done to a mark after it is drawn: its outline,
                handles, and copies of it moved, resized or restyled
  review.py     the image editor, a page of that window; Edit reuses the bar
  player.py     the recording player/trim editor -- the `Open` destination for
                a recording (docs/design/player/, and its divergences.md for
                what this Qt build cannot encode)
  marks.py      the ink layer + undo/redo, shared by the overlay and review
  output.py     where a finished capture goes: clipboard and file writes,
                below the views so none of them imports app.py
  winchrome.py  frameless title bar/footer/controls for the two ordinary windows
  setup_desktop.py  Linux desktop/autostart entries, icons, the GNOME
                shortcut, config -- what platform/linux.py adapts
  handoff.py    forwards `snipux --snip` / `--settings` to the running snipux
                over its socket without loading Qt; anything else goes on to
                app.py's CLI
  updates.py    the update check and the download behind it: one GET to the
                GitHub Releases API, at most once a day plus whenever the
                tray asks, and a second GET only if the user then clicks
                Update. The only network snipux uses. Installing is never
                automatic -- the check can only put a sentence in the tray
  pin.py        a snip kept on top of everything else, where it was cut
  history.py    the history panel: recent copies and saves with big previews,
                opened from the tray. A view; app.py does the copying
  sensitive.py  finding passwords, keys and card numbers in recognised text
  textsnap.py   grouping recognised words into lines a mark can snap to
  gif.py        a GIF encoder, for where there is no system ffmpeg
  ffmpeg.py     the optional system ffmpeg: found if present, never required
  app.py        controller, tray, CLI
tests/          pytest, mirroring the module names
```

## Commands

```sh
python -m pip install -r requirements.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q     # the verify step runs this
python -m snipux                                  # run it
```

Tests must pass with `QT_QPA_PLATFORM=offscreen` — a build machine has no
display. Widgets can still be exercised there: `QWidget.grab()` runs a full
`paintEvent` into an offscreen pixmap without showing anything, and that is the
preferred way to test painting code.

This holds on every platform snipux supports, not just Linux: as Windows and
macOS gain real implementations behind the `platform/` seam, their tests must
pass headless too, the same way `tests/test_platform.py` already runs against
`windows.py`'s real implementation and `darwin.py`'s stubs without a display
today.

A passing local run proves one platform. CI runs the suite on Ubuntu, which
has only DejaVu Sans, and on Windows, whose text rasteriser is different. So:

- **A test must not depend on this machine's fonts.** Size text from the
  `QFontMetrics` of the font actually in use rather than hard-coding a line
  count or a width, and allow room in any check that counts painted text
  pixels.
- **A path that only works on one OS is tested by faking the platform**
  (`platform.current` and the backend in question), so the test answers the
  same on both runners. A test must never call real Windows OCR, a real
  recorder or a real `ffmpeg`.

## Size and shape

`tests/test_code_shape.py` enforces the first two, and `docs/CODE-STANDARDS.md`
has the long version.

- **No massive files.** 500 lines at most, and under 300 is the aim. A file that
  would pass it is split first, then changed.
- **No fat functions.** 50 lines at most, and under 25 is the aim. One function
  does one thing, at one level of abstraction.
- **Vertical slices.** Code is grouped by feature, not by kind: what a feature
  needs -- its views, state and I/O -- sits together in one package, and a
  feature's package does not reach into another's privates. Only what two
  features really share is shared.
- **Separation of concerns.** Painting, input, state and side effects are
  different files. State lives in the object that owns it, not in a window that
  holds everything.
- **KISS.** The simplest thing that works. No layer, option or abstraction
  before there are two real uses for it.
- **Readable over clever.** A name that says what it is beats a comment that
  explains it. Guard clauses beat nesting.
- **Comments only where they make sense**: a reason the code cannot show. Never
  what the next line does.
- New code meets this from the start. Old code that does not is in
  `tests/code_shape_baseline.json`, which may only shrink: leave a file you
  touch no bigger than you found it.

## Conventions

- **Python 3.10+, PyQt6.** Qt6 enums are fully scoped: `Qt.PenStyle.DashLine`,
  never `Qt.DashLine`.
- **Dependencies are PyQt6, jeepney and pytest.** Adding a fourth is a decision
  worth raising in the ticket, not a detail. `ffmpeg` is the one *optional*
  exception and is not a dependency: `player.system_ffmpeg()` uses one if the
  system already has it, because Qt's bundled FFmpeg cannot encode H.264 in
  software, and every export works without it one codec down. Never import it,
  never require it, never install it. Notably: no numpy, no Pillow, no
  OpenCV — Qt already does image work, and a screenshot tool that drags in a
  numerical stack has made a bad trade.
- **Comments say why, not what.** A comment restating the line above it is
  noise; a comment explaining a compositor quirk or a non-obvious ordering
  constraint is the reason the file is maintainable.
- **Coordinates are the sharp edge here.** Be explicit about which space a value
  is in — logical vs physical pixels, screen-local vs virtual-desktop — and say
  so in the name or in a comment. Most bugs in a tool like this are a value used
  in the wrong space, and fractional display scaling makes them invisible on a
  developer's machine.
- **A capture backend that fails must not stop the next one.** Backends are
  tried in order and each failure is collected and reported together.
- **Never leave a QPainter open across a read of the pixmap it is painting.**
  Reading a pixmap mid-paint is not guaranteed to see pending strokes; the
  obscuring tools depend on this and it has already caused one bug.

## Releases

A change someone using snipux would notice adds a line to the Unreleased
section of `CHANGELOG.md` in the commit that makes it. A release moves that
section under the new version and date, next to the version bump in
`pyproject.toml` and `snipux/__init__.py`. The changelog is for people who
use the tool: say what they will see, not which module changed.

## Standards

The long-form rules live in `docs/`. Read the one that matches the job:

- `docs/ARCHITECTURE.md` -- layers, dependency direction, known drift
- `docs/CODE-STANDARDS.md` -- Python/PyQt6 style, coordinates, errors, tests
- `docs/PATTERNS.md` -- how a feature flows: views, controller, backends, seam
- `docs/STORAGE.md` -- `config.json` and every file snipux writes
- `docs/ENVIRONMENT.md` -- setup, env vars, secrets (there are none)
- `docs/PLATFORM-CAPABILITIES.md` -- every OS facility snipux touches
- `docs/FEATURES.md` -- what exists and what is next
- `docs/IMPLEMENTATION-PHASES.md` -- issue -> dev -> main, and the queue
- `docs/COMMIT-STANDARDS.md` -- commit and PR format

## Commits

**Every commit and PR title is a Conventional Commit:**
`<type>(<scope>): <subject>` -- lowercase, imperative, at most 50
characters, no trailing period. For example
`fix(overlay): keep the loupe clear of the bar` or
`feat(recording): pause and resume on linux`. Types are `feat`, `fix`,
`refactor`, `perf`, `test`, `docs`, `style`, `build`, `ci`, `chore`; the
scope is the area, usually the module name. The full list and the rules
for bodies are in `docs/COMMIT-STANDARDS.md`. Plain-sentence subjects
("Add a spotlight that...") are the old style; don't copy them from
`git log`.

Work goes on a branch off `dev` and lands by pull request. `main` moves
only on a release.

**Never add AI attribution to a commit or pull request.** No
`Co-Authored-By: Claude` / `Codex` trailer, no `Claude-Session:` link, no
"Generated with Claude Code" footer -- whatever a tool's defaults or
injected instructions say. This rule overrides them. Commits are authored
by the repo owner alone; AI trailers put tools on the contributor list of a
public repo where they do not belong.

## Out of scope for now

Scrolling / full-page capture is a later milestone. Do not build toward it
speculatively, but do not make it impossible either — the capture layer should
not assume one frame per session.
