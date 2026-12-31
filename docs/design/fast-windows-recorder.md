# The fast Windows recorder

Status: built, tested against faked processes only. **Nobody has run it on a
real Windows PC yet** -- see "What to try first" at the end, and TODO.md.

## Why

Windows records through Qt: `QScreenCapture` -> `QVideoSink` -> a Python crop
worker -> `QVideoFrameInput` -> `QMediaRecorder` (`recording/windows/`).
Every frame is copied off the graphics card and through Python. It was
measured at about 30 frames a second, and the frame-rate setting cannot reach
it. Instant replay on Windows records 20-second Qt pieces and needs a system
ffmpeg to join them anyway.

## What it is

`recording/windows/fast/`: wherever an ffmpeg is found (the existing
`snipux.ffmpeg.probe()`: the one the installer and the portable exe carry,
an LGPL BtbN build, else one on the PATH; never required) **and** one of the
graphics card's own H.264 encoders really works, recordings and instant
replay go through ffmpeg instead:

```
ddagrab (Desktop Duplication, D3D11 textures)
  -> [scale_d3d11, replays only]  -> [hwmap/vpp_qsv, Intel only]
  -> h264_nvenc | h264_amf | h264_qsv  -> MP4
```

The picture never leaves the card. Nothing passes through Python but the
sound. Anywhere else -- no ffmpeg, no working encoder, or a start that fails --
the registry goes on to the Qt recorder, which is unchanged
(`build_windows_registry()`: `FastWindowsRecorder`, then
`WindowsRecorderBackend`).

It is not a game-capture feature: it records the desktop the user framed on
the frozen frame, as the Qt recorder does. The one architectural rule still
holds -- the overlay grabs once; this starts only after the selection, like
every recorder.

## Finding an encoder (`probe.py`)

Once per session, on a thread of its own, started when the resident settles
in (`Platform.prepare_recording()`), when Settings opens the Recordings page,
or when anything asks whether the recorder is available:

1. `ffmpeg -hide_banner -encoders` and `-filters`: which of `h264_nvenc`,
   `h264_amf`, `h264_qsv` it was built with, and whether it has
   `scale_d3d11`.
2. Each listed encoder, in that order (NVIDIA first: on a laptop with two
   cards the separate one is there for heavy work), is **tried for real**:
   five frames of the first monitor through exactly the chain a recording
   would use, thrown away (`-f null -`). A listing says what ffmpeg was built
   with; only a trial says whether this card and driver can do it.

Nothing waits for it but a recording or replay about to start, which waits
up to 20 (30) seconds. `is_available()` never waits: before the answer, an
ffmpeg on the PATH is enough, and `start()` waits.

Software x264 is never tried. On the CPU it is the same work the Qt
recorder already does, and that one needs no ffmpeg.

## Where to grab (`area.py`, `platform/windows/dxgi_outputs.py`)

`ddagrab=output_idx=N` is `IDXGIAdapter::EnumOutputs(N)` on the first
adapter `IDXGIFactory1::EnumAdapters` lists (vsrc_ddagrab.c creates its own
D3D11 device with no adapter named). `dxgi_outputs.outputs()` makes the same
walk through raw ctypes COM and reads each output's `DesktopCoordinates`, in
physical pixels. The screen the region lies on is matched to an output by its
**physical top-left corner**: Win32's (`capture.win32_screens.monitor_map`)
where Win32 pairs the screen, else its logical corner, since Qt scales a
screen's size but leaves its corner where Windows put it.

The region, in absolute logical virtual-desktop coordinates, becomes physical
pixels from that monitor's own corner with the same edge-rounding as the Qt
crop (`rect_to_screen_pixels`), is kept inside the monitor, and loses an odd
pixel on the right and bottom so both sides are even. Tested at 100 %, 125 %
and 150 %, and for a second monitor at negative offsets. A whole monitor is
grabbed with no offsets or size at all.

Instant replay runs this off the UI thread, so it does it without Qt: the
replay target's rect is a whole screen, its corner is the screen's corner.

## The command lines (`command.py`)

An ordinary recording, one ffmpeg per piece (see Pause):

```
ffmpeg -hide_banner -loglevel error -nostats -y
  -progress <piece>.progress.txt -stats_period 0.1
  -filter_complex ddagrab=output_idx=1:framerate=60:draw_mouse=1:video_size=500x374:offset_x=125:offset_y=100
  -c:v h264_nvenc -preset p4 -rc vbr -cq 23
  -g 120 -fps_mode cfr -r 60 -an
  <recording>.piece1.mp4
```

Per vendor, between the grab and the encoder and for quality:

