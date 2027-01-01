# Features

The living list of what snipux does and what it might do next. It is a
planning document, not a promise. What *shipped* and when is in
`CHANGELOG.md`; the working plan and settled decisions are in `TODO.md`.

An idea becomes a GitHub issue -- and so something Tugboat can pick up --
only once its scope, acceptance criteria and how to verify it are clear.

## Statuses

- `done` -- shipped and verified
- `dev` -- merged to `dev`, not yet released to `main`
- `now` -- an open issue being worked
- `next` -- likely after the current batch
- `later` -- wanted, deliberately deferred
- `idea` -- worth discussing, not committed
- `declined` -- not doing it, with the reason

## Capture

- [x] `done` Region, window, full screen, last region
- [x] `done` Active window (A) and Full screen following the pointer across monitors
- [x] `done` Browser mode: the page area of the browser in front
- [x] `dev` Scroll mode: one tall picture of anything longer than the screen, in any program, while you scroll it (Windows, X11, Hyprland)
- [x] `done` Delay before capture, chosen on the chooser row
- [x] `done` Hide sensitive: black out passwords and keys found by OCR (Windows; Linux with a system tesseract)
- [x] `done` Nudge the selection with the arrow keys
- [x] `done` Open an image you already have (`snipux shot.png`, or drop it on the review window)
- [ ] `now` Find the page inside a browser window on Linux X11 (#81, needs a real desktop)
- [x] `declined` Scrolling the page for the user, as 0.4 did: it needs to know the program, and pages that redraw as they scroll broke it
- [ ] `later` Scrolling sideways
- [x] `dev` Copy text, and QR codes, from anywhere on the screen
- [x] `dev` Measure anything on the screen
- [x] `dev` Record steps: a picture at each click (Windows, X11, Hyprland) or by hand, as a how-to guide
- [x] `dev` Draw on the live screen, for a call or a recording: pen, highlighter, arrow, box, ellipse; marks fade like a laser pointer, or stay

## Annotate

- [x] `done` Pen, highlighter (snaps to text), rectangle, ellipse, line, arrow, text, numbered steps
- [x] `done` Per-tool style: colour, fill, solid/dashed/dotted
- [x] `done` Blur, pixelate and solid redaction
- [x] `done` Watermark, text or image
- [x] `done` Watermark text colour, font, and an optional background box
- [x] `done` Undo/redo shared by overlay and review
- [x] `done` Select, move, resize, restyle and retype a mark in the editor
- [x] `done` Callout: a box with a tail and words in it
- [x] `done` Spotlight: dim everything but one region
- [x] `done` Eyedropper: pick a colour off the frozen frame
- [x] `dev` Point a callout at something, then place its words (#105)
- [x] `dev` Stamps: a check, cross, star, warning, question, info, heart, thumbs up
  or pointer, or a NEW/FIXED/BUG/TODO/OK/NO badge, with a click or a drag
- [x] `done` Keep the eyedropper's loupe clear of the bar
- [x] `declined` Crop as a shape -- it only drew a dashed box; crop by reselecting

## After a snip

- [x] `done` Copy, Save, Open (review window), with the choice remembered
- [x] `dev` Finish with both: save the file and copy it in one go
- [x] `dev` Save screenshots as PNG or JPEG, with a JPEG quality setting
- [x] `done` Instant saves, filename patterns, save folder
- [x] `done` Pin a snip on top of the screen (on Wayland, Hyprland only)
- [x] `done` Recent captures in the tray menu
- [x] `done` Recent copies in the tray: the last copies, in memory only
- [x] `done` Recents as the clothesline or as a stack the height of the screen
- [x] `done` Clothesline: copies and saves hung over the monitor in use, to look
      at, copy again, edit, float on screen, save or delete (Show recents in the tray menu)
- [x] `dev` Recents grid view with filters, the last 100 captures, pinning one to
      keep it, and undo after deleting
- [x] `done` Edit an image or a recording from the tray
- [x] `done` One editor window over every open screenshot and recording, with
      open and recent files as thumbnails beside it (#107): `snipux FILE` by
      type, `--editor`, Open… and drag-and-drop, a launcher entry and "Open
      with" on Linux and Windows
- [x] `done` The same tools, in the same place, for a screenshot and a recording,
      with nothing to press first; crop a screenshot too
- [x] `dev` Backdrop: a background, round corners and a shadow in the image editor
- [x] `dev` Search, join and drag out of the recents
- [x] `dev` Compare two of the recents: every change boxed, over the newer one
      or side by side
- [x] `done` Read text on Linux with a system tesseract (#92): optional, found on `PATH`, never installed by us
- [ ] `idea` The stills destination model -- open product question, see TODO.md

## Record

- [x] `done` Record a region, window or screen (GNOME Screencast on Linux, QtMultimedia on Windows)
- [x] `done` The image editor's tools on a recording, for the whole clip or
  part of it
- [x] `done` Cut pieces out of the middle of a recording
- [x] `dev` Play stretches of a recording 2×, 4× or 8× faster, in the preview and every export
- [x] `dev` Cut silence: every pause over 1.5 s, cut as one undoable step, with no ffmpeg needed
- [x] `done` Crop a recording
- [x] `done` Player with trim, and export to MP4, WebM, GIF or a single frame (H.264 on Linux via a system `ffmpeg` when present)
- [x] `dev` Zoom in on part of a recording: by hand, or wherever was clicked (Windows, X11, Hyprland), with the clicks and shortcuts shown
- [x] `dev` Hide sensitive in a recording: passwords, keys and card numbers blacked out while they are on screen (Windows; Linux with a system tesseract)
- [x] `done` Frame rate, cursor and destination settings
- [x] `dev` Fast recorder on Windows: where a system ffmpeg can encode on
      the graphics card (NVIDIA, AMD or Intel, each tried for real), the
      screen is grabbed with Desktop Duplication and encoded on the card --
      the chosen frame rate (30, 60 or the monitor's own) and the pointer on
      or off, for recordings and instant replay alike. Settings ->
      Recordings says which recorder will record; without ffmpeg the Qt
      recorder records as before, at about 30 frames a second. Untested on
      a real PC (docs/design/fast-windows-recorder.md)
- [x] `dev` "Match the monitor" frame rate for recordings and instant replay,
      on every recorder
- [x] `done` Land a recording as GIF without opening the player
- [x] `done` Pause and resume (Windows)
- [x] `done` Pause and resume on Linux, with a system ffmpeg (#93)
- [x] `done` Record the mouse, or not, from the record bar as well as
      Settings (Linux, and Windows with the fast recorder; Windows' Qt
      recorder has no cursor option)
- [x] `done` Microphone audio in recordings (Windows)
- [x] `done` System sound in recordings (Windows), through WASAPI loopback
- [x] `done` System sound and mic on Linux, with a system ffmpeg
- [x] `dev` Mic and system sound at once, saved as separate tracks the
      recording editor can split: gpu-screen-recorder, GNOME (with a system
      ffmpeg) and Windows (mixed in snipux; the separate tracks need a system
      ffmpeg, without one the file has the mix alone). Windows untested on a
      real PC
- [x] `dev` Camera bubble: your camera in a round, movable bubble in the
      recording, mirrored, in three sizes (may be covered by other windows on
      Wayland, which chooses where it opens)
- [x] `dev` Instant replay: keep the last 30 s to 60 min of the screen and
      save it after the fact, from a shortcut or the tray, the whole screen
      or cut to the window in front (gpu-screen-recorder's replay mode;
      GNOME and Windows record 20-second pieces and join them with a system
      ffmpeg). Off by default; untested on real hardware
- [ ] `next` Voice commands: "Snipux, record that" to save an instant
      replay and "Snipux, snip that" to take a snip, without touching a key.
      Needs an on-device speech recogniser that adds no dependency; nothing
      is built

## Desktop integration

- [x] `done` Tray app, start at login, one-command setup and removal
- [x] `done` Global shortcut (Ctrl+Alt+S), rebindable in Settings
- [x] `dev` Print Screen on its own as a shortcut, the one key that needs
      nothing held; the clash check says what already has it
- [x] `done` Record shortcut (Ctrl+Alt+R): the overlay opened on Record; rebindable, or off
- [x] `done` Recents shortcut (Ctrl+Alt+H): opens it and puts it away; rebindable, or off
- [x] `dev` Shortcuts for copying text (Ctrl+Alt+C), drawing on the screen (Ctrl+Alt+D), measuring and recording steps (none by default)
- [x] `dev` Accent colour: one of several, or the desktop's own
- [x] `dev` Settings in six sections, with search and every change applied at once
- [x] `dev` Seven languages: English, Spanish, Brazilian Portuguese, German, French,
      Japanese and Simplified Chinese; the system's by default, or chosen in Settings
- [x] `done` Fast shortcut handoff to the running instance
- [x] `dev` A short tour on the first launch that shows the shortcuts you have;
      again from the tray or Settings
- [x] `done` Standalone Windows exe that installs itself on first run
- [x] `done` `snipux --update`
- [x] `dev` Settings to turn off the daily update check, and the "Copied" and
      "Saved" notifications (errors still show)
- [x] `done` Crash log instead of a silent exit
- [ ] `now` An MCP server, `snipux mcp`, so AI tools can take screenshots,
      record, read text, annotate and beautify, put what it makes on the
      Recent list and open it in the editor ([MCP.md](MCP.md)); ask the user to
      snip something to show it, copy to the clipboard, and trim, cut the
      silence out of and export recordings. Not yet tried on a real screen
      with a real AI tool, nor on Windows
- [ ] `dev` Send feedback (tray's Help and Settings): the feedback page on
      snipux.com opened in the browser with the version, OS and system filled
      in (in the URL's fragment, so no server log holds them), logs only if
      the user says yes; snipux sends nothing, and no GitHub account is needed
- [ ] `dev` Report this crash: the notice an unexpected error puts up opens the
      same page as a bug report, with the end of the crash log in it
- [ ] `dev` A daily count of the people using snipux: one GET a day to
      snipux.com naming the version, OS, update channel and kind of install,
      nothing else; Settings → General, "Count me as a user", on by default
- [ ] `dev` Issue forms on GitHub for a bug and for an idea, and Questions and
      chat sent to Discussions
- [x] `done` Windows installer, shipped beside the portable exe rather than
      instead of it (docs/releasing.md)
- [ ] `next` `winget install snipux` -- the manifests render
      (packaging/winget/) but have never been submitted to winget-pkgs
- [x] `done` A `.deb` and an AppImage, built and attached for every release
- [x] `done` "Check for updates" in Settings and the tray, and every few hours by itself --
      installing is asked for, never automatic
- [ ] `dev` An update window: found, downloading with a bar, installing, done
- [ ] `dev` The AppImage updates itself from the tray's Update item (and
      `snipux --update`): verified against the release's SHA-256, replaced
      in place, previous version kept as a `.bak`, restarted
- [ ] `dev` Installed only by the installer, AppImage or `.deb`: a pip install
      is told once to switch, and a copy run from its source folder to
      `git pull`
- [ ] `dev` The portable `snipux.exe` updates itself from the tray's Update
      item: the verified download waits for the old version to quit, installs
      itself, and puts the old one back if it does not start. Not yet watched
      on Windows (TODO.md)
- [ ] `dev` Nightly builds: `dev` built every night into the same downloads
      as a release and published as a pre-release, the newest seven kept
      (docs/releasing.md). Settings -> General -> Updates: Stable (the
      default) or Nightly, which offers whichever is newer. The workflow can
      only run once it is on `dev`; not yet run for real
- [x] `declined` Code signing -- recurring cost out of proportion for a free tool, for now (docs/releasing.md)

## Snipux Pro

- [ ] `dev` Snipux Pro: a key, bought through Lemon Squeezy, unlocks Instant
      replay, the AI tool (`snipux mcp`), Record steps, zoom, cut silence and
      speed-up in the recording editor, Hide sensitive in recordings, and
      Backdrop. Everything else stays free, and there is no trial. Built and
      behind a switch that is off, so nothing changes until launch
      ([design/pro-licensing.md](design/pro-licensing.md)). Not yet tried
      against the real Lemon Squeezy API

## Platforms

- [x] `done` Linux: Ubuntu 22.04+, GNOME, Wayland and X11
- [x] `done` Windows 10 2004+ / 11
- [ ] `later` macOS -- out of scope for 1.0; the seam exists, and a port needs a real Mac for Screen Recording and Accessibility permissions
- [ ] `now` KDE Plasma 6, Wayland and X11: KWin's screenshot service, window mode through a KWin script, the shortcuts in KDE's own shortcut service, gpu-screen-recorder including the Flatpak, pins placed by KWin -- tested only with fakes until watched (docs/design/kde.md)
- [ ] `later` Verified on other Linux desktops (KDE on a real screen, Sway, Hyprland)

## Ideas

Add new ideas in this form:

```markdown
- [ ] `idea` Short name -- the problem it solves; constraints or open questions
```

## Planning rules

- Keep this file about capabilities and decisions, not implementation steps.
- Implementation-ready work is a GitHub issue, not a checklist here.
- Don't pull a `later` item forward because it is convenient.
- Record an expensive-to-reverse decision in TODO.md's "Decisions" section
  (or a design note under `docs/design/`) before building on it.
- When something ships, tick it here and write the user-facing line in
  `CHANGELOG.md`.
