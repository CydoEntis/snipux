# Architecture

How snipux is put together, and which way the dependencies are allowed to
point. `CLAUDE.md` has the short version; this is the long one.

## Goals

- One app, the same behaviour on Linux (Wayland and X11), Windows, and later
  macOS, from one PySide6 codebase.
- Everything platform-specific in one package, `snipux/platform/`, so a new
  OS is a port and not a rewrite.
- Local by default. No accounts; the only network traffic is a daily
  update check, a download if the user chooses to update, and a daily count
  to snipux.com that names the version, the OS, the update channel and the
  kind of install and nothing else (`usage/`; both daily requests can be
  switched off) -- and, once Snipux Pro is switched on, the check of a Pro
  key for someone who entered one (`pro/`).
- Three runtime dependencies: PySide6, jeepney, and the standard library.
  PySide6 because it is LGPL: Qt stays a separate, replaceable library,
  which leaves snipux free to choose its own licence.

## The one rule

**Grab the whole virtual desktop once, then do everything else on that frozen
image in our own window.** The OS is asked for pixels at exactly one moment.
Selection, the bars, annotation and export are ordinary Qt drawing on an image
already in memory, so they behave the same everywhere.

Recording follows it too: the frozen frame is how you choose the region, and
the recorder starts only once you have chosen.

The one sanctioned exception is scrolling screenshots: a picture longer than
the screen cannot come from one grab. The region is framed on the frozen frame
as ever, the overlay goes, and only then does `scrolling/` grab that region
over and over while the user scrolls it, until Done. What keeps it contained:

- the overlay still grabs once, and hands over nothing but a rectangle
  (`ScrollRequest`);
- grabs go through the capture backends, and only through those that say
  nobody would notice (`CaptureBackend.is_unnoticed`): never the portal's
  dialog or flash. Where there is none, `follows_scrolling()` greys the mode;
- `scrolling/joining/` takes images and gives a picture. It knows no widget,
  backend or platform, and leaves out what it cannot place rather than guess.

## Layers

```text
entry        handoff.py  ->  app/ (CLI, tray, controllers)
                             mcp/ (`snipux mcp`: AI tools over stdio)
               |
views        editor/  (holds review/ and player/, both on annotate/)
             overlay/  chooser/  toolbar/  popovers/  flowbars/
             rail/  annotaterail/  recordrail/  textbar/  resultcard/
             settings/  history/  pin.py  winchrome/  glass.py  tour/
             overlaychrome.py  watermark.py  labeleditor.py
               |
model        shapes/  marks/  markedit.py  sensitive/  textsnap/
             scrolling/
               |
services     output/  config/  updates/
               |
backends     capture/  recording/
               |
seam         platform/  (base/, linux/, hyprland/, windows/, darwin.py)
               |
OS           D-Bus portals, GNOME Shell, X11 tools, Win32, WinRT, QtMultimedia
```

`i18n/` stands beside every layer rather than in one: any of them may pass
its text through `tr`. It imports nothing of snipux's but `config`, once, for
the language setting.

Dependencies point **down**. A view may use the model and the backends; the
model may not know about views; nothing below `app` should import it.

| Layer     | Owns                                                               | Must not                                            |
| --------- | ------------------------------------------------------------------ | --------------------------------------------------- |
| entry     | parsing the command line, the tray, the single-instance socket, deciding what a click *means* | draw anything beyond the tray                       |
| views     | painting and input; reporting what the user did                    | decide destinations, touch the filesystem directly, read `sys.platform` |
| model     | annotation data, undo/redo, text finding, flattening to an image   | import a view or `app`                              |
| backends  | turning "give me a frame / start recording" into pixels or a file  | assume one frame per session; stop at the first failing backend |
| seam      | every question whose answer depends on the OS                      | be bypassed                                         |

### `snipux mcp`

`mcp/` is a second way in, beside `app/`: an MCP server an AI tool starts and
talks to over stdin and stdout (docs/MCP.md). `app.entry` hands it the launch
before anything else touches the console, and it is a process of its own --
never the resident, never forwarded to it. Its JSON-RPC (`protocol.py`,
`toolbox.py`) knows no Qt; its tools (`tools/`) use the backends, `backdrop`,
`shapes` and the OCR behind `platform.current`, as the app does. It still grabs
the desktop once per screenshot and cuts the answer from that frame. What it
writes goes on the Recent list through `config.add_recent_capture`, the call
the app's saves make. It never shows a window: `open_in_editor` sends a file to
the resident with the open request `snipux PATH` sends, or starts snipux
detached with the path when there is no resident. What only the resident can
do, it asks the resident for over the same socket, starting one when there is
none: `copy_to_clipboard`, since a clipboard dies with its owner, and
`ask_user_to_snip`, which is a snip in the resident's own overlay -- still one
grab, selection on the frozen frame -- answered on the line it was asked on
(`app/ask_line.py`). The recording tools drive the player's own `Edit`,
`CuttingSilence` and exporters with no window (`mcp/tools/cutting.py`).

