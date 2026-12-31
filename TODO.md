# Plan notes and settled decisions

What is queued lives in `docs/IMPLEMENTATION-PHASES.md`, what exists and
what is next in `docs/FEATURES.md`, and open work is a GitHub issue. This
file holds what none of those can: why things are the way they are, the
decisions already made, and how to pick up the parts that need a person.

**Work lands on `dev` by pull request; `main` moves only on a release.**
1.0 targets Linux and Windows; macOS is out of scope for now.

One thing is worth knowing before the next red run on Windows: **the
offscreen QPA plugin enumerates zero fonts there.** Linux finds them
through fontconfig; Windows has no fontconfig and nothing tells the plugin
where to look, so `QFontDatabase.families()` comes back empty. That fails
quietly -- `QFont` resolves to a null family, `drawText` paints nothing at
all, and `QFontMetrics` reports one advance of exactly the pixel size for
every character. Any assertion about text fitting a box is then measuring
a fiction. `tests/conftest.py` defaults `QT_QPA_FONTDIR` to
`C:\Windows\Fonts` on win32 to fix it (and only on win32: on Linux it
would narrow a working fontconfig database to one directory).

Three locked handoffs are built: `docs/design/flow/` (the capture flow and
recording bars), `docs/design/bars/` (the chooser and stills bar, which
replaced the flow handoff's) and `docs/design/player/` (the recording player
and trim editor). What was built differently, and why, is in each
directory's `divergences.md` -- read those before "fixing" anything back to a
handoff.

The export/H.264 question is **settled** -- see "Export: decided" below.

## The repository is public, MIT, and installed with one command

Done 2026-09-02. The repo was private with no `LICENSE` file at all, while
`pyproject.toml` and the README both claimed MIT -- so nothing actually
granted anyone rights. `LICENSE` exists now and the repo is public.

The install story was the git install until 0.6.0; since then it is
**PyPI**: `pip install snipux` (or the one-line installers), then
`snipux --setup`. Pushing a `v*` tag publishes to PyPI through
`.github/workflows/release.yml` with trusted publishing -- no token stored.
`docs/releasing.md` has the procedure.

Windows ships both `snipux.exe` and `snipux-setup-<version>.exe` on the
Releases page, both unsigned, and the installer is what `winget install
snipux` fetches. Smart App Control still blocks unsigned installers outright,
which is why the portable exe is published alongside rather than retired; a
trusted certificate is still a few hundred a year plus a hardware token.
`docs/releasing.md` has the reasoning.

Since 1.0.1 the same tag also builds a `.deb` and an AppImage on an Ubuntu
runner and the exe and installer on a Windows one, and attaches all of them --
nothing is built by hand any more.

**A drift found while doing this, worth knowing:** the default shortcut has
been `Control+Alt+S` on *both* platforms since the Settings handoff landed
(`tokens.SHORTCUT_DEFAULT`, 23cc27e, 2026-08-25), but every document, several
`--help` strings and the messages `unbind_gnome_shortcut()` prints still said
Super+Shift+S. A user who removed Snipux was told "Removed the Super+Shift+S
shortcut" about a binding that was never set. All of it now says what the code
does, and `docs/super-shift-s-gnome.md` became `docs/gnome-shortcut.md` since
the filename was the most misleading part. The rationale is recorded there:
Windows' `RegisterHotKey` refuses Win+Shift+S outright, so one combination on
both platforms beats two.

## Windows has now been watched, and region recording was broken

Run for real on Windows 11 on 2026-08-27, against the merged main.

**Region recording produced a 0-byte, unplayable file -- 0 runs out of 3
-- while full screen managed 3 of 3.** `_crop_frame()` built its output
format with `QVideoFrameFormat(size, pixel_format)`, which leaves
`streamFrameRate()` at 0. The encoder builds its output type from the
*first* frame it is handed, and Media Foundation's H264 encoder refuses a
type whose frame rate is 0: "could not set output type (80004005)" ->
"Could not initialize encoder" -> a recorder that dropped itself from
`RecordingState` to `StoppedState`. The source format's rate is carried
onto the crop now, and region measures 5.866s of video for 6.001s of wall
clock (0.977x -- no SNX-125 regression).

`setVideoFrameRate()` on the recorder did **not** cover this: it is only
called once `_RegionCropWorker` has 15 arrivals to average, long after the
encoder has had to commit. That race is why the failure was intermittent,
and it produced the most misleading evidence of the week -- a size sweep
"proved" 640x360 broken and 1280x720 fine, then proved the exact opposite
when the same sweep ran in reverse order. Nothing about the sizes
mattered; only what ran first did. **A sweep that varies one thing still
has to be run in more than one order.**

`stop()` now raises on a failure reported after `start()` returned. Both
start paths only ever checked for a *synchronous* failure, so this entire
fault went unreported: `start()` returned happily, the HUD counted up over
a recording that did not exist, and the toast named a file nobody had
written. `_stop_recording()` in app.py already catches and reports a
raising `stop()`, and already declines to land a file when one raises, so
this needed no app-side change.

Two smaller Windows faults, both fixed:

- `--list-backends` reported capture backends only -- no way to ask
  whether the machine could record at all, which on Windows is a
  single-backend yes/no question.
- `build.ps1` printed "Built ..." after a **failed** build.
  `$ErrorActionPreference` does not apply to a native executable's exit
  code, and python and pyinstaller are both native. Observed for real:
  PyInstaller died with "Access is denied" on `dist\snipux.exe` (a running
  snipux was holding its own image open), the script reported success, and
  left the stale exe in place.

And one that was Windows-only by accident: 11 `GnomeScreencastBackend`
tests failed here while passing on Linux, because `os.path.isabs()` is
`ntpath.isabs()` on a Windows dev box and since Python 3.13 that calls a
drive-less `/tmp/out.webm` **not** absolute. The check asks `posixpath`
now -- the answer comes from GNOME Shell and is a POSIX path whoever reads
it. Same family as SNX-126: a test that passes or fails by what the
machine running it happens to be.

**Still open on Windows:** the recording pill's placement was reported as
"doesn't stay stuck to the top". `_place_recording_hud` was run against a
real three-monitor layout (one of them at y=-1440) and every case lands
correctly top-centre of the right monitor, *except* the documented
fallback: a region covering the top-centre strip pushes the pill below the
recorded area, which on a 1440p screen is several hundred px down. That is
by design -- it keeps the pill out of the recording -- but it is what a
user reads as broken, and it is unresolved whether the report was that
case or a genuine bug.

