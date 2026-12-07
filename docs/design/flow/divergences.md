# Divergences from the locked capture-flow handoff

> **Chooser and stills bar: superseded by `../bars/`.** That handoff, and
> its own `divergences.md`, replace this directory's chooser and stills-bar
> material. The recording bars, stage machine and destination semantics
> are still this handoff's.

`README.md` in this directory is marked **LOCKED**. These are the points we
build differently anyway, each with the reason, so nobody reads the handoff
later and "fixes" the code back to it. Same purpose as
`../pre-snip-chooser.md` serves for the chooser handoff.

Everything not listed here is built as written.

---

## 1 · Copy does not write a file

**The handoff says** (`tokens_flow.ALWAYS_WRITE_FILE = True`):

> All three write the file first — Copy and Open included. A capture that
> exists only on a clipboard is one Ctrl+C from gone.

**We do not,** for Copy. Copy puts the capture on the clipboard and leaves
no file in the save folder. Save and Open still write.

### Why

The handoff is answering a real complaint — "every bug report starts with
'where did it go'" — and it is the same complaint that reached us:

> idk where it saved it or if it did looks likt its in my clip board but
> its hard to know that

But the cause was not that the file was missing. It was that the file
existed when the user had not asked for one. `_land_recording()` moved
every recording into the save folder and only *then* looked at the
destination, so "copy to the clipboard" also silently saved, into a folder
the user was never shown, under the stills filename pattern. The two
destinations described themselves as alternatives and were not.

So we fixed it the other way round: the destination you pick is the only
thing that happens, and the toast says what happened. "Where did it go" is
answered by the toast naming the destination, not by always writing a file
in case.

Always-write also has a cost the handoff does not weigh: a user who only
ever copies accumulates a folder of files they never asked for and will
not think to clean up.

### The one place this leaks

A recording copied to the clipboard **does** leave its temp file on disk,
because `copy_file_to_clipboard()` puts a *reference* there rather than the
video's bytes -- deleting it would hand the user a clipboard entry that
pastes nothing. That file lives in the recording temp dir and is swept at
the next startup, not in the save folder. "No file is kept" means none
where the user keeps things.

Stills are unaffected: an image goes on the clipboard as image data, so
there is nothing to keep.

---

## 2 · Audio depends on the platform, and says so

**The handoff** gives every recording bar an audio dropdown —
`AUDIO_SOURCES`: System, Mic, Muted — with no platform caveat.

**We build the control as designed**, and grey a source a platform cannot
record, carrying the reason.

### Why

`org.gnome.Shell.Screencast` has no audio at all: there is no option to
pass and nothing to wire a control to. So on Linux the sound is recorded
beside it by the system ffmpeg, from PulseAudio (which PipeWire also
serves) -- the default output's monitor for System, the default input for
Mic -- and joined to the video on Stop. ffmpeg is optional, as it is for
export, so without one both sources are greyed and say they need it. No
new dependency: `snipux/ffmpeg.py` finds it on `PATH` and never requires it.

A control that is visible and does nothing is the failure mode this
handoff already names elsewhere — "a control that opens a menu it can't act
on is a lie" — so the options that cannot work are disabled and say why,
exactly as `RECORD_DISABLED_MODES` already does on the record side.

Windows gets all three: the microphone through Qt, and the computer's own
sound through WASAPI loopback, which Qt does not offer. Each is greyed when
there is no device for it.

### The choice is remembered

The handoff has audio persist across snips within a session, with its
initial value from Settings. As built it did neither: every recording
started muted again, and there is no Settings row. The source chosen on the
bar is now stored (`recording_audio`) and is what the next recording starts
with, across restarts too. That is a per-snip control writing back to a
preference, which the handoff's state model says not to do; it is done here
because a recording made without the two clicks is silent and cannot be
fixed afterwards, and that was happening. Off stays the value until a
source has been chosen once -- Snipux does not turn a microphone on by
itself.