| Encoder | Filters | Quality | Replay bitrate |
| --- | --- | --- | --- |
| `h264_nvenc` | none: takes the D3D11 texture | `-preset p4 -rc vbr -cq 23` | `-preset p4 -rc vbr -b:v K -maxrate K -bufsize 2K` |
| `h264_amf` | none: `CreateSurfaceFromDX11Native` | `-quality balanced -rc cqp -qp_i 22 -qp_p 24` | `-quality balanced -rc vbr_peak -b:v ...` |
| `h264_qsv` | `hwmap=derive_device=qsv,format=qsv,vpp_qsv=format=nv12` (`h264_qsv` takes only NV12 or QSV frames) | `-global_quality 24` | `-b:v ...` |

`-g` is two seconds of frames in a recording (one in a replay, below):
somewhere for the editor to seek to. `-fps_mode cfr -r N` makes the file a
constant N frames a second: `ddagrab` stamps frames with wall-clock time and
repeats the last one when the screen is still (`dup_frames`, on by default),
so this only evens out jitter.

`-progress` writes key=value blocks to a file whatever `-nostats` says; its
`out_time_us` says when the first frame has been written (start is
confirmed by it, not assumed) and how long the video came out. Its errors go
to a log file, so no pipe is left for nobody to read. There is no
`-nostdin`: **`q` on stdin** is how it is stopped. ffmpeg on Windows reads a
piped stdin with `PeekNamedPipe` (fftools/ffmpeg.c `read_key`), and `q`
makes it finish the MP4 and exit 0.

## Sound, and keeping it in step (`sound.py`, `mux.py`)

ffmpeg on Windows has no way to hear the computer's own sound without a
virtual device, so the sound stays snipux's: the WASAPI loopback and
microphone listeners of `recording/windows/sound/`, mixed in Python as
before. `SystemSound` gained `mix_into`: the mix (and, with both sounds, each
alone) goes to WAV files instead of Qt's recorder. A microphone alone is a
`SystemSound` on the microphone (`platform.open_microphone`), so all three
choices go one way. Tracks are the editor's split layout: the mix, then the
computer, then the microphone.

**Lining up.** The sound is heard from the moment each piece's ffmpeg is
started; `ddagrab` then takes a moment -- its D3D11 device, the encoder's
start -- before its first frame, and that moment cannot be seen from outside
(the first progress line comes after the encoder's latency and the 0.1 s
progress period). Its **end** can: `q` stops the grab within a frame, and
the sound is paused in the same instant. So each piece's sound is lined up by
its end: of `wall` seconds heard and `video` seconds of picture (the final
`out_time_us`, plus one frame), the first `wall - video` seconds of that
piece's sound are left out (`mux.kept_sound`). The error is about a frame
(17-33 ms), under the 40 ms the sound track already allows itself.

On stop one ffmpeg joins the pieces with the concat demuxer (picture copied)
and the sound from concat lists with an `inpoint`/`outpoint` per piece
(PCM, so the cuts are exact to a packet), encoding the sound to AAC 128k, and
`-movflags +faststart`. A sound that cannot be put in leaves the video
without it and says so; pieces that cannot be joined are kept and handed back
(`RecordingPartsError`), as GNOME's are.

## Pause

A pause ends the piece (`q`), a resume starts the next ffmpeg, the way Linux
pauses GNOME's screencast; the join on stop is the same join. ffmpeg has no
pause of its own. Each piece's sound is lined up by its own end. Resume waits
until the new ffmpeg writes video, up to 10 seconds, falling back to the next
working encoder if the one in use will not start again.

## Instant replay (`replay/fast_ring.py`, `replay/ring_takes.py`)

One ffmpeg writes the ring itself with the segment muxer, with no gap between
pieces:

```
... -f segment -segment_time 20 -segment_format mp4 -reset_timestamps 1
    -segment_list take-0001.csv -segment_list_type csv take-0001-%05d.mp4
```

Every 20 seconds (`segment_seconds`, the existing timer) `roll()` reads the
CSV's finished lines -- name, start, end in the take's video time -- into the
existing `SegmentRing`, which deletes the oldest. The sound is written as a
row of 20-second WAV files (`WavePieces`), and a take's sound older than its
oldest kept piece is deleted with it.