Two things have changed under this since it was written. The recorder no
longer always captures the primary screen (job 1 below is done), so "any
non-primary monitor is a guaranteed-unfilmed home for the pill" is no
longer true -- the recorded screen is now whichever one the region is on.
And job 2 is built: on Windows the bar is marked
`WDA_EXCLUDEFROMCAPTURE`, which if it holds against Qt's capture means the
fallback this complaint is about **is not needed on Windows at all** --
the pill could stay top-centre, over the region, and still be absent from
the file. Do not make that change until someone has watched a recording
and confirmed the affinity actually works: if it does not, a pill placed
over the region is filmed, which is worse than a pill in an odd place.

Also still true: `_screen_for()` treats `geometries[0]` as the primary
screen for a full-screen recording, which `QGuiApplication.screens()` does
not actually guarantee.

## The capture flow: what is built, and the one thing left

The recording side of `docs/design/flow/` is built and driven end to end
on real GNOME. The stills side has rule 3 and nothing else from this
handoff.

**Built:** the recording bar (`flowbars.py`) with its four states, its
delay and audio dropdowns, the countdown numeral inside the region, the
red outline and live scrim around what is being filmed, cross-monitor
placement so a full-monitor recording still has a visible Stop, Window
recording, and the stills bar's action group leading the bar and carrying
the accent.

**Verified live**, not just in the suite -- which caught nothing that
mattered here. Twelve faults were found by using the app, every one of
them invisible to 1,500-odd passing tests: a bar shown behind a fullscreen
overlay for want of `Qt.WindowType.Tool`, a scrim whose panels were
present, sized, coloured and painting nothing, Enter copying a screenshot
of a region about to be recorded, Full screen filming all three monitors,
and the capture hotkey starting a recording rather than opening a snip.
**Photograph the screen before believing a UI change works.**

A full run, end to end: arm on a region, reframe it to 1100x560 with the
handles, record, stop. The file is 1100x560 -- the reframed size, not the
dragged one -- 2.96s, landed where the toast said, with the finished bar
carrying "0:02 - 0.2 MB - webm".

**The player is built.** `snipux/player.py` is the window a recording
opens into: playback, a 96px rail with a decoded filmstrip and a real
waveform, in/out handles with a plain-language readout, mute-as-a-track
-decision, and export. Record mode's third destination, `open`, now
exists and is wired from the chooser through `_land_recording`.

Verified against a real GNOME recording, not just the suite: the window
opens on a poster frame, all 16 filmstrip cells decode, and a 1.0s-2.5s
trim exported to 1.527s / 43 frames / 900x400, measured with `ffprobe`.

### Export: decided, and the H.264 problem is solved

**Decision taken: use the system `ffmpeg` when there is one, keep the Qt
pipeline as the fallback.** It is not a dependency -- nothing imports it,
nothing installs it, and every export works without it one codec down --
so it does not spend the "fourth dependency" CLAUDE.md guards.

What settled it: **the same machine's system ffmpeg encodes H.264 through
`h264_nvenc` without complaint**, while Qt's NVENC probe fails on that
identical hardware. The bundled FFmpeg has no software x264 at all (LGPL
build; x264 is GPL). So the capability was there the whole time and only
Qt could not reach it. With ffmpeg present all four formats work; without
it, MP4 degrades to MPEG-4 Part 2 and the row says so, and GIF and trimmed
WebM grey out with their reason.

Measured end to end on a real GNOME recording, 1.0s-2.5s: **h264 High,
yuv420p, 982x680, 30fps, 45 frames, exactly 1.500s, 61KB**. Two real bugs
found by measuring rather than trusting the exit code, both now tested:
libx264 refuses an odd width (a dragged region is odd about half the
time), and GNOME's `r_frame_rate=1000/1` is a timebase, not a frame rate --
believed, it turned 31 frames into 1,455 and the file into 370KB.

Full reasoning in `docs/design/player/divergences.md`.

### The stills destination model -- still open, still a product question

`AFTER_CAPTURE` (`instant`/`edit`/`review`) still has to become the
handoff's `Copy`/`Save`/`Open`. The *record* side made this move in this
pass and now offers all three. The stills side did not, because it is the
side where the change:

- rewrites values already persisted in the user's config, so it needs a
  rename map like `_AFTER_CAPTURE_RENAMES` already is for `clip`/`file`;
- touches the Settings pane's radio cards, the chooser's rows and
  `_commit_selection`'s outcome branch at once;
- **drops a path that exists today.** `instant` finishes the snip with no
  overlay at all, and the handoff has no equivalent: every capture lands
  on the stills bar and fires its destination from there. `edit` likewise
  stops being a destination and becomes the thing that always happens.
  Whether the no-overlay path survives as a separate toggle -- "finish
  without showing the toolbar" -- or is dropped is a product question.

What was fixed meanwhile: `_sync_bar_destination` mapped `edit` to the
Copy face through a `.get` default, so the most common setting reached its
face by accident. It is now spelled out with the reason.

## The record shortcut: to test by hand

Built against fakes only (`--record`, Ctrl+Alt+R): no real overlay, Hyprland,
GNOME or Windows desk has run it, nor has the check of Omarchy's defaults met
a real Omarchy. `docs/screenshots/settings.png` does not show its section yet.

On Omarchy/Hyprland:

1. `snipux --setup` reports binding Ctrl+Alt+R, or says the key is taken and
   was left alone. `~/.config/hypr/bindings.lua` holds both blocks, and a
   `bindings.lua.snipux.bak*` backup was made.
2. Press Ctrl+Alt+R: the overlay opens on Record with no rectangle selected,
   even with Last region on.
3. Drag a region: armed, not captured. Press Record, then stop it with either
   shortcut.
4. Ctrl+Alt+S, then Ctrl+Alt+R while that overlay is open: the same overlay
   flips to Record.
5. Ctrl+Alt+S on its own afterwards opens on stills again.
6. During a scrolling screenshot, Ctrl+Alt+R is Done, as Ctrl+Alt+S is.
7. In Settings change the record shortcut and Save: only the record block in
   `bindings.lua` changes.
8. Swap the two shortcuts in Settings and Save: both work, one block each.
9. Clear and Save: the record block is gone, the snip block untouched, and
   Ctrl+Alt+R does nothing.
10. Set both fields to one combination and Save: refused, nothing written.
11. `snipux --setup --record-shortcut off`, then `snipux --setup`: still off.
12. `snipux --remove` takes out both blocks and leaves every other line.
13. Start an install that predates this without `--setup` or saving Settings:
    `bindings.lua` is not modified. Open Settings and press Save with nothing
    changed: the key is bound.

