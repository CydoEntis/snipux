# Editor redesign

From the "Snipux UI refresh" handoff of 2026-12-11: a tool rail with a pop-up
over the tool in hand for the image editor, and later its window and the
recording editor. This file records where the app differs from the handoff.

## Tool rail (`snipux/review/toolrail/`)

- Only the image editor has it. The overlay keeps its bar, and so does the
  recording editor until its own redesign.
- Callout, Stamp, dashed lines and the highlighter's snap-to-text are not in
  the handoff. They are in the ⋯ menu, under Crop, Spotlight and Redo; Callout,
  Stamp and Spotlight show on the rail while in hand, as the handoff has
  Spotlight do.
- Keys kept from before: **K** stamp, **D** dashed lines, **1**-**6** colours.
- The row behind **+** ends in a button for any colour at all.
- The eyedropper also copies the colour's code to the clipboard, as it did.
- Sizes are in the picture's own pixels, as every mark is.
