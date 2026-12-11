# Editor redesign

From the "Snipux UI refresh" handoff of 2026-12-11: a tool rail with a pop-up
over the tool in hand for the image editor, and later its window and the
recording editor. This file records where the app differs from the handoff.

## Tool rail (`snipux/review/toolrail/`)

- Only the image editor has it. The overlay keeps its bar, and so does the
  recording editor, for drawing on video.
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

- Audio is one row, "Audio", with a mute button. Separate Mic and System audio
  rows, with their link buttons, wait for the recorder to write separate tracks.
  A recording with no sound has no audio row.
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