On GNOME: the same, with the `snipux-record` slot under Settings, Keyboard,
Custom Shortcuts in place of the Hyprland block.

On Windows: steps 2 to 10. A layout with AltGr fires it on AltGr+R, as the
note in Settings says.

## The fast Windows recorder -- none of it has run on a real PC

Built on 2026-12-12 (docs/design/fast-windows-recorder.md) and tested only
against a faked ffmpeg: no card, no driver and no real ffmpeg has ever seen
these command lines. Every line below is unwatched:

1. **The probe.** With the ffmpeg the installer and the portable exe now
   carry (an LGPL BtbN 9.1 build in `_internal\ffmpeg\`; check it is the
   one used, not one on the PATH), Settings -> Recordings names the card within a few seconds ("Fast
   recorder: NVIDIA graphics card"); without one it says "Standard
   recorder". How long the probe takes, and whether its five-frame trials
   flash anything on screen.
2. **Each vendor's chain.** NVENC straight off `ddagrab` is ffmpeg's own
   example; AMF taking the BGRA D3D11 texture straight, and the QSV chain
   `hwmap=derive_device=qsv,format=qsv,vpp_qsv=format=nv12`, are not known to
   work. A failing trial falls back, so the symptom is only "Standard
   recorder" or the next vendor named.
3. **60 fps really.** `ffprobe` a recording at 60 and at Match the monitor
   on a 144 Hz screen; watch Task Manager's GPU "Video Encode" graph and
   the CPU while recording.
4. **Regions and monitors.** A region on a second monitor left of the
   primary, at 125 % and at 150 %: the one framed is the one recorded
   (`dxgi_outputs.py`'s vtable slots are from the headers, never called). A
   laptop with two graphics cards, and a monitor on the second card (it
   should fall back to the Qt recorder).
5. **The pointer.** "Record the mouse" is live with the fast recorder; on and
   off both do what they say.
6. **Stop and pause.** `q` finishes every file; a pause of ten seconds
   leaves the two halves joined, no frozen frame, sound in step.
7. **Sound in step.** Clap on a video with System, then Mic, then both: the
   end-alignment is meant to leave it out by about a frame. Half an hour:
   no drift. Both sounds: three tracks, and the editor splits them.
8. **Instant replay.** One ffmpeg writing 20-second pieces, the oldest
   going; save the last 30 s, save again, record something while it runs
   and save after; Settings' smaller resolution on ffmpeg 8 (`scale_d3d11`)
   and on 7 (records the monitor's own size).
9. **Crash leftovers.** Kill snipux mid-recording: the next launch recovers
   the piece and tidies the progress and log files.

## Windows: four jobs -- 1, 2 and 4 are done; 3 needs a human

Written up from the Linux side on 2026-08-28 and worked on the Windows box
the same day. Jobs 1, 2 and 4 are built and measured. **Job 3 cannot be
done from a terminal at all** -- it is watching the flow with your eyes,
and it was the only one left until job 5 (below, added 2026-10-23) listed
what the Hyprland work found that Windows has not yet been asked about.

### 1 · The recorder always records the primary screen -- FIXED

`WindowsRecorderBackend._start_region` opened with
`screen = QGuiApplication.primaryScreen()` and mapped the requested rect
against *that* screen's geometry and DPR, so a region dragged on a
non-primary monitor was cropped out of the primary one -- and, once "Full
screen" became an ordinary rect rather than None, full screen on a
non-primary monitor recorded the primary monitor.

`_screen_for_rect()` now answers `QGuiApplication.screenAt(rect.center())`,
falling back to `primaryScreen()` when that is None (a centre in the dead
space between two staggered monitors). `QScreenCapture.setScreen()` is
pointed at it *before* `setActive(True)` -- an already-active capture is
delivering the default screen's frames, so aiming it afterwards leaks a
few of the wrong monitor into the file -- and the crop is mapped through
that same screen's geometry and DPR. Those two must agree; pointing them
at different screens is exactly what the bug was.

`_start_full_screen` (`rect is None`) still leaves `QScreenCapture` on its
default screen. There is nothing to locate without a rect, and no UI path
reaches it any more.

**Still worth doing with your eyes:** record a region on your second
monitor and look at the file. Four tests cover the arithmetic, including
the crop being taken out of the recorded screen rather than the virtual
desktop, but none of them can see a real second monitor -- offscreen QPA
gives exactly one screen, so the multi-monitor case is assembled from
stand-ins.

### 2 · Let the bar sit anywhere: WDA_EXCLUDEFROMCAPTURE -- BUILT, UNVERIFIED

`Platform.exclude_from_capture(widget)` is a new operation on the seam. It
defaults to False -- "this platform cannot" -- and Linux keeps that
default, introspected rather than assumed:
`org.gnome.Shell.Screencast`'s `ScreencastArea` takes `draw-cursor` and
`framerate` and nothing else, and it captures the composited output.

`WindowsPlatform` implements it as
`SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` -- `0x00000011`,
*not* the older `WDA_MONITOR` (`0x1`) one bit away, which blanks the
window to black in the capture instead of removing it. There is a test
asserting the constant for exactly that reason. Failure is a returned
zero rather than an exception, so the result is returned rather than
assumed, and a widget with no native handle is left alone.

It is called on each of `RegionFrame`'s strips, and on the recording bar
twice: once **before** it is shown (`BarHost.go_live`; `winId()` realises
the native window) and again after. Elsewhere callers still place chrome
as if this did not exist, because on every other platform it answers False.

**Since 2026-12-13 the bar leans on it.** Reported from the owner's PC:
a full-screen recording of World of Warcraft (Windowed (Fullscreen)) with a
second monitor above the primary had no Stop anywhere they were looking --
the bar went to the other monitor, and on one monitor it is not shown at
all. Now, where the affinity takes, the bar goes beside the region if
there is room and otherwise top-centre of the *recorded* monitor, over
what is filmed (`placement.place_over_recording`), and is never sent to
another monitor or taken down. Each tick it is put back in front of other
always-on-top windows without being activated
(`Platform.keep_on_top`, `SetWindowPos(HWND_TOPMOST, SWP_NOACTIVATE)`),
since a borderless game can be always-on-top too. Where the affinity
refuses, today's placement stands. Both the record and the snip shortcut
stop a running recording (`RecordingFlow.takes_snip_request`), and the
notice shown when there is no bar now names the record shortcut.

**What is not known, and now matters more:** whether the affinity holds
for the recorders. `ddagrab` (Desktop Duplication) and Windows.Graphics.
Capture are documented to honour `WDA_EXCLUDEFROMCAPTURE`; Qt's
`QScreenCapture` is not known to. Whether `SetWindowDisplayAffinity`
takes on a window that is realised but not yet shown is not known either
(if not, the bar falls back to today's placement, no worse). To check:

1. Record a whole monitor with the fast recorder and with the Qt one (no
   ffmpeg on the PATH). The bar is at the top of that monitor; the file
   does not show it. If the Qt recorder's file does show it, that recorder
   must stop claiming the bar is kept out.
2. The same over WoW in Windowed (Fullscreen): the bar stays above the game
   through the whole recording, clicking in the game does not hide it, and
   the game keeps the keyboard.
3. Ctrl+Alt+R (or the snip shortcut) with the game focused stops it.

### 2b · Window mode over a full-screen game took another window -- CAUSE NOT CONFIRMED

Reported 2026-12-13 from the owner's PC (second monitor above the primary,
negative y): Window mode, click on WoW in Windowed (Fullscreen) on the
primary, and the recording was of "herdr", a window on the monitor above.
A region of the same area recorded fine. Every recorder records exactly the
rect the overlay hands it, and region and window picks go through the same
recorder code (`fast/area.py`, `crop.screen_for_rect`), so the wrong thing
was the **pick**: `WindowList.window_at` at the click returned a window
behind the game whose centre is on the monitor above. Nothing here can say
which of these did it without the real desktop, so all three are now
handled (`capture/geometry/windows.py`, `win32_window.py`):

- **The game was dropped as "larger than its monitor".** A window whose DWM
  frame reaches even a pixel past its monitor was dropped, so the click fell
  through to what lay behind. Now it is cut to its monitor
  (`on_its_monitor`). Likeliest if WoW's frame is offset off the monitor.
- **A click-through overlay in front of it.** Discord, Steam, NVIDIA and Xbox
  overlays are layered, click-through, topmost windows. Now skipped
  (`is_click_through`: `WS_EX_LAYERED | WS_EX_TRANSPARENT`), as Windows' own
  hit-testing skips them.
- **Snipux's own overlay.** Where monitors differ in scale it is a window per
  monitor, each exactly its monitor's size and in front of everything, and
  the hover list did not skip this process's windows (the browser and
  active-window lookups did). Now it does, by PID. This one cannot explain
  herdr on its own -- it would have given the whole primary -- but by the
  code it made every Window-mode pick on a mixed-scale desk the whole
  monitor (never seen: the development desk is all 100 %).

To check on the PC: hover WoW in Window mode -- the outline is the game's
monitor and the chip says "World of Warcraft", not "herdr"; record it and
the file is the game. If the chip still says another name, note which, and
whether WoW's monitor has a different scale from the other.

### 3 · Watch the flow end to end -- THE ONE THING LEFT

Only recording has been driven on Windows. Since then the whole
post-selection flow changed and none of it has run there:

- the overlay now **stays up** after a record selection is committed, so
  the region can be reframed, and closes when the backend starts;
- the bar has four states, dropdowns for delay and audio, and a countdown
  that goes *inside* the region;
- audio is a live control on Windows (`records_audio()` returns True
  there) and its menu has never been opened on a machine that can act on
  it -- nothing has ever verified that choosing one changes what is
  recorded;
- **System sound (WASAPI loopback) has never run on Windows.** The COM calls
  are tested against vtables built from the headers, and everything after
  them against a real `QMediaRecorder` on Linux. To try by hand, with System
  picked:
  1. play a video with clapping or speech, record a region of it for ten
     seconds, and check lips and sound agree;
  2. record five silent seconds, then start music: it must start where it
     did;
  3. pause for ten seconds in the middle of the music and resume: the file
     is the two halves, still in step;
  4. plug headphones in halfway, and pull them out again;
  5. disable every output in Sound settings mid-recording: it goes on silent
     and says so within three seconds; enable one again and the sound is back;
  6. set the output to 44.1 kHz, then to 5.1 or 7.1, under its Advanced
     settings, and record each;
  7. record for half an hour and check the sound has not drifted;
  8. with no output device at all, System is greyed with "No speakers or
     headphones found";
- **Both sounds at once has never run on Windows.** With the microphone and
  System both on, snipux hears the microphone itself through WASAPI
  (`platform/windows/microphone_sound.py`), mixes it with the computer's
  sound in Python and hands the mix to the recorder, writes each alone to a
  WAV beside the video, and on stop has a system ffmpeg put the two in as
  audio tracks 2 and 3. Tested against faked devices and a faked ffmpeg
  only. Nobody knows yet whether Qt's microphone id is the WASAPI endpoint
  id it is assumed to be. To try by hand, with both on:
  1. talk over a playing video for ten seconds: the file plays both, in
     step with the picture and with each other (clap on camera if you have
     one);
  2. with ffmpeg on the PATH, open it in the recording editor: there are two
     sound rows, the microphone and the computer, and muting each leaves the
     other; `ffprobe` lists three AAC tracks. No `.wav` is left beside it;
  3. without ffmpeg: one sound, the two mixed, and still no `.wav`;
  4. choose a microphone other than the default in the bar, and check it is
     that one that is heard; then unplug it mid-recording -- the recording
     goes on, and says the microphone's sound was partly lost;
  5. pause for ten seconds and resume: both sounds stay with the picture;
  6. record for half an hour: the voice must not drift from the lips, nor
     from the computer's sound;
  7. watch Task Manager while recording: the mixing should cost a few per
     cent of one core, and the window must not stutter;
  8. loud music and shouting together: clipped, perhaps, but no crackle or
     wrap-around;
- stopping leaves the bar up for six seconds with a summary and Discard;
- **pause/resume (#87) has never run against a real recorder.** Tests
  cover both paths with faked frames and a faked `QMediaRecorder`, but
  whether `QMediaRecorder.pause()` genuinely pauses on this box's Media
  Foundation build, and whether a paused-then-resumed region recording
  actually plays back with the paused time simply absent -- not a stutter,
  not a frozen frame -- needs a real file looked at, not a test double.

Cheap to eyeball while you are there: the frameless windows' new resize
borders (`WinWindow` asks `startSystemResize` first, which Windows
supports) and the whole player window.

### 4 · What the Linux work assumed about every platform -- CHECKED

**`snipux/__init__.py` disables hardware video encoding, globally --
and on Windows this changes nothing. Measured, not reasoned.** Driving 45
synthetic frames through the same `QVideoFrameInput` -> `QMediaRecorder`
path the region recorder uses produced **byte-identical files, same md5**,
with `QT_FFMPEG_ENCODING_HW_DEVICE_TYPES=""` and with it unset: h264,
Constrained Baseline, yuv420p, avc1, 45 frames, 63,451 bytes each time.
Qt reaches `h264_mf` -- Media Foundation's H.264 encoder -- which is not a
hwaccel *device* encoder and so is not in the list that variable names.
So there is no good Windows path being thrown away, and nothing for a
per-platform override to buy. The line stays global; the reasoning is now
in its own comment.

**The player prefers a system `ffmpeg`, and this box has one** --
ffmpeg 9.0.1 (winget, Gyan.FFmpeg), found on PATH by
`player.system_ffmpeg()`. So the "degraded default Windows experience"
this list warned about is not what is happening here, and any export
problem seen on this machine is *not* the missing-binary case. It remains
true for a Windows user who has not installed one.

**The off-thread recorder start is opt-in, and Windows is opted out.**
`RecordingBackend.starts_off_thread` defaults to False;
`GnomeScreencastBackend` sets it True. `WindowsRecorderBackend` must stay
False: it builds a `QScreenCapture`, a `QMediaCaptureSession` and a
`QMediaRecorder` in `start()`, and a QMediaRecorder created on a worker
thread refuses everything from another -- "Operation not permitted", the
same wall the player's exporter hit. It also has no need for it: the
delay that change fixes is GNOME's ~500ms D-Bus round trip, which Qt's
local objects do not pay. **Do not flip that flag without measuring that
Windows is slow, and confirming stop() still works from the UI thread.**

### 5 · Does Windows have what the Hyprland work found? -- NOT CHECKED

Written 2026-10-23, from a session on Linux/Hyprland that fixed several
things no test could see (release 1.2.2). Nothing below has been run on
Windows. Each item says what was wrong there and what the Windows version of
the question is. **Test the installed `snipux.exe` / installer build, not a
checkout** -- the biggest Linux bug (below, "bundle environment") only existed
inside the packaged AppImage, and every number measured from a checkout was
blind to it.

Already shared with Windows by 1.2.2, no action: the daily update check no
longer raises (`UpdateCheck` now emits a `Release`), and icons and resolved
fonts are cached, which cut the overlay build from ~62ms to ~37ms on Linux.
The Windows size of that win is unmeasured.

- **How long a snip takes.** Linux went from ~336ms (key press to first
  paint, real keybind) to ~125-150ms. Find the Windows number: stamp the
  hotkey press, `start_capture`, the end of `capture()`, `show_on_screen` and
  the first `paintEvent`, and report each step. Check `/proc/loadavg`'s
  Windows equivalent first -- the Linux measurements were ruined for hours by
  other projects' test runs; a timing taken under load means nothing.
- **Bundle environment leaking into children.** On Linux the AppImage's
  `LD_LIBRARY_PATH` made every `hyprctl` die, which is what made the desktop
  shrink on every snip (see `snipux/hostenv.py`). A PyInstaller build on
  Windows has its own version of this: a `_MEIPASS` directory on `PATH` that
  a child program can load DLLs from. The thing to try is a child that
  ships its own libraries -- export a video from the packaged exe with a
  system `ffmpeg` on PATH, and confirm it is the system one that runs and
  that it works. `hostenv.py` does nothing on Windows today; if this fails
  it needs a Windows branch.
- **Keyboard focus on open.** Press the hotkey and press Esc or Enter at once,
  without clicking, ten times. On Linux the snip held the keyboard in 0 of 8
  tries before the fix. `take_keyboard_focus` already exists on Windows
  (`platform/windows/foreground.py`), so this is a check, not a known bug; the
  foreground-lock rule is the way it would fail.
- **Window open animation / flash.** On Linux the compositor animated the
  snip window opening, so the whole desktop appeared to shrink and spring
  back. Look at the Windows open and close for any scale or fade, and for a
  hard dim on a bright window. Record the screen at 60fps and look at the
  frames if the eye cannot tell.
- **Copies that vanish.** The Linux cause was another project's tests
  (`cargo test` in seshi, through `arboard`) overwriting the clipboard, and
  on Linux a clipboard dies with the program that set it. Windows keeps the
  data, so the same cause would show as the *wrong* thing pasting (the
  tests' text) rather than nothing. When it happens, write down which:
  empty, or something else. Then copy a snip, run the seshi (or any other
  project's) test suite, and paste. Until 2026-11-29 Snipux's own suite did
  this as well, wherever `wl-copy` was installed.
- **The update notice.** Needs a newer release than the running build. Run an
  older build and confirm the tray says an update is available.

Left as it is on purpose: the Hyprland-only work (the `nc` shortcut fast
path, `grim` over a pipe, `hyprctl` batching and prefetch, the overlay rule
and explicit focus) has no Windows counterpart, because Windows captures
with GDI and has no compositor to ask.

## The recording flow was fixed, and so was the recorder underneath it

The three flow complaints from 2026-08-27 are done, and fixing them meant
first finding out that **the GNOME backend had never worked at all**. It
was run against a live GNOME Shell 46 session for the first time on
2026-08-27 and had four independent faults, each alone fatal:

- **The interface moved.** GNOME 41 split Screencast out of the main shell
  object into a service of its own. Shell 46 answers only at
  `org.gnome.Shell.Screencast` `/org/gnome/Shell/Screencast` and returns
  "No such interface" at the old address, so `is_available()` was False on
  every modern GNOME and the only Wayland route was never even tried.
- **D-Bus error replies were read as success.** jeepney *returns* an error
  message rather than raising, and its body is a bare `(message,)` -- the
  same arity as a `Properties.Get` variant. Unpacking one as the other
  turned "No such interface" into `ValueError: too many values to unpack`.
- **Shell picks the container, so it picks the filename.** It appends
  `.webm` to any path not already named that way, and the app always asked
  for a `.mp4` temp file, so the `filename != path` check rejected every
  recording *after* Shell had already started one.
- **The recording dies with the connection that started it.** `stop()`
  deliberately opened a fresh one, on the stated belief that Shell keys the
  recording to the caller's unique name. It keys it to the *connection*:
  closing it froze the file at 4029 bytes with `duration=N/A`, and a later
  `StopScreencast()` answered `False` while the real recording ran on.

Two tests asserted the last two beliefs. Both are inverted now, with the
measurement in the comment.

The flow itself: committing a selection now **arms** a recording instead of
starting one. One pill carries it from armed to stopped and its label always
names what a click does -- "Start recording", "Cancel · 3", "Stop · 0:12" --
sitting top-centre of the monitor the recording is on, moving below the
recorded area only when the recording covers that strip. A 3s/5s/10s delay
became a visible count; "Off" starts immediately, which is safe because
placement now guarantees the pill is outside the recorded area.

**The file does land where the toast says.** Driven end to end through
`AppController` against real GNOME: the toast named
`…/Videos/Screenshot from 2026-08-27 09-33-58.webm` and the file was exactly
there, 4.024s of video for 4.05s of wall clock. No settling delay is needed;
Shell finalises before `StopScreencast()` returns.

## Still unwatched

### Unwatched on a real KDE desktop

KDE Plasma support (docs/design/kde.md) is tested only with a faked
session bus and faked processes. Nothing has run on a real Plasma screen.
Watch these on Bazzite (KWin 6.8) first, in this order. Each one names what
to look for.

1. **A snip.** `snipux --list-backends` should list `kwin-screenshot` first
   and available. Snip on a single screen, then on a 100% screen beside a
   150% one. Check:
   - the frozen frame lines up with the desktop;
   - a cut from the 150% screen is sharp;
   - colours are right (KWin 6.8 sends RGBX8888).

   On Plasma 6.0-6.7, delete `~/.local/share/applications/snipux-kwin-screenshot.desktop`
   and snip. KWin should refuse once, Snipux should write the entry back,
   and the second request should go through. If not, the log should name
   the refusal and the portal should take the snip.
2. **The shortcuts.** After the first launch, `~/.local/share/applications/snipux-shortcuts.desktop`
   should exist, and System Settings → Shortcuts should list Snipux with
   Snip, Record, Recents and Copy text. Ctrl+Alt+S should snip. Change it in
   Snipux's Settings and check that the new keys work without logging out;
   this depends on `setShortcutKeys`. Pick a key Spectacle holds and check
   that Settings names it.
3. **Window mode and Active window.** Hover windows and check:
   - the outline fits each window's frame, including on a scaled screen;
   - minimised windows and those on other desktops are skipped;
   - Snipux's own windows are skipped.

   The script runs through `org.kde.kwin.Scripting`. `journalctl --user -f`
   shows KWin's complaints if `callDBus` or the `frameGeometry` read fails.
4. **Recording with the Flatpak gpu-screen-recorder.**
   - Region: polkit may ask for a password. The result should be playable,
     and Stop should finalise it: SIGINT goes to the recorder inside the
     sandbox, not to bubblewrap.
   - Pause and resume.
   - Full screen: KDE should ask which screen once, then not again.
   - Instant replay: save one.
   - Sound: System, Mic, both.
5. **A pin and the result card.**
   - The pin should land where it was cut and stay above other windows.
   - The card should sit in its corner and not take the keyboard.
   - Both go through a KWin script setting `frameGeometry` and `keepAbove`.
     Assigning a plain object to `frameGeometry` is unverified on KWin 6.8,
     whose type is `KWin::RectF`.
6. **Plasma on X11.** Snip, window mode, the shortcuts (the same desktop
   entry) and recording should all behave as they did before this work.
7. **Not built yet:**
   - Scrolling screenshots and clicks in recordings on Plasma Wayland. Both
     need the bar and the frame placed through KWin, as the pin is.
   - Greying Record beforehand when no recorder is installed. Today the
     reason is said when the recording starts.

**Instant replay (feat/instant-replay).** Built and tested only against
fakes; not one replay has been recorded on a real screen. To watch:
a recent gpu-screen-recorder with `-replay-storage disk` and `-r 3600` (older
versions keep the replay in RAM or refuse it); that SIGUSR1 writes a file
the folder watch sees and `mp4_is_finalised` accepts; GNOME's gap between
20-second pieces (about half a second each); a Windows replay at 720p
(whether `QMediaRecorder` scales to `setVideoResolution`); the focused-window
crop with fractional scaling; the tray ring; and the notification with
actions on GNOME. Voice commands ("Snipux, record that", "Snipux, snip
that") come after, and are only an entry in docs/FEATURES.md.


**Windows.** Done -- see the section above. `start()`'s returned-path
contract is verified for real (`QMediaRecorder` honours the path it is
given), both recording paths land a playable file at the right speed, and
`dist\snipux.exe` is rebuilt from main. What remains unwatched here is the
pill placement question above and the overlay/annotation flow end to end;
only recording was driven.

**The portable exe's first run as the tray app.** The portable exe now
installs itself as the onedir build and finishes every launch from it
(`platform/windows_portable/`). Driven for real with `--help` only,
against a scratch `SNIPUX_INSTALL_DIR`: a first run, a run over an old
single-file copy, over an older folder build, beside the installer's
`unins000.exe`, and into a folder that cannot be made. Not watched,
because each needs the tray app started:

- a double-click from Downloads leaving one Snipux running from
  `%LOCALAPPDATA%\snipux`, with the Start Menu and Startup shortcuts on
  it, and the downloaded file then deletable;
- a newer portable exe run while the old one is in the tray. It cannot
  replace a running install: it says so in snipux.log and pokes the
  running one, so by hand updating is still quit, then run the new file;
- `snipux.exe --list-backends` typed in a terminal printing there, once;
- Smart App Control. The portable exe exists for the machines it refuses
  the installer on, and nobody has seen whether it lets the folder exe the
  portable one writes start. If it does not, the trial start fails, the
  log says so, and the exe runs as it did before -- but that fallback has
  only been tested, not watched there.

**Installing over an older Snipux that is still running.** Seen on a real
Windows 11 PC on 2026-12-12: 1.6.1, pip-installed, was in the tray; `pip
uninstall snipux` deleted its files with it still running; the 1.15.0
installer's launch handed over to it and exited, nothing appeared, and the
Start menu's snipux.lnk kept pointing at the deleted
`...\Python314\Scripts\snipuxw.exe`. Now the installer runs `snipux.exe
--repair-shortcuts` first, and a launch that finds an older resident asks it
to quit and takes its place (`app/takeover.py`). Tested with the transport
faked and over a Linux socket only; never run on Windows, nor through Inno.
To watch it:

1. `pip install snipux==1.6.1`, start it, check the tray icon; `pip
   uninstall snipux` while it runs (the "could not remove" warning is
   expected);
2. run `snipux-setup-<new>.exe` with "Start Snipux" ticked: the 1.6.1 icon
   goes and the new one appears within a few seconds, with no message;
   `%LOCALAPPDATA%\snipux\snipux.log` and crash.log show nothing new from it;
3. right-click Start menu > Snipux > Open file location, and the Startup
   folder's snipux.lnk (`shell:startup`): both name
   `%LOCALAPPDATA%\snipux\snipux.exe`, and so does an image's Open with >
   Snipux editor;
4. again from step 1, but untick "Start Snipux": the shortcuts are still
   repointed, and starting Snipux from the Start menu replaces the 1.6.1;
5. again with a silent install (`/VERYSILENT`): the same as step 2;
6. with Startup switched off in Settings beforehand: no Startup entry
   comes back, and the hotkeys are the ones chosen before;
7. an older Snipux with an unsaved annotation open, so it will not quit:
   the new launch says an older Snipux is still running, and nothing else
   happens; quit the old one from its tray icon and start Snipux again;
8. the same version already running, then Snipux from the Start menu: its
   Settings open, as before.

**The portable exe updating itself.** Built on Linux with the processes and
the file locks faked, and never run on Windows. To watch it: set
`SNIPUX_INSTALL_DIR` to a scratch folder, build `dist\snipux.exe` twice with
two version numbers (both with this code), and run the older one from there.
A stand-in for the GitHub API (docs/releasing.md, "Trying the update") serves
the newer one as `snipux.exe` with its `digest`.

1. Tray -> Check for updates -> Update now, in the window that opens. The bar
   moves, then one tray icon goes and comes back, a window says "Snipux is
   updated", Settings names the new version, and the
   folder holds only `snipux.exe` and `_internal` (and `snipux.ico`). Ten
   seconds later `%TEMP%\snipux-update-*` is gone.
2. Again with Settings open and something changed in it; press Cancel. It must
   say nothing was installed, and picking Update again must work.
3. Again while recording: it waits for the recording.
4. Make the new build crash at startup (raise in `become_resident`). The old
   one must come back, with a message box.
5. Make the new folder exe fail `--help`. The same, without the new one ever
   in the folder.
6. Fill the disk, or deny write on the folder. A message, the old one running.
7. Hold a file of `_internal` open in another program during the update. The
   swap must undo itself and the old one start.
8. The fallback: put the single file itself at `<folder>\snipux.exe` with no
   `_internal`, run that, and update.
9. Defender on, and Smart App Control on if a machine has it: how long the
   tray is frozen between "Installing…" and the window going (it waits up to 45
   seconds for the download to come up; a few are expected).
10. A pip install still updates as it did. The installer's build shows Inno's
    own progress window (`/SILENT`), no wizard and no question, and comes back
    with "Snipux is updated".
11. Cancel halfway through the download, then Update now again. Pull the
    network halfway: within a minute it says it could not be downloaded.

**Scrolling screenshots, on a real screen.** The joining is tested against
pages drawn for it, down to the pixel, and the rest against a pretend screen.
Nobody has watched a real program being scrolled. On Windows, in turn:

- press the shortcut, `S`, drag round a long page in a browser, and scroll to
  the bottom with the wheel. Nothing of the overlay, the outline or the bar
  should be in the picture, its header should be there once, and no line of
  text should be missing or doubled;
- again with a chat, a code editor, a PDF, a folder in Explorer and a settings
  page;
- scroll back up halfway and down again; the picture should not change;
- spin the wheel hard: the bar should say "Too fast", and scrolling back a
  little should put it right;
- frame a whole monitor: the bar stands over it and must not be in the picture;
- on a monitor at 125% or 150%, and on one whose scale differs from the other;
- click the bar and press Enter; then Esc on another go;
- leave it running on a page with a video in it;
- Capture and finish, save, annotate and review in turn, and once with Hide
  sensitive on.

On X11 look as well for the program stuttering while it is scrolled: grabs are
made on the UI thread there. On Hyprland, whether the bar and outline land
where they should.

Known limits: a side panel inside the frame that does not scroll comes out in
pieces, so frame only the part that scrolls. Rows that are all the same, and a
blank stretch taller than the frame, cannot be joined, and the bar says so.

**Wayland: driven headless, not yet on a physical desk.** On 2026-09-21
snipux ran end to end in a real GNOME 46 Wayland session. It was
`gnome-shell --headless` with one 1280x800 virtual monitor, beside the
Linux box's X11 desk, driven through `org.gnome.Mutter.RemoteDesktop`.
What that watched:

- capture through the screenshot portal once permission is granted;
- selecting, drawing and Copy, with a PNG of the region on the clipboard;
- a Linux recording paused and resumed with sound, joined with sound and
  picture within 32ms of each other.

It found four bugs, fixed in the PRs named:

- Enter closed the snip instead of copying it (#125);
- a copy was lost when the snip closed straight after (#125);
- Shell's screenshot refusals were read as success (#126);
- the recording bar and outline were placed by the compositor inside the
  area being recorded (#127).

**Both sounds at once on GNOME.** With the microphone and System both on,
a GNOME recording runs two ffmpeg captures beside each piece and mixes them
at the join, into three tracks. Tested against a faked ffmpeg, and the
commands themselves run once by hand against a real one on made-up files --
never with Shell and PulseAudio. To try: talk over a playing video, pause
and resume once, and stop. It plays both in step; the recording editor
shows two sound rows; `ffprobe` lists three Opus tracks; no `.mka` is left
in the folder. Then pick a USB microphone in the bar, check it is the one
heard, and pull it out mid-recording: the recording goes on, says the sound
stopped being recorded, and keeps the computer's sound to the end.

Still unwatched on Wayland:

- the portal's first-run permission dialog, which would not render
  headless;
- more than one monitor;
- fractional scaling;
- a physical session rather than a headless one.

**Pasting into Nautilus or a chat app.** The mime data is now verified
correct *on the wire* -- read back off a live X11 clipboard with xclip --
but nobody has watched a paste actually land. Getting there found a real
bug: `x-special/gnome-copied-files` carried a raw space and raw UTF-8
because `QUrl.toString()` returns the pretty, decoded form, not the escaped
one. `text/uri-list` on the same `QMimeData` had it right, so the two
flavours named one file two different ways. Not a corner case either: the
default filename pattern always contains spaces.

**macOS**, entirely. The seam exists so it slots in without rework; it needs
a real Mac for the Screen Recording and Accessibility permissions.

## Fractional display scaling: the code was fine, the suite wasn't

This has now been run. Under `QT_SCALE_FACTOR=1.5`, 26 tests failed and the
painting they check was provably correct -- at 1.5x the magnifier's marker
is absent at the logical coordinate and exactly present at the physical one.
`QWidget.grab()` returns a pixmap at the device pixel ratio, and every pixel
assertion in `test_overlay.py` was written in logical coordinates and read
straight off it, which pinned the whole file to 1.0. They go through a
`pixel()` helper now.

1.25 and 2.0 still leave one or two failures, all of them exact-row sampling
against a stroke that antialiases across a fractional pixel boundary. That
is inherent to sampling a 1px line at 1.25x, not a defect -- but it does
mean **1.5 is the factor to keep green**, and a real machine at 1.25 has
never been tried.

## Decisions -- deliberate, do not revert

**No ffmpeg *binary*, and that does not block editing.** *(Corrected
2026-08-28 -- the earlier form of this decision said trimming and format
conversion were deferred because they needed an external ffmpeg. They do
not, and the correction was the owner's: "i thought we could do it cause
pyqt bundles ffmpeg itself".)*

Bundling a real `ffmpeg.exe` measured 121MB and was **blocked outright by
Smart App Control**, so it stays unbundled. But the wheel ships
`libavcodec`/`libavformat`/`libavutil` and the FFmpeg media plugin, and Qt
exposes the *encoder* through its own API -- so trimming needs no binary.

Measured, not assumed: `QMediaPlayer` -> `QVideoSink` decodes, and
`QVideoFrameInput` -> `QMediaCaptureSession` -> `QMediaRecorder` encodes,
which is the identical pipeline `WindowsRecorderBackend._start_region`
already uses for a cropped screen recording. Trimming 1.0s-2.5s out of a
3.54s WebM produced a 1.521s H.264 MP4 at 900x400, `Error.NoError`. It
needs nothing bundled, so Smart App Control has nothing to object to on
Windows either.

`QMediaFormat` will encode to MPEG4/Matroska/QuickTime/AVI with
H264/H265/MPEG4/MotionJPEG here. **GIF is not in that list**, so the
player handoff's GIF export is the one row that still needs something
else; the other three do not.

**Both Windows artifacts ship, and both are unsigned.** SNX-104 deleted the
installer because Smart App Control blocks an unsigned one outright, with no
way to click through. 1.0.2 brought it back *beside* the portable exe rather
than instead of it: the machines SAC refuses still have the route they always
had, and everyone else gets an Add/Remove Programs entry and
`winget install snipux`. Do not delete either one to solve the other's
problem -- `docs/releasing.md` has the reasoning in full.

**The portable exe stays one self-contained file, and installs the onedir
build itself.** A onefile exe unpacks on every start and PyInstaller has no
way to keep what it unpacked, so the portable exe carries the onedir exe
and copies its own unpacked libraries beside it, once per version, into the
folder and layout the installer uses. One folder, not one per version: the
shortcuts never move and the installer upgrades it like any install. It
never writes over a folder the installer owns, and every failure falls back
to running as the single file.

**Checking is daily; installing is never automatic.** The check runs on the
first launch after the day turns over, and otherwise when the tray asks. That
reverses the original entry here, which said it should only ever happen on
request -- the reasoning was about a tool phoning home unasked, and it holds
for *sending* something, which this does not: one GET to a public API,
carrying nothing but the request. What it bought in exchange for that was a
tool that knew an update existed only if you thought to ask, on a machine
where snipux is used daily.

Installing is the line that stays. A check can put a sentence in the tray and
relabel one menu item; replacing the application is a click, every time. A
snipux that replaced itself mid-snip, or that pulled in a bad release with no
gate, would be worse than one that needs a click.

**One palette, one accent.** The overlay's warm glass and the windows' cool
chrome were two casts side by side, read as two applications, and were
unified into the `Surface` ramp in tokens.py; five near-identical greens became
`Color.ACCENT` and `Color.ACCENT_SOFT`. Both departures from locked handoffs
are recorded in `docs/design/bars/divergences.md` and `flow/divergences.md`.

**Non-GNOME Linux cannot record.** `ffmpeg -f x11grab` was that route, and
`QScreenCapture` does not work on Wayland. Acceptable while GNOME is the target.

**GNOME writes WebM, and that is now what lands.** The recorder does not get
to choose its container, so `RecordingBackend.start()` returns the path
actually written and the landed file takes its extension from the file that
exists. Do not put `extension="mp4"` back.

**The GNOME connection is held from start to stop.** It is the recording's
lifeline, not tidiness. Do not "fix" it back to the open-call-close shape
`GnomeShellHelperBackend.capture()` uses -- that shape is right for a
one-shot call and fatal for a stateful one.

**30fps is the ceiling.** `QScreenCapture` delivers ~28.8 and exposes no rate
control. 60 needs a different capture API -- DXGI or `Windows.Graphics.Capture`
-- which is a backend swap, not a setting.

**Windows uses Ctrl+Alt+S.** Win+Shift+S belongs to the Windows Snipping Tool
and `RegisterHotKey` refuses it.

**Snipux is capitalised in display text, lowercase in anything typed.**

## The trap, restated -- it is worse than it looked

A green suite here is weak evidence, and this week it was wrong in *both*
directions. The recording session added the strongest case yet: **1,444 tests
passed while the primary Linux and Wayland recording path could not have
worked even once.** Every one of the four faults was invisible to a suite
that mocked the D-Bus connection.

Worse, the tests actively defended two of them. `stop()` opening a fresh
connection had a test named for it, with a comment explaining the wrong
belief. And both clipboard tests computed their expected value by calling
the same `QUrl.toString()` the implementation called -- comparing the
implementation to itself, so they would have passed whatever it did.

Earlier entries, still true:

- A ticket claimed 30fps, passed every criterion, and produced video that
  played at **double speed**. A number in a header is not the thing working.
- A branch was nearly condemned as broken when the fault was a **test harness**
  reusing one filename while a media player still held it open.
- 24 tests went red on main with no code change, because the suite read the
  **real user config**. SNX-126 fixed it. The nav-rail footer test was the
  last survivor of that class -- it asserted this machine's own version line
  was too wide for the rail, and an X11 session reports the short "x11", so
  it fit and the test failed with nothing wrong.

Habits that actually catch things here:

- **Measure the artifact, not the assertion.** Record for a known interval and
  check the file's duration.
- **Never compute a test's expected value with the call under test.** That is
  not a test, it is a restatement.
- **Read the thing back out of the real system.** xclip on the actual
  clipboard, ffprobe on the actual file, D-Bus introspection on the actual
  session -- each of those found a bug that mocks had hidden.
- **Do not seed state the app never sets**; start from what `app.py` builds.
- **For anything interaction-shaped, get a screen recording.** The chooser bug
  took four wrong guesses from reading code and two minutes from a video.

## Housekeeping

Development on Linux needs a venv (`python -m venv .venv`, then
`pip install -r requirements.txt`); there is no system PySide6.