---

## 3 · What the handoff left open, and where it went

Both were things the handoff itself left unresolved.

- **"Open" for a recording** — specified as "player with trim, mute and GIF
  export", which the handoff's "Still open" #3 says is described but not
  designed. It is built now, to its own handoff (`../player/`): Open lands
  the recording and opens it in `player.py` to trim and export.
- **Freeform** — "Still open" #1 says it has no interaction design and
  behaves as a region drag in the prototype. It was removed (#42) rather
  than designed.

**Pause/resume was on this list too, until #87.** The handoff's own
"Still open" #2 never said whether a paused recording is one continuous
file or segments concatenated on stop -- that was the open question, and
#87 answered it: whether a backend can pause at all is a capability it
declares (`RecordingBackend.can_pause`), defaulting to cannot, the same
shape `starts_off_thread` already takes on that class. Windows answers yes
on both its paths (the region path holds frames back and shifts later
timestamps to close the gap; the full-screen path hands off to
`QMediaRecorder.pause()`/`record()`) and produces one file with the paused
time simply absent, never a frozen still. `GnomeScreencastBackend`
answers yes wherever there is a system ffmpeg (#93):
`org.gnome.Shell.Screencast` has no pause call at all, so a paused Linux
recording is pieces -- pause stops Shell's screencast, resume starts another
over the same area -- joined on Stop, streams copied, into one file with the
paused time absent. A join that fails keeps every piece, saved separately.

---

## 4 · The overlay cannot stay up while recording

**The handoff says** (§5): the live stage keeps the same surface, with the
scrim dropping *"from 62% to 28% so the user can see what they're filming"*,
and the selection frame switching to solid red around it.

**We take the overlay down the moment recording starts.** It stays up for
stage 3b (ready), where the resize handles are live and the frame and scrim
are exactly as designed; it closes as the countdown ends.

A region only. Full screen has nothing to reframe, so it closes on commit
as it always did -- a frozen shot of the whole desktop sitting there while
the user decides reads as a hung machine rather than a stage.

Because the region *can* change during that stage, `app.py` reads
`OverlayWindow.absolute_selection()` when the backend starts rather than
trusting the rect handed over at commit. Filming the rectangle first
dragged would make the ready stage's handles a lie.

### Why

The overlay paints a **frozen** capture across its whole surface --
`drawImage(rect, self._base_layer_image())` in `overlay.py` -- including
inside the selection. That is the project's one architectural rule working
as intended: grab the entire virtual desktop once, then run everything
downstream against that still frame.

So there is nothing to see through. Dropping the scrim to 28% over a frozen
frame does not reveal what is being filmed; it reveals a dimmer photograph
of the moment the snip started. Worse, `org.gnome.Shell.Screencast` records
the *composited screen*, so an overlay left up would put that photograph
into the file -- the recording would be a still image of the desktop with a
scrim over it.

The prototype does not hit this because its desktop is a static mock: a
frozen frame and a live one look identical there, which is exactly the class
of thing a running prototype cannot tell you.

### What it would take

A real hole -- `CompositionMode_Clear` over the selection on a translucent
window, plus an input mask so clicks still reach the desktop underneath.
That is feasible on a compositing desktop and unverified on Wayland, which
this project has never run on at all (TODO.md). It is a piece of work in its
own right, not a detail of this redesign, and it trades against the one rule
CLAUDE.md says is not negotiable.

### What this costs

The scrim drop, the red frame and the live dimension chip are all stage-5
chrome on a surface that no longer exists by stage 5. The bar carries the
whole live state instead: red border, red clock, and Stop.

It also takes rule 1's other half with it. The handoff centres every
post-selection bar **on the selection, 16px below** -- which reads as
attached to the region only while the region is still drawn, scrimmed and
framed around it. Once the overlay goes, a bar below a mid-screen region is
a lone pill floating in the middle of the screen with nothing to belong to,
which is a real complaint this project already had and already fixed:

> The HUD floats in the middle of the screen. It should sit at the top, the
> way the chooser and floating bar do.

So the bar was **top-centre of the monitor being recorded**, moved below
the region only when the region itself covers that strip.

**Since reversed -- see §9.** The bar is under the region again, as the
handoff draws it. The complaint above predates the ready stage: the region
is now drawn from arming to Stop, by the overlay while it can be reframed
and by `RegionFrame`'s outline once it is rolling, so a bar under it always
has something to belong to. Top-centre was then the thing that floated --
the region was reframed below it while it stayed put.

---

## 5 · Stopping lands the file; the bar says so and offers to bin it

**The handoff says** (§6): stopping shows *"split action → divider →
summary chip (`00:27 · 11.3 MB · webm`) → discard"*, and then *"the same
destination logic as stills"* -- so the file lands when the user picks a
destination, after the recording has stopped.

**We land it on Stop**, and leave the bar up for six seconds carrying the
summary and Discard, with no destination button at all.

### Why

The destination was already chosen, in the chooser, before recording
started. Asking again afterwards is asking the same question twice, which
this handoff objects to elsewhere in its own words -- and the common case is
record, stop, paste. A click between "stop" and "the file exists" is
friction on the path that gets used most, every time, forever.

The half of stage 6 that earns its place is the other half: **seeing what
you got, and being able to throw a bad take away without going to find the
file.** That needs no confirmation step -- only for the bar not to vanish
the instant it stops.

So: `00:27 · 11.3 MB · webm` and a Discard button, for
`FlowMetric.DONE_LINGER_MS`. Left alone it dismisses itself and the file
stays; that timer is a dismissal, not a discard.

### If the confirm step is wanted back

`RecordingBar.set_done()` still takes a `destination`, and passing one puts
the accent action back exactly as the handoff draws it. It is opt-in rather
than the default because wiring is what makes it honest: a bar showing
"Copy" whose `destinationClicked` nobody connected is a visibly-enabled
control doing nothing, which is the failure this whole redesign exists to
remove. Do not pass one without connecting it.

---

## 6 · The stills bar keeps its mode chip -- WITHDRAWN

**The handoff says** (rule 2): *"There is also no `Region ˅` chip on the
post-selection bars: mode cannot change once a selection exists, and a
control that opens a menu it can't act on is a lie."*

**We keep it.** The rest of rule 3 is built as written -- the action group
leads the bar, before a divider, and Save is the only accent-filled control
in it.

**This divergence was wrong and has been withdrawn.** The chip is gone
from the overlay's bar, as the handoff says.

### Why it was claimed

The premise looked untrue here: in the prototype the chip is decorative,
but in this build it opened the capture-mode popover, which genuinely
re-arms the mode after a selection exists. Deleting a live control on the
strength of a sentence about a dead one seemed like following the letter
past the point.

### Why that was wrong

Because the rule was never only about the chip. Looking at the rendered
prototype rather than the prose, the post-selection bar has no mode
control *and* Esc steps back a stage -- those are one design, and taking
half of it is what makes the other half look unreasonable. Keeping the
chip meant the bar carried the second place to change mode and was wider
than the design for it.

So the chip went, and Esc gained its third stage: ink, then the selection
(back to choosing, with the mode still set), then out. Nothing was lost;
the way back moved to where the handoff puts it.

The review window's bar keeps the chip. It has no chooser behind it to
step back to.

### What did change

The chip used to be the accent-filled control, which put the brightest
thing on the bar on a mode switch rather than on the control that finishes
the snip -- and Save, the actual primary action, trailed the whole bar so
it moved every time the tool group changed width. The accent moved to Save
and Save moved to the front; the chip is neutral now and sits with the
tools it belongs to.

---

## 7 · Eleven tools in the stills bar, not eight

**The handoff says** (§3a): *"split action button → divider → 8 tools →
divider → undo, clear ink"*, and `ANNOTATION_TOOLS` lists exactly eight.

**We ship eleven.** Ellipse, Line and Crop stay. (Crop has since gone: it drew
a dashed box and cropped nothing -- #78, `../bars/divergences.md` §7.)

### Why

This one is older than this handoff and already recorded against the
previous one -- see the note on `TOOLS` in `design/tokens.py`. `shapes.py`
has always fully implemented all three; the redesigned chrome simply stopped
naming them, so the bar offered eight of the eleven the owner had asked --
before any redesign started -- to keep, having tried them and found they
worked. That instruction outranks a handoff's tool count, the same way the
16x16 minimum selection does.

They are not three more bar buttons: the handoff's own guidance for a tool
that does not fit the eight is a submenu off an existing button, and that is
where they live -- behind the rect button's popover (`ShapeToolPopover`).
So the bar still reads as eight, which is what the rule was protecting.

### What this means for the token merge

`ANNOTATION_TOOLS` is not merged. Everything in it already exists here as
`TOOLS` + `SHORTCUTS` + `TOOL_HINTS`, covering eleven tools instead of
eight; adopting the handoff's list would delete three of them. Same for
`CAPTURE_MODES`, for a different reason: its shortcut letter and next-step
hint are already `MODE_KEYS` and `MODE_NEXT_STEP`, the latter word for word.

---

## 8 · No IBM Plex

**The handoff says** the chrome is IBM Plex Sans and every numeral, dimension,
clock, size and shortcut is IBM Plex Mono, both shipped with the app, and that
"sizes are fixed and the layout is tuned to them".

**We use the fonts already in use** — whatever `_ui_font()`/`_mono_font()`
resolve to on the platform. `design/fonts/` stays empty.

### Why

Vendoring two font families is a licensing, packaging and bundle-size task
that has nothing to do with the flow being redesigned, and it would land in
every build (PyInstaller bundle included) before a single bar was rebuilt.
Called explicitly, by the person who has to look at it: *"u dont need to
match the fonts if its a pain in the ass"*.

### What this costs, so it is not a surprise later

The handoff's fixed sizes are tuned to Plex's metrics. A substituted font
has different advance widths, so anything sized to fit exact text -- the
clock, the dimension chip, the menu widths in `FlowMetric` -- must be
measured with `QFontMetrics` rather than trusted to the token. There is
already one test skipped for exactly this reason (`test_overlay.py`, the
nav-rail budget measured against a fallback face), so the failure mode is
known: text overruns a panel that the token said would hold it.

Build to the tokens, but let anything text-sized grow to its own
`sizeHint()` rather than pinning it.

---

## 9 · The ready bar picks the ending, follows the region, and is built like the stills bar

**The handoff says** (§3b): *"Record → divider → audio → delay → divider →
Cancel"*, with Record as *"filled 10px circle + label + `↵`"*, audio as a
labelled dropdown (`System ⌄`) that opens **upward**, and a bare timer glyph
for delay. What happens to the recording is chosen in the chooser, before
the region exists.

**We add a destination chip** after the divider -- `📋 Copy ⌄`, `Save`,
`Open` or `GIF` (`tokens.RECORD_DESTINATIONS`) -- whose menu changes what
Stop does, for this recording alone. The rest of the bar follows the bars
handoff rather than this one:

- **Record is the stills split's face**, not the flow handoff's larger
  button, and `↵` is in its tooltip rather than on it. Enter still starts it.
- **Audio is a glyph with a notch**, not a labelled chip. Speaker, mic and
  struck speaker already say which source; the tooltip names it.
- **Delay shows its value once one is set** (`⏱ 3s` on an accent wash), as
  the chooser's delay flag does.
- **The bar sits centred under the region**, 16px below, and follows it
  while it is reframed; top-centre of the screen is the fallback when there
  is no room below (§4 has the history).
- **Menus open upward only where there is room**, and below otherwise.
- **The bar is glass over the frozen frame** while the overlay is up, and a
  97% fill once it has gone, instead of a flat 93% fill throughout.
- **Live, the audio glyph is a readout**: no notch, no menu.

### Why

The destination was the one decision that could only be made before the
region was drawn, from a chooser that has collapsed to a tab by the time
the Record button is in front of the user. Asked for directly: *"record and
copy to clipboard, record and download or record and open in editor --
that should be selectable from the same page you are going to click record
in"*. A choice made there is for that recording alone, like the delay beside
it; Settings' default is untouched.

It was first built as a caret on Record -- `Record & copy ⌄`, the stills
bar's own split shape -- and sent back: *"I think record and the changing
type should be separate"*. On the stills bar the split's face *is* the
destination, so one press does one thing; on this bar the face starts a
recording, and a caret on it put "change where this goes" a few pixels from
"start filming". A separate chip keeps Record a single target.

Top-centre placement was reported the same round: *"in the region the
controls should follow the region no like how screenshotting works?"*

The flow handoff's recording bar was never restyled when `../bars/`
replaced its stills bar, so the two primary actions stopped looking like one
control, which is most of what *"clean up the design of this"* was pointing
at. The rest are defects the old layout carried:

- A labelled audio chip took the bar's widest slot, and on Linux, where
  GNOME records no audio at all (§2), it spent it on a greyed word that
  could never change. The glyph stays, greyed, with the reason as its
  tooltip -- §2's rule, at a quarter of the width.
- The bar sat 12px under the top of the screen, so a menu that only opened
  upward went off it.
- A 10s countdown carried over from the chooser was invisible on the bar
  until Record was pressed and nothing happened.
- At 93% with no blur, a window title on the desktop behind the bar showed
  through it as a ghost of another control.
- Live, the audio menu still opened, and changed a source that is only read
  when the recorder starts.

## 10 · A camera glyph on the ready bar

**The handoff has no camera.** The ready bar carries one more control after
audio: a camcorder glyph with a notch, struck through while off, whose menu
lists Off and every camera there is. It is built like audio (§9): the glyph
says on or off, the tooltip names the camera. Ready stage only; live, the
bubble itself is the readout, and its own right-click menu sizes it, mirrors
it or turns it off.

### Why

The camera bubble is a recording option like the sound, and the sound is
chosen here; a camera that could only be turned on in Settings would be two
windows away at the one moment someone thinks of it. Choosing one puts the
bubble up at once, over the frozen frame, so it can be dragged where it
should be before anything is filmed. Unlike the delay and the ending, the
choice is remembered (as audio's is, §2), since someone who records with
their face on usually always does.

## The overlay chrome is cool, not warm glass

**Handoff:** overlay furniture is warm glass, `#1a1c18`. `handoff-windows.md`
puts it as a rule in both directions: "never use the overlay's warm `#1a1c18`
in a window, or the windows' cool `#191c21` in the overlay."

**Built:** one cool cast across the whole application. Every overlay neutral
was rotated to the windows' hue (~218) with its own lightness and saturation
left exactly as it was, so nothing changed weight -- a token tuned to read
over a blurred screenshot still has the contrast it was given, and the accent
is untouched.

**Why:** the rule is sound in the abstract and wrong in use. Two casts side by
side read as two applications rather than as two surfaces of one, and that is
not a subtle effect: the chooser row sat green-grey against a blue-grey
Settings window, and it was the first thing the person using it every day
noticed about either. "Its inconsistent af" is the report. A distinction a
user reads as a mistake is not carrying the meaning it was designed to carry.

What the handoff was protecting -- overlay furniture reading as *on top of*
the desktop rather than as a window of the app -- is carried by the things
that actually say it: translucency, the blur behind it, the scrim, the
shadow. Those are unchanged. Only the tint moved.
