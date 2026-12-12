# Instant replay

Keep the last minutes of the screen, and save them after something happened.
Off until the user turns it on in Settings → Recordings; what it keeps is
deleted when it is turned off or Snipux quits.

## How it fits the one rule

Instant replay is a recording, not a capture. The frozen-frame rule is about
the instant a snip is selected; nothing here selects on a live screen. The
focused window is read once, when the user asks to save, from the same
`capture/geometry` providers the overlay uses, and the cut is made on the
saved video afterwards.

## Layers

```
settings/pages/recording/replay*.py   the switches, the estimate, the folder
app/replay/                           when it runs, saving, the card, tidying
flowbars/replaybar.py                 the chooser: how much, which part
replay/                               the buffers; know no widget or config
recording/                            the recorders they drive, unchanged
```

`replay/` sits beside `recording/` as a backend: it is handed a
`ReplaySettings` and never reads `config.json`. `app/replay/` reads the
settings, owns the timer and the worker thread, and decides.

## Two kinds of buffer

**gpu-screen-recorder** has a replay mode of its own. `-r <seconds>` keeps
that much; `-replay-storage disk` keeps it in files in Snipux's temp folder
rather than in memory, so an hour costs disk, not RAM. SIGUSR1 writes what it
holds to `-o <folder>`, and Snipux waits for a new, finished MP4 there
(`mp4_is_finalised`). It runs beside an ordinary recording.

**GNOME and Windows** have no such mode, so `SegmentedReplay` drives the
ordinary recorder in 20-second pieces: when one ends, the next starts, and
`SegmentRing` deletes the oldest once the newer ones cover the length kept.
Saving copies (or hard-links) the pieces in hand into a folder of their own,
so the ring can go on deleting, and a system ffmpeg joins them with the
concat demuxer without re-encoding, starting part-way into the first piece
(`inpoint`). Both recorders record one thing at a time, so the buffer gives
way while an ordinary recording runs (`RecordingStarting.before_backend`)
and starts again when it ends (`RecordingStatus.on_ended`).

Joining without ffmpeg was weighed for Windows and set aside: Qt cannot copy
streams, so every save would mean decoding and re-encoding the whole buffer
through `QMediaPlayer` into `QMediaRecorder`, at about playback speed -- half
an hour of waiting to save half an hour. Where ffmpeg is missing the switch
is greyed with the sentence that says so, as Pause on GNOME already is.

## Saving

1. The shortcut or the tray asks. The window in front is read now, before
   anything of Snipux's opens.
2. A snapshot is taken at once: what the buffer holds at the press, so the
   chooser is never in the replay.
3. "When a replay is saved" decides: just save all of it, save it and open
   it in the editor, or ask with the chooser (`ReplayBar`), which offers 1,
   3, 5, 10, 15 and 30 minutes up to what is buffered, and All. Enter takes
   All of the whole screen.
4. The buffer joins the snapshot, which may be a little longer than asked
   for. If it is the whole screen and no more than a second over, the file
   is moved into the replays folder; otherwise the player's own exporter
   trims the start and crops it, with ffmpeg if there is one and Qt's
   encoder if not.
5. It lands like a recording: in Recents, with a card (or a notification
   where there is none) showing a frame and its length, and Edit, Show in
   folder and Delete. Delete goes through Recents, so Undo works for the
   same few seconds it does there.

## Coordinates

The recorded area and the focused window are both in **logical
virtual-desktop** coordinates. `window_in_video` maps the window into the
video's **own pixels** by the ratio of the video's size to the recorded
area's, so a 1080p replay of a 1440p monitor and a monitor at 1.5x both cut
in the right place. The crop is clipped to the recorded area and kept to even
numbers, which H.264 needs. A window on another monitor saves the whole
screen.

## Disk space

The estimate in Settings is the bitrate times the length kept, plus one
piece. Video at 1080p and 30 fps is 3,000 kbps for Low, 6,000 for Medium and
12,000 for High, scaled by the share of 1920x1080's pixels (never below a
quarter) and by 1.5 at 60 fps; each sound track is 128 kbps, and Computer
and microphone is three tracks. The default -- 30 minutes, 1080p, 30 fps,
Medium, computer sound -- is about 1.3 GB.

## Tidying

Snipux remembers every replay it saved (`saved_replays`). "Delete old
replays automatically", off by default, moves those older than 7, 30 or 90
days to the trash, at start and once a day, and never touches a file it did
not save or one outside the replays folder.

## Later

Voice commands -- "Snipux, record that", "Snipux, snip that" -- would sit on
top of this, and are only an entry in docs/FEATURES.md.