A save stops the take (`q`, so the last piece is finished), works out the
take's lead as above, keeps hard links of the pieces and the sound files
they need in `saving-<n>/`, and starts the next take: about a second is not
recorded, at the moment of the save. A replay's keyframes come every second
(`-g` is one second of frames there, two in a recording), and every piece
starts on one, so the join copies the picture from the keyframe at or before
where the asked-for stretch begins (a concat `inpoint` exactly on it) and puts
in the same stretch of each piece's sound. It is less than a second longer
than asked for (`Joined.excess_seconds`), which the app lets go without an
export; no save re-encodes. A normal recording holds it (`clashes_with_recording`)
the same way, and it starts a new take after. Its contract, folders and
cleanup are the existing ones; it is chosen by `buffer_for` when the fast
recorder is the first available.

A smaller replay resolution is scaled on the card with `scale_d3d11`
(ffmpeg 8.0 and later). Where the probe did not find it, the replay is
recorded at the monitor's own size and the bitrate is worked out for that
size, so the quality setting still holds.

## Frame rate

Recordings offer 24, 30, 60 and **Match the monitor**; instant replay 30, 60
and Match the monitor. The default stays 30. Match the monitor is stored as
0 (`recording.frame_rate.MATCH_MONITOR`) and turned into the recorded
monitor's `QScreen.refreshRate()`, rounded, just before the recording starts,
so every recorder is still handed a number -- GNOME and gpu-screen-recorder
take it as they take 30 or 60. On the fast recorder the rate is `ddagrab`'s
`framerate` and the output's `-r`. On the Qt fallback it still cannot apply,
and Settings says so under the row.

## Where the user sees it

Settings -> Recordings -> Capture, on Windows only: a "Recorder" row says
"Fast recorder: NVIDIA graphics card" (or AMD, Intel), or "Standard recorder
— install ffmpeg for smoother 60 fps recordings", or that ffmpeg found no
encoder that works. It watches the probe with a timer and never waits for it.
"Record the mouse" is live where the fast recorder will record (`draw_mouse`)
and greyed with the old reason on the Qt fallback.

## What was checked, and what was not

Checked against ffmpeg's own documentation and source (master, December
2026): `ddagrab` and every option used, its wall-clock timestamps and
`dup_frames` (vsrc_ddagrab.c), its adapter choice; `-progress`,
`-stats_period`, `out_time_us`, `-fps_mode`; the segment muxer's options and
CSV list; `hwmap`'s `derive_device`; `vpp_qsv`'s `format` option;
`scale_d3d11`'s `width`/`height` (filter source); `h264_qsv`'s pixel formats;
`h264_amf`'s D3D11 input and its `quality`, `rc`, `qp_i`, `qp_p` options;
`h264_nvenc`'s D3D11 input and `preset p4`, `rc vbr`, `cq`; ffmpeg reading
`q` from a pipe on Windows.

**Not verified -- never run on any card:**

- That `h264_amf` accepts `ddagrab`'s BGRA D3D11 texture straight (AMF must
  convert it to NV12 itself). If not, the trial fails and the next encoder or
  the Qt recorder records.
- The QSV chain `hwmap=derive_device=qsv,format=qsv,vpp_qsv=format=nv12`
  after `ddagrab`; mapping needs `ddagrab`'s textures to be usable by QSV.
- That `-global_quality 24` gives `h264_qsv` ICQ without a bitrate.
- `scale_d3d11` on `ddagrab`'s frames, in an ffmpeg 8 build.
- The DXGI vtable slots and `DXGI_OUTPUT_DESC` layout in
  `dxgi_outputs.py`, written from the headers.
- That `EnumAdapters(0)` in snipux's process is the adapter `ddagrab` gets
  in ffmpeg's. On a laptop where Windows' per-app graphics preference sends
  ffmpeg.exe to the other card, the two lists can differ.
- How long the probe takes, how long a piece takes to start, and how much
  sound the end-alignment really leaves out of step.

## What to try first

1. From a checkout with no ffmpeg on the PATH: Settings says "Standard
   recorder"; recording is exactly as before.
2. The installed or portable build, which carries its own ffmpeg in
   `_internal\ffmpeg\` (or a checkout with a BtbN ffmpeg 7 or later on the
   PATH): restart, open Settings -> Recordings, and within a few seconds it
   names the card.
3. Record ten seconds of a region at 60 with a clapping video and System
   sound: the file plays at 60 (`ffprobe`), lips and sound agree, the cursor
   is there; turn "Record the mouse" off and it is not.
4. Pause for ten seconds and resume: two halves, in step, no frozen frame.
5. A second monitor, left of the primary and at 125 % or 150 %: the region
   recorded is the one framed.
6. Turn instant replay on, wait a minute, save the last 30 seconds; then
   record something while it runs and save again after.
7. Watch Task Manager's GPU "Video Encode" graph and the CPU while
   recording: encode on the card, little CPU.
