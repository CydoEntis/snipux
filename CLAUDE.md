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
wherever PySide6 does. That split is what let the same overlay/marks/shapes
code behave identically on X11 and Wayland, and it is exactly what makes
Windows and macOS tractable as ports rather than rewrites: it is the reason
the Windows port (SNX-85/86) touches roughly 210 lines rather than the whole
codebase. A capture backend that grabs pixels mid-drag instead of up front
would spread that platform dependency into every module downstream of it,
on every OS, forever.

Scrolling screenshots are the one sanctioned exception. One picture of
something longer than the screen cannot come from one grab, so once the region
is framed on the frozen frame and the overlay has gone, `scrolling/` grabs it
again and again while the user scrolls. The overlay knows nothing of it and
still grabs once. It uses the same capture backends, and only those nobody
notices (`CaptureBackend.is_unnoticed`).

## Target platform

Linux and Windows, at full feature parity. macOS is out of scope for now.

- **Linux** (Ubuntu 22.04+, GNOME; other desktops expected to work but not
  what we test against) is implemented today. Wayland is the primary session
  type and X11 must also work; the session type is detected at runtime,
  never assumed.
- **KDE Plasma 6** (Wayland first, KWin 6.0-6.8; Bazzite and Fedora Kinoite
  are the target; Plasma on X11 kept working) is supported alongside GNOME:
  KWin's own screenshot service for the one grab, a KWin script for window
  geometry and for placing a pin, the shortcuts as a desktop entry KDE's
  shortcut service reads, and gpu-screen-recorder, the Flatpak's included,
  for recording (docs/design/kde.md). **Tested only with faked D-Bus and
  processes until it has been watched on a real Plasma desktop** -- TODO.md,
  "Unwatched on a real KDE desktop", is the list.
- **Windows** (10 2004+ / 11) is implemented and has been driven for real
  (SNX-85/86 and after). `snipux/platform/windows/` is a real
  implementation: desktop integration through COM `IShellLinkW`
  shortcuts, `RegisterHotKey` for the global hotkey, the
  `QScreenCapture` capture/recording registries, and WASAPI loopback for
  the computer's own sound (written, never run there). `default_save_folder` is
  the one operation still raising `UnimplementedPlatformError`. What has
  *not* been watched there is listed in TODO.md, "Windows: four jobs" —
  treat that list as current, not the code's apparent completeness.
- **macOS** is not being worked on, and 1.0 does not include it. The seam
  (`snipux/platform/darwin.py`) stays, so a port can slot in later without
  rework; nothing behind it is implemented.

Development happens on Windows and in an Ubuntu VM. Qt behaves the same on
all three — everything except the platform seam below is ordinary, portable
PySide6, so keep platform-specific code confined to the `platform/` package
(see Layout).

## Layout

