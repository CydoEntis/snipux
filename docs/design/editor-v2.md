# Editor redesign

From the "Snipux UI refresh" handoff of 2026-12-11: a tool rail with a pop-up
over the tool in hand for the image editor, and later its window and the
recording editor. This file records where the app differs from the handoff.

## Tool rail (`snipux/review/toolrail/`)

- Only the image editor has it. The overlay keeps its bar, and so does the
  recording editor, for drawing on video. The pop-up lives in
  `snipux/popovers/options/`. The overlay's bar has the tool drawer instead
  (`snipux/tooldrawer/`, docs/design/overlay-redesign.md, the last section);
  the editor does not show it yet.
- Callout, Stamp, dashed lines and the highlighter's snap-to-text are not in
  the handoff. They are in the ⋯ menu, under Crop, Spotlight and Redo; Callout,
  Stamp and Spotlight show on the rail while in hand, as the handoff has
  Spotlight do.
- Keys kept from before: **K** stamp, **D** dashed lines, **1**-**6** colours.
- The row behind **+** ends in a button for any colour at all.
- The eyedropper also copies the colour's code to the clipboard, as it did.
- Sizes are in the picture's own pixels, as every mark is.

## The window, footer, crop and backdrop

- The window keeps its minimise and maximise buttons; the handoff draws only
  close.
- A recording's name cannot be changed while it has edits that are not
  exported, because renaming loads it afresh. A snip never saved has no file to
  rename.
- The backdrop keeps one background the handoff does not have, the picture
  itself blurred, as a ninth swatch.
- Padding and corners are in the picture's own pixels, as marks are.
- "Add this backdrop to every new capture" means a capture that opens in the
  editor starts on it. A snip copied or saved straight from the overlay is as it
  was. The Settings switch is under Screenshots, which is where the handoff's
  "Capture" section is.
- Crop's own bar is also the recording editor's, so it has the new look there
  too, and so have the crop handles.

## The recording editor (`snipux/player/`)

- Audio is one row, "Audio", with a mute button, unless the recording holds
  the microphone and the computer's sound as separate tracks and there is a
  system ffmpeg (see "Split audio"). A recording with no sound has no audio row.
- The handoff has no drawing on video. The pencil in the transport row brings
  out the bar of tools; marks that are not a zoom or a hide show on the Effects
  row as "Mark".
- Other things it is silent on are under **More…**: Start here, End here, Cut
  from here, Faster from here, Cut silence, Hide sensitive, and the three
  things done with remembered clicks.
- **I** and **O** trim only while the drawing tools are away; while they are
  out those letters are the eyedropper and the ellipse, and **Shift+I** and
  **Shift+O** trim.
- A selected Speed up also offers 4× and 8×. A selected zoom, hide or mark
  offers "Show from here", "Show to here" and "Whole clip".
- The export menu keeps WebM. Audio only needs a system ffmpeg, and is greyed
  without one. Exporting only the sound does not count the edit as saved.
- Without ffmpeg, slowed sound is made by playing each short grain of it twice,
  which keeps the pitch and sounds rougher than ffmpeg's.
- The speed chip changes only how fast you watch.
- The loop button uses the redo arrow, and the window keeps Open… when it is a
  window of its own.


### Split audio

- **Recording.** gpu-screen-recorder, with both sounds on, writes three audio
  tracks: the two mixed first, so any player plays it, then the computer's
  sound, then the microphone (`player.tracks.SPLIT_LAYOUT`). GNOME's and
  Windows' recorders can only record one of the two at a time, so they write one
  track and their recordings cannot be split. Recordings made before this
  cannot be split either.
- **Which file can be.** Read from the MP4's boxes (`tracks/probe.py`), not
  from a decoder: exactly three audio tracks. Splitting needs ffmpeg, for the
  waveform of each track alone and for the mix; without one the sound is the
  one "Audio" row, as before.
- **Linked or split.** Linked, a sound is the video's: trimmed and cut with it,
  and while every one is linked, unmuted and present the export keeps the file's
  own mix untouched. Splitting one off lets it slide, be trimmed at its own
  ends, and be set from 0 to 150% (the microphone starts at 100, the computer
  at 70). Linking again puts it back as it was.
- **Mute and Delete** apply to either state. Delete is undone by Restore.
- **Dimmed outside the trim** like every other row, as the handoff's open
  question 1 was decided.
- **The export rebuilds the sound** (`tracks/mix.py`) once any sound has been
  changed: each track is trimmed, delayed, set to its volume and mixed, and then
  cuts and speed changes apply to that mix, so effects apply to linked and
  split sounds alike and slowed sound keeps its pitch. MP4, WebM and audio only
  honour it; GIF has no sound. **Export this track** writes one sound alone as
  an .m4a with its name in the file's.
- **Playback is the file's mix.** Volume, mute, removal and sliding are heard in
  the export, not in the preview, and the bar says so. A sound slid later than
  the start of the trim loses what it had ahead of the trim (ffmpeg seeks the
  input).
- A mixed sound is as loud as it was alone: ffmpeg's `amix` divides by the number
  of tracks, and the graph multiplies it back.