### Views report, the controller decides

`flowbars`, `chooser` and the rails emit what was clicked; `app` decides whether
that is Copy, Save, Open, Pin or Record, and what happens afterwards. Keep it
that way: a destination decided inside a view is a destination that cannot be
changed from Settings.

### Backends and registries

`capture/` defines `Frame`, `CaptureBackend` and `BackendRegistry`.
`recording/` mirrors it with `RecordingBackend` and `RecorderRegistry`. A
registry tries backends **in order**, collects every failure, and reports them
together if none works. One broken backend never hides the next.

Which backends a platform may even try is decided by
`platform.current.build_capture_registry()` / `build_recording_registry()`, not by the
backends themselves.

### The platform seam

`snipux/platform/__init__.py` defines the `Platform` ABC and picks the
implementation. `linux/` adapts `setup_desktop`; `windows/` is a full
implementation (COM `IShellLinkW` shortcuts, `RegisterHotKey`, capture
exclusion, QtMultimedia recording); `darwin.py` raises
`UnimplementedPlatformError` naming the platform and the operation.

A new OS should need changes only here. If it needs one anywhere else, that
is worth raising in the issue: it usually means something downstream of the
frozen frame has picked up a platform assumption.

## Where code lives

`CLAUDE.md` ("Layout") has a line per package. Each is a vertical slice: what
a feature needs sits together, and its `__init__.py` names what others may
import. Inside one, painting, input, state and side effects are different
files, and the window that opens it only wires them.

## Rules that are easy to break

- **Only `platform/` reads `sys.platform`.** Anything else asks
  `platform.is_windows()`, `platform.is_linux()` or `platform.os_name()`, or
  better, a `platform.current` operation. Those helpers are defined above
  `current = _select()` so `capture` and `recording` can use them
  despite the import cycle.
- **Views don't import `app`.** Clipboard and save helpers live in
  `output/`, below the views.
- **Starting up loads no window.** `app/` imports the overlay, the editors
  and Settings in the functions that open them, and `app/preloading.py` loads
  them a moment after the tray is up. One import at the top of a file there
  undoes it, and `test_app_entry.py` says so.
- `shapes` imports `capture` for `Frame`, which its renderer takes. That is a model using a lower layer's data type, and allowed.

## Known drift

Where the code does not yet match the rules above. Each is a refactor
ticket, not a precedent: do not add to one, and take an entry off this list
in the change that fixes it.

`config/` owns `config.json`, and `setup_desktop` re-exports it. The entry
layer and `settings/` are its intended callers. The backends and the model do
not import it: a recorder is handed what it needs as
`recording.RecordingOptions`.

- **Views read settings themselves.** `overlay/` does it most, for remembered
  choices; `watermark.py`, `review/`, `pin.py` and `player/` a few times each.
  The rule is that the controller reads a setting and hands it to the view.
- **Views write files and pick where.** `review/`'s Save and Save As call
  `QImage.save()` and `mkdir()` themselves instead of going through `output`;
  `pin.py` chooses the folder; `player/` runs its exporters.
- **`setup_desktop` imports `handoff.py`**, an entry-layer module, for the
  socket name and the request bytes the two Hyprland shortcuts write directly.
- **`output` imports `setup_desktop`** for the filename pattern.
- **Tests reach into privates** of the toolbar, the popovers and the chooser.

## Security and privacy

- **Almost no network.** The only socket in normal operation is a local
  `QLocalServer`, so a second `snipux --snip` hands its request to the
  running one. What reaches the internet is `updates/`: a check against
  the GitHub Releases API, at most once a day plus whenever the tray asks,
  and the release file itself only after the user clicks Update, or runs
  `snipux --update` from an AppImage. Nothing is installed without a
  click. The other is `pro/`, and only once Snipux Pro is switched on
  (`pro.switch.ENFORCED`, off today) and someone enters a key: Lemon
  Squeezy's License API is sent the key and the computer's name to
  activate, the key and its instance id to check it -- at most once every
  30 days, in the background, never at startup -- or to free it.
- Pixels leave memory only when the user chooses Copy, Save, Pin or Record,
  or when an AI tool the user added `snipux mcp` to asks for a screenshot.
- OCR (Hide sensitive) runs on the device. On Windows the image goes to a
  temp file that PowerShell reads through `Windows.Media.Ocr`; on Linux to
  temp files a system `tesseract` reads. Both are deleted afterwards.
- Screenshots and recordings are user content: never log them, never put them
  in test fixtures or bug reports without the user's say-so.
- See `docs/PLATFORM-CAPABILITIES.md` for every OS facility snipux touches.
