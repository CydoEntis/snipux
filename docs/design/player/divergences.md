# Player handoff — where the build departs from the spec

`docs/design/player/reference/Snipux Player.dc.html` is the authority. Each entry
below is a deliberate departure, with the reason. Anything not listed here is a
bug, not a decision.

---

## 1. Export uses the system `ffmpeg` when there is one

**Handoff:** four formats, MP4 (H.264) the default.
**Built:** exactly that -- *if* `ffmpeg` is on PATH and can encode
`libx264`, `libvpx-vp9` and `gif`. Otherwise MP4 falls back to MPEG-4
Part 2 (on Windows it stays H.264, which Qt reaches through Media
Foundation), GIF to snipux's own encoder, and trimmed WebM becomes a
disabled row.

snipux does not require ffmpeg, though the Windows downloads and the
AppImage carry an LGPL build of it (MP4 from that one is OpenH264, as it has
no x264). `system_ffmpeg()` takes that one or one on the PATH, asks the
binary what it can encode and caches the answer; everything works without
it, one codec down.

The reason it is worth reaching for: **the bundled FFmpeg cannot encode
H.264 in software.** `libavcodec.so.61` as shipped with PyQt6 6.11 has
exactly `h264_nvenc` and `h264_vaapi` and no `libx264` -- an LGPL build,
and x264 is GPL. And Qt cannot reach the hardware either: on this box
(RTX 4060, driver 580.173.02) Qt's NVENC path fails at probe with `10 bit
encode not supported` / `No capable devices found`, and VAAPI fails the
same way, while **the same machine's system ffmpeg encodes H.264 through
`h264_nvenc` without complaint**. The hardware is fine; Qt's use of it is
not. When it fails Qt does not fall back -- `QMediaRecorder` reports
"Could not initialize encoder" and leaves a zero-length file, which is why
`snipux/__init__.py` disables hardware encoding for the Qt path.

The menu row says which one will run: "MP4 (H.264) -- plays anywhere" with
ffmpeg, "MP4 (MPEG-4) -- no H.264 encoder here, desktop players only"
without. A row must not promise a browser a file that will not play in
one.

Two things the real files taught us, both now covered by tests:

- **A snip is whatever rectangle was dragged, and half of them are odd.**
  The first real export attempted here was 983x680 and libx264 refused it
  outright -- H.264 in yuv420p cannot encode an odd dimension. Every MP4
  is scaled with `trunc(iw/2)*2`, losing at most one row rather than
  inventing one.
- **GNOME writes `r_frame_rate=1000/1`**, a millisecond timebase rather
  than a thousand frames a second, with no average rate at all. Copied
  through, ffmpeg duplicated ~31 real frames into 1,455 and stamped the
  output 1000fps -- 370KB where 61KB was correct. The output is forced to
  constant rate, and any "rate" outside 1-120 is treated as the timebase
  it actually is.

## 2. Trimmed WebM is a disabled row when there is no ffmpeg

Not a missing one. The bundled FFmpeg has no VP8/VP9 encoder, so without a
system ffmpeg it cannot be produced. It stays in the menu, greyed, with the
reason in place of the size estimate -- the handoff's own rule that an option
which cannot work says why, because a user who cannot see the reason has no
way to tell a missing feature from a broken one. Only *when trimmed*:
untrimmed it is a byte-for-byte copy of what was recorded, which always works.

GIF used to be one too. `gif.py` writes it now where there is no ffmpeg: the
format is small enough to write by hand, and Qt does the parts that would be
slow. It has no dithering, so gradients band more than ffmpeg's do.

## 3. Both menus are `flowbars.FlowMenu`

The handoff draws the speed menu on the transport's warm glass
(`rgba(26,28,24,.98)`) and the export menu on the window's neutral
`#1c1f25`. Both are built from the capture flow's `FlowMenu`, so both wear the
warm glass.

One menu widget rather than two: `FlowMenu` already does the disabled-row-with-a
-reason behaviour these need, and the two palettes differ by a few points of hue
on a surface that appears for a second. `FlowMenu` gained an optional `footnote`
for the export menu's standing note about re-encoding.

## 4. Without `ffmpeg`, the sound is decoded apart from the picture

A `QMediaPlayer` hands over frames and plays sound; it does not hand both over
together. So the fallback `Exporter` takes its frames from a player and its
sound from a `QAudioDecoder`, cut to the same range and counted from the same
in-point (`_SoundFeed`), and the recorder writes the two as they come.

## 5. Without `ffmpeg`, an export is played, fast

Playing the trimmed range through a `QMediaPlayer` is what produces the frames.
It is played at many times its speed: the player hands over every frame it
decodes however late it is (measured at 1x to 64x, none missing), so what is
slowest of decoding and encoding sets the pace. Ten seconds
of 720p30 take about two, and of noisy 1080p60 between five and nine. It is paused, and its rate halved, whenever more than a few
frames are waiting to be encoded, because a frame is megabytes.

## 6. The player is a page of the editor window