```
snipux/
  app/          the CLI, the resident and its socket, the crash log, and
                AppController, which wires controllers that own their state:
                tray/, recents/, snip/, recorder/, replay/, scrolling/, updating/
  handoff.py    forwards `snipux --snip` / `--record` / `--settings` to the running snipux
                over its socket without loading Qt; anything else goes on to
                app/entry.py's CLI
  mcp/          `snipux mcp`, an MCP server for AI tools over stdio (docs/MCP.md):
                protocol.py and toolbox.py know no Qt; tools/ take screenshots,
                record, read text, annotate and beautify over the app's backends,
                and open_in_editor hands a file to the resident. A process of its
                own, never the resident, and it never shows a window
  platform/     the platform seam: base/ (the `Platform` ABC), linux/,
                windows/, and linux/'s hyprland/ and kde/ by facility; darwin.py raises
                UnimplementedPlatformError. The one place `sys.platform` is
                read and the one seam to fill in for a new OS -- see its
                module docstring. OCR and the portable exe
                (windows_portable/: installing and updating itself) live here
                too
  capture/      Frame, the backend registry, a file per backend (kwin.py is
                Plasma's), and geometry/, which says where the windows on
                the desktop are (kwin.py asks KWin through a script)
  recording/    its twin for video: options, registry, GPU Screen Recorder,
                gnome/ (D-Bus, pieces joined with ffmpeg), windows/,
                whose sound/ is the computer's own sound
  replay/       Instant replay's buffers: gpu-screen-recorder's replay mode, or
                the ordinary recorder in pieces joined with ffmpeg. Knows no
                widget and no config; app/replay/ runs and saves it
  dbus.py       jeepney, loaded only when something asks for a connection
  i18n/         every user-visible text goes through its `tr`/`ntr`; one JSON
                catalog per language, and Qt's own words (docs/TRANSLATIONS.md)
  overlay/      the frozen-frame overlay. window.py wires and routes Qt
                events; part.py is the base of its collaborators: selection,
                pointer, keyboard, picking, ink, hiding (Hide sensitive),
                delivery, chooser and bar wiring, painting, multi-monitor
                group (its pre-snip chooser diverges from the handoff -- see
                docs/design/pre-snip-chooser.md)
  scrolling/    scrolling screenshots: joining/ places and joins frames and
                knows no widget, watching.py grabs them off the UI thread.
                app/scrolling/ puts up the bar and delivers the picture
  frozen/       the frozen screen for a tool that is not a snip; copytext/ and
                measure/ are windows over it, and app/tools/ starts them
  livedraw/     drawing on the live screen, for a call or a recording: not a
                capture, so nothing is grabbed. app/tools/drawing.py starts it
  qr/           reading QR codes, in pure Python
  guide/        the how-to guide recorded steps make, and its window;
                app/steps/ takes them
  worker.py     one background thread that does one thing after another
  chooser/      the docked pre-snip row: Choices is state and rules, the
                rest shows them
  toolbar/      the floating annotation bar the overlay and the editor both
                build. Views only; never imports overlay
  popovers/     what opens off that bar: styles, capture mode, stamps;
                options/ is the image editor's pop-up of the tool's options
  tooldrawer/   the drawer of the tool in hand's options that slides out from
                behind the overlay's rail, and its colour picker. Views only;
                annotaterail/drawer.py says what goes in it
  flowbars/     the recording bars from the locked capture-flow handoff
                (docs/design/flow/ and its divergences.md). Views only
  overlaychrome.py  the hint HUD, toast, close button and delay countdown
  watermark.py  the watermark's session choice and its menu
  glass.py      the cached blur of the frozen frame behind bars and menus
  shapes/       annotation data model by family of mark, and the renderer
  marks/        the ink store, undo/redo, tool styles, strokes. No widgets
  labeleditor.py  the text box a label is typed in
  markedit.py   what can be done to a mark after it is drawn
  annotate/     drawing on a document in a window: the canvas, crop/, its tools
                and the bar over it, which review and player both build
  backdrop/     a picture on a background, with round corners and a shadow
  combo/        several pictures joined into one
  editor/       the one editor window: its files, thumbnails and pages
  review/       the image editor, a page of that window
  player/       the recording editor (docs/design/player/ and its
                divergences.md). window.py wires; edit.py is what is being
                edited; canvas/, rail/, timeline/, transport/ and footer/ are
                views; export/ writes files (ffmpeg/, mp4/, gif/); closeups/
                zooms in on part of it; hiding/ blacks out what is sensitive
  history/      recent copies and saves, over the monitor in use. overlay.py wires;
                line.py (the clothesline) and stack.py are the two ways to show
                them, viewer.py one of them big, search/ finds one and
                combining/ picks several. Views only;
                app/recents/actions.py does it
  settings/     the Settings window, which saves each change as it is made:
                kit/ is what its pages are built from, pages/ a package each
  config/       config.json: store.py is the one place that knows the folder,
                and a file of accessors per area
  setup_desktop/  Linux desktop entries, icons, autostart and shortcuts
                (gnome.py, hyprland.py, kde/); its
                `__init__` re-exports config, so `setup_desktop.load_x()` works
  output/       where a finished capture goes: clipboard and file writes,
                below the views so none of them imports app
  sensitive/    finding passwords, keys and card numbers in recognised text
  textsnap/     grouping recognised words into lines a mark can snap to
  updates/      the update check and the download behind it: one GET to the
                GitHub Releases API, at most once a day plus whenever the
                tray asks, and a second GET only if the user then clicks
                Update. Installing is never automatic -- the check can
                only put a sentence in the tray. One of the three networks
                snipux uses; `usage/` and `pro/` are the others
  pro/          Snipux Pro: which features need a key (one registry), the
                key this computer holds, and the card a locked feature shows.
                Behind `pro.switch.ENFORCED`, which is off: until launch
                everything is unlocked and it makes no request. Enforced,
                and only once a key is entered, it is the third network
                snipux uses -- Lemon Squeezy's License API, sent the key and
                the computer's name, checked at most once every 30 days
                (docs/design/pro-licensing.md)
  usage/        the daily count: one GET a day to snipux.com naming the
                version, the OS, the update channel and how snipux was
                installed, and nothing else. Settings can switch it off;
                app/daily_count.py decides when. One of the three networks
                snipux uses
  feedback/     Send feedback and Report this crash: the feedback page on
                snipux.com, opened in the browser with what snipux knows in
                the URL's fragment. Snipux itself sends nothing
  pin.py        a snip kept on top of everything else, where it was cut
  winchrome/    frameless title bar, footer and controls for ordinary windows
  ffmpeg.py     finding ffmpeg: the one the download carries, else PATH's
tests/          pytest, mirroring the packages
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
`windows/`'s real implementation and `darwin.py`'s stubs without a display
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

- **Python 3.10+, PySide6.** Qt6 enums are fully scoped: `Qt.PenStyle.DashLine`,
  never `Qt.DashLine`.
- **Dependencies are PySide6, jeepney and pytest.** PySide6 because it is
  LGPL: Qt stays a separate, replaceable library, so snipux's own licence
  is its own choice (`THIRD-PARTY-NOTICES.md`). Adding a fourth is a
  decision worth raising in the ticket, not a detail. `ffmpeg` is a program
  snipux runs, not a Python dependency, and snipux ships it rather than asking
  people to install it: the Windows installer, the portable exe and the
  AppImage carry one pinned LGPL build (`packaging/fetch_ffmpeg.py`, checked
  by SHA-256), and the .deb recommends the distribution's. LGPL, never a GPL
  build, so the downloads stay LGPL all through -- which costs x264, so MP4
  is written with OpenH264 where x264 is missing. `snipux.ffmpeg.find_binary()`
  takes the carried one first, then `PATH`. snipux must still **work without
  it**: a pip install, a checkout or a .deb without it greys what needs it
  and records with Qt, and every export works one codec down. Never import
  it, never require it. Notably: no numpy, no Pillow, no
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
- `docs/CODE-STANDARDS.md` -- Python/PySide6 style, coordinates, errors, tests
- `docs/PATTERNS.md` -- how a feature flows: views, controller, backends, seam
- `docs/STORAGE.md` -- `config.json` and every file snipux writes
- `docs/ENVIRONMENT.md` -- setup, env vars, secrets (there are none)
- `docs/PLATFORM-CAPABILITIES.md` -- every OS facility snipux touches
- `docs/FEATURES.md` -- what exists and what is next
- `docs/TRANSLATIONS.md` -- the languages, and correcting or adding one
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

Scrolling a page *for* the user, and scrolling sideways. A scrolling
screenshot is scrolled by the user, which is what makes it work in any program.