The handoff draws the player as a window of its own, with its title bar and its
own Open…. It is a page of `editor.py`'s window now, beside the image editor:
that window has the title bar, the one Open… and the list of files, and the
player keeps everything below (`WinWindow.embed`). Built directly, as the tests
do, `PlayerWindow` is still the window the handoff draws.

## 7. Pieces can be cut out of the middle

The handoff's trim has a start and an end. The row has a third button after
them, `Cut from here`, which becomes `Cut to here` until the cut is finished,
and the rail draws each cut as a hatched red region with two edges to drag and a
× to put it back. `TrimState.cuts` holds them, and every figure in the window
(kept, cut, the transport's time) already reads from `TrimState`. Playing skips
a cut; looking for its edges paused does not.

`ffmpeg` drops the frames with `select` and closes the gap in `setpts`, after
the ink, whose times are the source's. The sound is trimmed into pieces and
joined, by the sample. Qt's exporters drop the frames as they are decoded, and
`_SoundFeed` the samples.

## 8. The player draws

The handoff's player plays, trims, mutes and exports. It also has the image
editor's tools now (`annotate/`), at the top of the canvas and out for as long
as a recording is. The picture stays clear of them and of the transport. The
pause dim and badge show only with Select and nothing drawn. A press with a
drawing tool pauses; with Select, one on nothing plays. The tools have the
letters, so the trim's and the loop's are with Shift.

The corner badge with the size is gone, for the tools' room: the title says it.

A mark is on the whole clip, or on a part of it: its `span`, in seconds of the
file. There is a lane under the rail with every mark's
time in it, and the selected mark's can be dragged by its ends; the row over the
rail is that mark's then, in place of the trim's. A span starts and ends between
frames, so nothing that compares a frame's time with it has to agree on the
last digit. What an export writes is what is on screen. Qt's
exporters draw the marks on each frame; ffmpeg gets the ink as a transparent
picture to lay over the video, and a blur or a pixelate as the same shrink and
stretch `ObscuringShape.apply` does, each only while it is there (`ink_layers`, `ink_graph`).

## 9. The picture can be cropped

Crop is the first of the tools, for a screenshot too. While cropping the canvas
shows the whole picture with a frame and eight handles on it, and the crop's own
bar is in the tools' place; `Enter` applies it and `Esc`
does not. After that the canvas shows only what is kept.

A crop is in whole pixels of the video and even ones, since the colour is kept
for every other pixel and H.264 takes no odd size. Marks stay in the whole
picture's pixels, so cropping moves none of them. Every exporter puts the ink on
first, then crops, then scales.

## 10. The readout gives way

The row's sentence loses its first clauses where there is no room for them, in
the editor window's narrower page: in and out are on the rail, and how much is
kept is nowhere else.

## 11. Stretches can be played faster, and silence cut

Not in the handoff. **Shorten…** sits in the trim row after Cut, one button
for both because the row has no room for two: at the window's least width the
readout would have had nothing left. It opens a `FlowMenu` (Faster from here,
Cut silence -- greyed, saying why, on a recording with no sound), and while a
stretch has been started it reads "Faster to here" and finishes it, as Cut does.

A stretch is a blue band over the rail with its speed on a label at the bottom,
clear of a cut's × at the top; the label opens 2×, 4×, 8× and Normal speed.
Times on the rail, a mark's span and the cuts stay in seconds of the file; the
transport's clock, the readout's "keeping" and every exporter's timestamps are
in seconds of the clip written (`player/speed.py` names both). Silence found is
cut with the cuts above, so it is hatched, dragged and put back the same way.
Cuts, stretches, silence and Reset are steps in the marks' undo history, so
Ctrl+Z takes back whichever came last.

## 12. The picture fits, and the timeline can be made shorter

**Handoff:** a zoom cluster of 60–160% in 20s, and a fixed timeline.
**Built:** the picture opens fitted to the room the canvas has, scaled up or
down with its aspect kept and the same margin all round, and refits as the
window or the split changes until a zoom is chosen by hand. The percentage is
the real one (100% is one of the video's pixels to one logical pixel), the
minus and the plus step through `WinMetric.ZOOM_STOPS` (10–800%, 100% among
them), a **Fit** choice after the plus is lit while fitted, and a click on the
percentage goes from the fit to 100% and back. Ctrl+0 fits and Ctrl+1 is 100%.
The image editor's canvas is the same class and behaves the same.

The recordings people make are every size, from a 262 × 204 snip of a button
to a whole 4K monitor; a percentage of "as big as fits, but never larger than
its own pixels" left the small ones as a box in an empty workspace and gave the
number on the badge no meaning.

Between the picture and the timeline is a divider (`timeline/divider.py`): a
7px strip of the timeline's ground with its top edge and a short grip, the
cursor a vertical resize. Dragging it sets how much of the rows of tracks
shows; the transport and the Video and Effects rows always do, the rest scroll,
and the picture is never squeezed below 120px. Where it was left is
`editor_timeline_height` in config.json; a double-click shows every row again.
