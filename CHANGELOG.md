# Changelog

What changed in each release of Snipux, newest first. Written for people who
use it; the commit history has the detail.

## Unreleased

- **Instant snips are back on the capture bar.** The mode dropdown has a
  Then column again: Finish right away, Annotate first or Open in Edit.
  Your pick sticks for the next snip, the same as changing it in Settings,
  and the bar says Instant while letting go finishes the snip.

### Added

- **A new look.** The whole of Snipux is drawn with Entis now: Settings, the image and video editors, the bars and menus around a capture, Recents, the tour, the lessons and every question it asks. Everything is where it was and does what it did. If anything looks wrong, start Snipux with `SNIPUX_UI=qt` to get the old look. What draws it is started when you take a snip or open a window, never while Snipux only waits, so your shortcut is as quick as it was.
- **The video editor says more.** The speed is a menu, a fill or a line style is picked in one press, and an export shows how far it is.
- **Steps of a how-to guide are dragged into place**, and a dot in the tour or a lesson takes you straight to its step.
- **Pictures in Recents can be zoomed** with the wheel or a double click.
- **A Help page in Settings.** Short lessons on marking up, hiding private details, scrolling screenshots, recording and trimming, instant replay, pins, backdrops and the screen tools. Each step plays itself out on Snipux's real bars and menus, with a pointer showing exactly what to click, your own shortcut keys under the words, and a Try it now button that starts the real thing. The page also has the intro tour again, Check for updates and Send feedback, which used to be stacked at the bottom of the sidebar, which now only shows the version.
- **An AI tools page in Settings.** Connects Snipux to Claude Code, Claude Desktop or Cursor with one click, says whether each is connected, and can disconnect it again. Any other AI app gets numbered steps with the exact command and settings for the copy of Snipux you are running, ready to copy. It also says what an AI app can do with Snipux, with example requests to copy.

### Changed

- **You are told when there is an update.** Snipux looks when it starts and every few hours while it runs, and shows a card with Update now and Later, once a day at most.
- **Your version is always at the bottom right of Settings.** When there is an update, a button beside it gets it, and shows how far the download is. Press the version for the new Updates page: whether you are up to date, when it last looked, stable or nightly, and what changed in the last versions.
- **An update that was published again installs.** When the file on the server was replaced after Snipux had looked, every try ended in “not the file Snipux published”. Now it asks again and takes the new one.
- **A notification answers when you press it.** Copy and Save turn into a tick with Copied and Saved, without the button changing size. A save that did not work says so in the same place, and pressing it again tries again. Edit stays held down until the editor is on its way, and then the notification leaves. Notifications come in from and go out to the side you chose for them, and the others move up. With less motion asked for, of Windows too, they simply change.
- **Notifications stay clear of the taskbar.** Where it is, is asked of Windows each time one shows, so one can no longer end up under it after sleep, a change of monitors or a start with Windows.
- **Shortcuts in Settings are only the keys.** The box round them comes when you press Change.
- **The list of open files stands out.** Its side of the editor is lighter than the space round your picture, so you can see where it ends.
- **The mouse in a recording is easy to find.** The record bar has a button that says Mouse, crossed out when it is left out, with P as its key. Turning it off says that it stays off until you turn it back on. In Settings it is Record the mouse, first under Capture, and still on by default.
- **Export asks where to.** It opens your system's own save window with a name, a folder and the type filled in, and exports there. The arrow beside it has Export without asking, and Settings, Editor has a switch to never be asked. A recording you did not change can be saved under another name too.
- **The footer says what is so.** Opened from, Original untouched in, or Exported to, with Show in Folder. A file that was only opened is no longer called saved.
- **Settings opens much quicker.** Only the page you see is made, and the others when you go to them.
- **A window shows once there is something in it.** Settings and the others no longer come up empty and fill in afterwards.
- **A recording opens without stutter.** Its film strip and its sound are read beside the window.
- **Recents rolls out.** The line comes across the screen from its side with the pictures already pegged to it, which swing a little as it stops, and is rolled up again when you close it. With less motion asked for it is simply there.
- **A button to see a capture large.** First on every card in Recents, beside Copy and Save. Space and a double click still do it too.
- **A word too short to hide is said in a plain sentence**, which slides open under the field, and no message has a double dash in it any more.
- **The editor has settings.** The gear over the list of files slides them in over the editor, with no second window and no flash: the format and quality of an export, one folder for all of them or beside each recording, what their names end in, what happens afterwards, and list or grid. The keys of the video editor are there too.
- **Messages show where you like.** Settings, Editor has a small picture of a window: pick a corner or an edge, and Saved, Copied and the rest show there, in the editor, Recents and Settings.
- **An export is easier to follow.** A wider bar with the percent, how long is left and Cancel, and a button that says Exporting. When nothing was changed it says that the file is already finished, with Show in Folder.
- **The footer names the folder, not the whole path.** Point at it for the path; press it to open the folder, choose another or copy the path.
- **The top of the editor's file list is one slim row.** Showing only images or only videos comes once there are a dozen files.
- **More icons.** Remove, Reset, Copy, Export, Save, Choose and the rows of the menus have one. In Settings the icons move as you point at them: the camera takes a picture, the reels of the film camera turn, the scissors cut and the pen writes.
- **Snipux's own icon takes your accent color**, in its windows, the tray and the taskbar while it runs.
- **Your own list of things to hide holds hundreds.** Words, field names and patterns each have an Add button, a count, a search, newest first or A to Z, and a list that scrolls. Paste many at once, tick several to remove them together, undo a removal, or bring a list in from a file and save it out again.
- **Settings is redesigned.** A calm sidebar with the search on top, smaller switches, and rows that line up. Shortcuts show real key caps, a filename is built from parts you add and take away, the watermark shows on light and dark while you set it, and Privacy and AI tools are laid out anew.
- **Picking an accent color is instant**, and Settings and the editors open sooner: neither waits any more for cameras to be found or for the pictures of old files.
- **The webcam has its own section in Settings, Recordings.** Which camera, how big, its shape and whether it is mirrored.
- **The editors say where your file goes.** The footer shows the file you are about to write, how far an export is, with Cancel, and a message with Show in Folder once it is saved. The zoom control moved off the picture into the bar under it.
- **The editor's file list stays put.** The list and the grid are the same width and one glides into the other. The button that hid it is gone.
- The title bar of the editors has the file's name in the middle, with its size, frame rate and length beside it.
- **Send feedback and Report this crash no longer need a GitHub account.** They open the feedback page on snipux.com, with your version and system already filled in. What Snipux fills in stays in your browser until you press send.
- **Snipux now counts its users.** Once a day it tells snipux.com its version, whether it is on Windows or Linux, its update channel and how it was installed -- nothing else, and nothing about you. Turn off Count me as a user in Settings, General, to stop it.
- The bars around a selection now fade in on the spot instead of drifting in from a few pixels away, which read as a wobble.

### Fixed

- **The bar beside a selection can be moved out of the way.** It has dots at its
  start to drag it by. Before, only the thin gaps between its buttons did that,
  and nothing said so.
- **Scrolling quickly no longer loses a scrolling screenshot.** The screen is
  looked at about twice as often, so a page turned fast stays whole.
- **A scrolling screenshot of a list never skips rows without saying so.** A
  jump too far to follow is said on the bar, and scrolling back up goes on
  from there.
- **A capture started while Snipux asks something can be used.** The bar came
  up over the question, but neither a click nor Esc did anything.
- **What cannot be recorded says why.** Scroll, Browser and Webcam said only
  what they are for.
- A field with a mistake in it is marked once, around the field. A second box no longer stands around the word you typed, and nothing is called too short while you are still typing.
- **The window no longer freezes while you export.** Without ffmpeg, every frame was made by the window itself, which left it dead for a minute or more and never showed the progress. Exports now run beside it: the button answers at once, the footer counts up with the time left and a Cancel, and the window stays usable. They use a tenth of the memory too.
- **A recording opens on its picture.** The film strip and the waveform are read after the first picture is up, not in front of it.
- A recording that starts black no longer has a black picture in the editor's list and in Recents, and old recordings get a picture there too.
- What Recents says while it is empty can be read whatever is on the screen behind it.
- Copying or saving something in Recents no longer makes cards fall off the clothesline. The card stays selected and a short message says "Copied", or where it was saved; only something you delete falls.
- Copying an older picture in Recents no longer jumps to the one beside it, which in the big preview meant looking at a different picture from the one just copied.
- On Windows the AI tool no longer sometimes crashes as it closes. Every answer had been given by then, but the AI app could call it a crash.
- The AI tool no longer crashes without a word when the AI app runs with no screen, such as over SSH. It says it cannot see a screen there, and still works on pictures and recordings already saved.
- The tool drawer no longer ends in a crash notice when it slides while the bar fades.

## 1.17.0 — 2026-12-13

### Added

- **Instant replay.** Turn it on in Settings, under Recordings, and Snipux
  keeps the last minutes of your screen -- 30 seconds up to an hour, 30
  minutes unless you change it -- so you can save something after it
  happened. Press the Save replay shortcut, or use Instant replay in the tray
  menu. It can just save the whole of it, save and open it in the editor, or
  ask each time how much to keep and whether to cut it to the window that was
  in front. The saved replay is an ordinary recording in its own Replays
  folder, with a card that offers Edit, Show in folder and Delete (which can
  be undone for a few seconds). Settings shows how much disk space it will
  use, and how many replays are in the folder. It is off until you turn it
  on, the tray icon wears a red ring while it runs, and what it keeps is
  deleted when you turn it off or quit. Old replays can be deleted
  automatically after 7, 30 or 90 days -- only the ones Snipux saved, and
  only if you switch that on. It needs a recent gpu-screen-recorder, or on
  GNOME and Windows ffmpeg, which the Windows downloads and the AppImage
  include; Settings says which.
- **Nightly builds, for those who want to try what is coming.** Settings →
  General → Updates now has Stable and Nightly. Stable is the default and
  nothing changes for it. Nightly also offers the build made from the
  newest work each night, shown as a version like `1.17.0-nightly.20261213`;
  these are untested previews. Switching back to Stable offers the newest
  stable release again, even though its number is lower.
- **KDE Plasma support, on Wayland and X11.** On Plasma, Snipux now takes
  its screenshot through KWin itself, with no prompt, and sharp on scaled
  screens. Window and Active window work on Wayland. The shortcuts are set
  up in KDE's own shortcut settings, where you can see and change them. A
  pin stays where you cut it, on top. Recording works with
  gpu-screen-recorder, including the Flatpak that Bazzite ships, and full
  screen asks which screen only once. It is new and has not yet been tried
  on a real Plasma desktop: if something misbehaves, please report it.
- **Smoother recordings on Windows, when ffmpeg is installed.** If a system
  ffmpeg can use your graphics card (NVIDIA, AMD or Intel), recordings and
  instant replay are grabbed and encoded on the card: the frame rate you
  choose is the one you get, 60 included, and "Show the cursor" works.
  Settings → Recordings says which recorder will be used. Without ffmpeg
  nothing changes, and Settings says that Windows then records about 30
  frames a second. Not yet tried on a real PC.
- **"Match the monitor" frame rate** for recordings and instant replay:
  records at the refresh rate of the monitor you record.
- **A divider between the video and the timeline.** In the video editor, drag
  the line above the play button up to make the timeline taller or down to
  give the video more room. The play controls and the Video and Effects rows
  always stay in view, and the rest of the rows scroll. Snipux remembers where
  you left it; double-click the line to show every row again.
- **Report a crash in one click.** When Snipux runs into an error it did not
  expect, the notice that says so now offers Report this crash. It opens a
  bug form on GitHub in your browser, with your Snipux version, your system
  and the end of the crash log filled in. Nothing is sent until you post it.

### Changed

- **Recording on Windows and from the AppImage no longer needs ffmpeg
  installed separately.** The Windows installer, the portable exe and the
  AppImage now come with their own, so the fast graphics-card recorder,
  pausing, a recording's sound, instant replay and every export format work
  out of the box. The .deb asks apt for your distribution's ffmpeg instead.
  The downloads are bigger for it: about 45 MB more for the installer and
  60 MB more for the portable exe and the AppImage. MP4s exported with the
  included ffmpeg are written with OpenH264, as it leaves out x264.
- **Report a problem is now Send feedback**, in the tray's Help menu and in
  Settings. It opens GitHub's new bug form with your version and system
  filled in, and the form links to one for ideas. As before, Snipux sends
  nothing itself: you read it all in your browser first.
- **New licence from this version on.** Snipux is now under the Functional
  Source License (FSL-1.1-MIT): free to use, change and study, for anything
  but selling it or making a product that competes with it. Each version
  becomes MIT two years after its release. 1.16.0 and every earlier version
  stay MIT.
- **Pictures and recordings fit the editor.** A screenshot or a recording now
  opens as large as the editor can show it whole -- a small one is no longer a
  little box in the middle, and a big one is no longer cut off -- and keeps
  fitting as you resize the window. The zoom box shows the real size (100% is
  one pixel for one pixel) and has a Fit button. Click the percentage to see
  it at 100% and click it again to fit it, or press Ctrl+1 and Ctrl+0.
- **Recents' clothesline scrolls smoothly** with a touchpad or a mouse
  wheel, following your fingers instead of jumping a whole snip at a time,
  and settles on a snip when you stop. It gives a little at either end.
- **Ctrl+Alt+D draws on the screen** straight away, without opening the
  tray first. If you already gave that key to another Snipux shortcut, or
  turned the Draw on screen shortcut off, nothing changes. Change it or turn
  it off in Settings → Shortcuts.

### Fixed

- The editor opens a recording straight away the first time, instead of
  pausing while the video player starts up.
- The editor's title bar shows the Snipux logo again.
- On Windows, recording a whole screen -- a full-screen game, say -- keeps
  the recording bar at the top of that screen, where you can press Stop. It
  stays out of the video. Before, it went to another monitor or away
  altogether.
- When there is no bar, the notice now names your record shortcut. Pressing
  it, or the snip shortcut, stops the recording.
- On Windows, picking a window to record over a full-screen game picks the
  game. Before, it could pick a window behind it, sometimes on another
  monitor. Snipux's own screen and the see-through overlays some apps draw
  over games are no longer offered as windows either.

## 1.16.0 — 2026-12-12

### Changed

- **A tool's options slide out from behind the snipping bar.** Pick a tool
  and a drawer opens on the far side of the bar from your selection, one row
  the same width for every tool: the tool's family (rectangle, ellipse,
  arrow, line, callout; or blur, pixelate, blackout, spotlight), its colour,
  a width slider with a live preview, and solid, dashed or dotted, outline or
  filled, one arrowhead or two. It stays open while you draw and changes in
  place when you pick another tool. Click the tool again, or press **C**, to
  slide it shut. The family buttons on the bar no longer open a menu.
- **One colour button instead of a row of swatches.** It opens a picker with a
  shade square, a hue slider, a hex field, pick-from-screen and your recent
  colours.
- The Copy and Record arrows point right, and turn up or down toward wherever
  their menu actually opened.
- The highlight on the bar's tool in hand, and on the choice in each drawer
  group, glides to the next one. Set `SNIPUX_REDUCED_MOTION=1` for no
  animation at all.

### Added

- **Pen, pencil and marker.** The pen draws as a pen, a thin slightly rough
  pencil or a broad flat translucent marker, with an opacity slider; the bar's
  pen button shows which.
- **Numbered steps can start at any number**, and their size is a slider.
  The step drawer also has check, cross and star stamps and all the others.
- **Move has a drawer** to duplicate the selected mark, bring it to the front,
  send it to the back or delete it. **The eraser's** has Erase all. Both can be
  undone.
- Text's drawer has Sans, Serif, Mono and Hand, bigger and smaller, bold, and
  the dark label behind it. Blur's has its strength, the spotlight's how dark
  it dims, and every redaction tool has Hide sensitive.
## 1.15.1 — 2026-12-12

### Fixed

- Installing a new Snipux while an older one is still running, including one
  installed with pip and then uninstalled, now replaces it: the old one is
  asked to quit and the new one starts in its place, and the Start menu and
  Startup entries point at the new one even if it cannot start. Before, the
  new one handed over to the old one and nothing appeared. If the old one
  will not quit, Snipux says so.

## 1.15.0 — 2026-12-12

### Added

- An AI tool using Snipux can ask you to show it something: the snipping
  overlay comes up with its question across the top ("Show me the error"), and
  what you snip goes to it as well as where your snips go. Press Esc to say no.
  It can also copy a picture or recording to your clipboard, and trim a
  recording, cut the pauses out of it or save it as another format, each as a
  new file beside the recording.

## 1.14.0 — 2026-12-12

### Added

- **AI tools can use Snipux.** Add `snipux mcp` to Claude Code, Claude Desktop,
  Cursor or another tool that speaks MCP, and it can take screenshots, record
  the screen, read the text on it, and annotate and beautify pictures. What it
  makes goes on your Recent list, and it can open it in Snipux's editor for
  you. Nothing changes until you add it. See [docs/MCP.md](docs/MCP.md).
- On Windows and on GNOME you can record the microphone and the computer's
  sound at the same time. As on other Linux desktops, each is also saved on a
  track of its own, so the recording editor can split them: move, trim or
  mute your voice without touching the rest. On Windows the separate tracks
  need ffmpeg installed; without it you get the two mixed.

## 1.13.1 — 2026-12-11

### Changed

- The recording editor's export menu is just the formats now: no sentence under
  each one, and options that cannot be used are greyed out.

### Fixed

- The "Discard changes?" box that comes up when you quit with unsaved edits
  was black on black on some dark setups, so it looked frozen. Its words and
  buttons are readable now.

## 1.13.0 — 2026-12-11

### Changed

- **The image editor has a new tool bar, at the bottom.** Picking a tool
  opens its options right above it: colour, size with a preview, and for
  shapes the style. Click the tool again to put them away. One colour is shared
  by every tool, and each keeps its own size.
- With Move, clicking a mark lets you recolour, resize, duplicate or delete it.
- Arrows can have a head at both ends. Step numbers and spotlight darkness have
  sliders.
- Crop, Spotlight, Redo, Callout and Stamp are under the **⋯** button.
- Some keys changed in the image editor: **N** is a numbered step, **S** a
  spotlight, **C** crops and **M** moves.
- **The editor's file list can be filtered** to images or videos, and shown as a
  list or a grid of pictures. Recordings show how long they are.
- **Click the name at the top of the editor to rename the file.**
- The backdrop button now sits beside Copy and Save: click it to turn the
  backdrop on or off, or the arrow next to it to choose the background, padding,
  corners and shadow. There are new backgrounds, and a box to **add it to every
  new capture** (also in Settings).
- Cropping can be held to 16:9, 4:3 or a square.
- Save has a menu with Save As (**Ctrl+Shift+S**), Copy as file path and Show in
  Folder.
- **The recording editor has a new timeline.** Everything done to a recording is
  a coloured block on its Effects row: drag it to move it, drag its ends to
  make it longer or shorter, and press **Delete** to remove it.
- **✦ Effects** opens a shelf of Cut, Speed up, Slow down, Zoom and Hide. Click
  one to add it at the playhead, or drag it onto the timeline.
- **Slow motion** is new. The sound is slowed with the picture and keeps its
  pitch.
- **I** and **O** trim at the playhead, and the arrow keys move a tenth of a
  second (a second with **Shift**).
- The drawing tools are behind the pencil button. Trim at the playhead, Cut
  silence, Hide sensitive and the click effects are under **More…**.
- The arrow beside Export saves as GIF, WebM, **audio only (.m4a)** (needs
  ffmpeg) or the current frame, and shows the file in its folder.
- **Your microphone and your computer's sound are recorded as separate tracks**
  (on Linux, with gpu-screen-recorder), and the file still plays normally
  anywhere. Open it in the editor with ffmpeg installed and each has its own
  row: split one off the video to slide it, trim it, set its volume, mute it or
  remove it, and **Export this track** to save it alone. These changes are heard
  in the export, not the preview. Recordings made earlier cannot be split.

## 1.12.0 — 2026-12-11

### Changed

- **Snipux is leaving pip.** This is the last version published there. If you
  installed it with pip, pipx or uv, switch to the installer on Windows or the
  AppImage on Linux; your settings carry over.
- The one-line install commands now download the installer or the AppImage.
  Neither needs Python, and both update from the tray.

## 1.11.0 — 2026-12-11

### Changed

- Clicking the tray icon opens Settings instead of Recents.
- Clearer names: Measure the screen is now **Screen ruler**, Record steps is
  **Make a how-to guide**, Draw on screen is **Draw on the live screen** and
  Show the tour is **How to use Snipux**.
- The tray menu is shorter and in groups. The screen tools are under **Tools**,
  the tour and Report a problem are under **Help**, and Discard recording only
  appears while you are recording.
- Once you pick an area, the capture bar goes away instead of folding to a tab
  at the top of the screen. A small label by your selection shows the mode;
  choose where it sits, or turn it off, in Settings → Screenshots. Press
  `Space` to get the bar back.
- Capture modes you cannot use are just greyed out in the capture menu, without
  a note beside them.

### Fixed

- Snipux started from a terminal and from a keyboard shortcut no longer end up
  as two copies running at once, which happened where the terminal sets
  `TMPDIR` to `/tmp`.
- Keyboard shortcuts on Hyprland answer faster where `nc` is not installed,
  as on Omarchy: they use `socat` instead. Run `snipux --setup` once to update
  shortcuts you already have.
- Fixed an error written to the crash log when a bar or menu closed.
- The eyedropper's magnifier is a round lens with a ring around it. It had no
  edge, so over a plain background it looked like a glitch on the screen.
- Snipux installed with pip or pipx now updates itself from the tray, like the
  other builds, instead of asking you to run a command. If the update cannot
  be installed, nothing changes and the update window says why.

## 1.10.0 — 2026-12-11

### Changed

- **The capture menu is in three centred columns** (Area, Window, Screen).
- **Hide sensitive is a button on the capture bar**, next to What to capture,
  instead of a row in the menu. It is greyed out while recording, which cannot
  black anything out yet.
- **The capture menu is shorter.** Its rows no longer show shortcut keys or
  the size of Last region. The delay before a snip is in Settings → Screenshots
  now, and each snip starts with it, so the menu no longer has a Delay row.
  "After selecting" was already in Settings and is only there now.
- **The annotation bar has no colour dot.** Click a tool that has options
  (pen, shapes, text and so on) and its options slide out beside the bar:
  colour, thickness and whatever else that tool takes. Click the tool again to
  close them.
- **The camera bubble can be round, oval or square.** Pick it from the bubble's right-click menu, or in Settings → Recording.
- **Drawing no longer moves what you have already drawn.** A drawing tool
  always draws; use Move (the arrows at the left of the bar) to move or resize
  a mark.
- **The area's border is twice as thick**, so it is easier to line up.
- **The area's corners are white L-shaped brackets**, easier to see and grab.
- **Text has no box behind it by default.**
- **The eyedropper has its own cursor**, and its colour readout has a light
  edge so it shows on a dark picture.
- **Once you pick an area, the capture bar folds to a small tab** that shows
  the mode. Click it, or press `Space`, to open the bar again.
- **The confirmation card has no shadow around it.**
- **Settings shows the Snipux icon**, with room above it, and a tick when a
  change is saved instead of a standing line of text.
- **A new snip no longer starts on your last region** just because you picked
  it once. There is a switch for that now, in Settings → Screenshots.
- **Per-tool colours read "Default"** where a tool follows your default colour,
  and no longer cut the words off.
- **The magnifier only shows when you pick a colour.** It no longer pops up
  while you drag an area. The colour picker now has its own button on the
  toolbar, next to the colour (`I`).
- **Switch between screenshot and video without starting over.** The bar at
  the top stays while an area is selected: pick screenshot or video there, or
  press `Tab`, and the same area is kept, marks and all.
- **The Stack view of Recents leaves your screen as it is**, with no dimming or
  blur beside it.

- **Recents has been redesigned.** Bigger cards that say which window each was
  taken of, with a search box, a count and a view switch at the top. A click
  selects a card and a double-click or `Space` previews it. `Enter` copies,
  `Ctrl+S` saves, `E` edits, `P` pins, `Delete` deletes and `G` switches views.
  Copying leaves Recents open. Ctrl+click picks cards to join or compare.
- **Recents has a new Grid view**: everything at once, under Today, Yesterday
  and earlier, with filters for screenshots, recordings and pinned.
- **Recents keeps the last 100 captures** instead of 20. Copies that were never
  saved are still held in memory only, up to 256 MB of pictures.
- **Pin now keeps a capture in Recents** until you unpin it, even after a
  restart; pinning something you only copied saves a private copy of it for
  that. Keeping a snip on top of your screen is now **Float on screen**.
- **Deleting in Recents can be undone** for a few seconds, and nothing is
  removed until they are up.
- **The screen you snip on has been redesigned.** A small bar at the top picks
  screenshot or video (`S`, `R`) and what to capture; delay, **After
  selecting** and Hide sensitive are in its dropdown, which `Space` opens. It
  moves to the bottom when your selection is in its way. A choice of what
  happens after selecting is for that snip only.
- **One row of icons under your selection** replaces the old toolbar, ending in
  a green button that follows **Finish with**. The arrow beside it holds Copy,
  Save, Edit and Pin, and the one you pick becomes the button from then on.
  Hide marks (`Ctrl+H`), Clear all marks (`Ctrl+Backspace`, with Undo), Hide
  sensitive and the watermark are under **…**.
- **Some keys on that row have moved.** `X` is the eraser, `E` opens Edit, `C`
  opens colour and width, numbered steps are on `N` and the callout on
  `Shift+C`. Press `B` again for Spotlight and the other ways of covering
  something up. `Ctrl+S` saves.
- **Move, resize or delete a mark with any tool** except the eraser. Click a
  label to restyle it from the bar above it (typeface, size, bold, background,
  colour), or double-click it to change the words.
- **Drag the edge of a selection to move it.**
- New marks start out yellow, and the style popup keeps the custom colours you
  picked last.
- **Esc closes the snip at once**, even with marks on it. While you are typing
  a label it ends the label and keeps it.
- **A new bar for recording.** Turn the microphone, computer sound, webcam and
  pointer on and off right there (`M`, `A` and `W` for microphone, sound and
  webcam), choose which microphone, and the start delay is remembered. `Esc`
  during the countdown goes back instead of closing. The webcam bubble sizes
  itself to what you record, and the screen is no longer dimmed while it
  records.
- **While recording**, a small bar shows the time and how loud your microphone
  is, with Pause, Stop and Discard.
- **Record your voice and the computer's sound together** with GPU Screen
  Recorder, as used on Hyprland.
- **A card in the corner replaces the notification** after a screenshot or
  recording. It says what happened and what was captured, over a thumbnail you
  can click to edit or drag into another app. **Save** and **Edit** sit under a
  screenshot, **Copy file** and **Open folder** under a recording. It stays five
  seconds, longer while the pointer is on it, and up to three stack up.
  GNOME on Wayland keeps the notification.
- **Choose where that card shows**, in Settings → General: any corner, or the
  middle of the top or bottom.
- The review window is now called **Edit** everywhere.
- **Settings has been redesigned.** Six sections (General, Shortcuts,
  Screenshots, Recording, Markup, Privacy), a search box that finds any
  setting, and no Save button: a change applies as you make it. Each shortcut
  says whether its keys are already taken, **After capture** is now two
  choices (what happens, then Copy or Save), GIF is a **Format** of its own,
  per-tool defaults are one table, and the Hide sensitive list is edited as
  tags, with **Open file** for editing it as text. Under GNOME's own recorder
  the Recording page now says WebM, which is what it writes.
- **Callout.** Press on the thing to point at, drag to where the words should
  go, and type. The box opens where you let go, looks like a Text label, wraps
  its words and grows as you type, and its tail can point any way, any length.
  A click places a box with no tail, and a callout with no words is not kept.
- Where there is still a notification, it shows a thumbnail of the snip
  instead of a blue information icon, and other messages show the Snipux logo.
- **The notification after a screenshot has buttons** on GNOME and other
  Wayland desktops: **Open** and **Edit** once it is saved, **Edit** and
  **Save a copy** when it was only copied. It shows the snip's size, and for a
  saved one how big the file is and where it went. Clicking it opens Edit.
- Snipux now runs on PySide6, Qt's own Python bindings. Nothing changes in
  use. The downloads carry `THIRD-PARTY-NOTICES.md`, with the licences of Qt,
  PySide6 and FFmpeg, and "Report a problem" names the PySide6 version.

### Added

- **Freeform capture is back.** Pick Freeform (`O`) and draw round what you
  want; the picture keeps that shape and is transparent outside it.
- **Webcam photo.** Pick Webcam (`C`) and Snipux takes one still picture from
  your camera, then copies, saves or opens it as any snip. It uses the camera
  you chose in Settings → Recording.
- **Print Screen can be a shortcut on its own**, as well as with Ctrl, Alt,
  Shift or Super. If your desktop already uses it (Omarchy and GNOME both do),
  Snipux says so; free it there first. On Hyprland it has to be freed before
  Settings can even hear the key.
- **Copy and save at once.** Set **Finish with** to **Both** (Settings →
  Screenshots) and a snip is saved to your folder and put on the clipboard,
  with one notification for the two. Copy on the bar and Ctrl+C still only
  copy.
- **Two switches in Settings → General**, both on: turn off the "Copied" and
  "Saved" notifications (errors and warnings still show), or turn off the
  daily check for updates. **Check for updates** in the tray still works.
- **Save screenshots as JPEG.** Pick PNG or JPEG under Settings →
  Screenshots → Saving, with a quality slider for JPEG. Anything transparent
  comes out white in a JPEG. The clipboard is unchanged.
- **Pin works on Hyprland.** A snip can now be kept on top of everything else
  there too.
- **Clicks are seen on Hyprland**, so Zoom in on clicks and Record steps work
  there as they do on X11, shortcut captions included.
- Where ffmpeg is missing, Snipux now says which command installs it, and the
  `.deb` installs ffmpeg and tesseract along with itself.
- **Snipux speaks your language.** Spanish, Brazilian Portuguese, German,
  French, Japanese and Simplified Chinese, as well as English. It follows the
  system's language, or pick one in Settings → General → Language; the
  change shows the next time Snipux starts.
- Hold Shift while drawing for a straight line or arrow at 45° steps, or a
  square or circle.
- A magnifier follows the pointer while you drag out or resize a selection.
- Shift+click with the eyedropper copies the colour as `rgb(…)`.
- `snipux --grab shot.png` writes the whole desktop to a file, or to standard
  output with no file name.
- Choose the colour and size of click rings in Settings → Recordings.
- **Shutter sound.** Turn it on in Settings → Screenshots to hear a camera click when
  a snip is copied or saved. Off to begin with.
- **Play part of a recording faster.** In the video editor, Shorten… (or `F`,
  once where it starts and once where it ends) plays that stretch 2× faster;
  its label on the timeline makes it 4×, 8× or normal again. Exports and the
  length shown follow it, and zooms and marks stay on their moment.
- **Cut silence.** Shorten… → Cut silence finds every pause over a second and a
  half and cuts it out, keeping a quarter of a second either side so no word is
  clipped. Ctrl+Z puts them all back at once, and in the video editor it now
  takes back a cut made with `X`, and Reset, too.
- **Camera bubble.** Show yourself in a round bubble in the corner of a
  recording: pick a camera from the camera button on the recording bar, or in
  Settings → Recordings. Drag it where you want it, right-click it for its size.
  Off to begin with.
- **Draw on screen.** Pick it from the tray to draw over everything on the
  screen with a pen, highlighter, arrow, box or ellipse, to point something out
  on a call or in a recording. Marks fade after a few seconds unless you turn
  Fade off. Esc or Done when finished. Give it a shortcut in Settings → Shortcuts.
- **Hide sensitive in recordings.** The video editor's Hide sensitive button
  blacks out passwords, keys and card numbers for as long as they are on
  screen. Each box can be moved, retimed or deleted, and one Ctrl+Z takes them
  all away.
- **Stamps** (`K`): click to drop a check mark, cross, star, warning sign,
  question mark, info sign, heart, thumbs up or pointer, or a NEW, FIXED, BUG,
  TODO, OK or NO badge; drag to make it bigger. Click the Stamp button again to
  choose which, and Snipux remembers your choice. Works in the image and video
  editors too.
- **Spot the difference.** Ctrl+click two snips in the recents and press
  Compare: every change from the older one to the newer gets a box, with a count
  of them, over the newer one or side by side. Edit opens it in the image editor.
- **A short tour** the first time Snipux starts: six pages that show your
  shortcuts. See it again with **Show the tour** in the tray menu or Settings.

### Fixed

- On Omarchy, a maximised window no longer shrinks and slides back after a
  capture, or when Recents opens.
- The small card that confirms a capture no longer flashes before it slides in.
- Dragging a new area while a recording is ready to start now moves the
  recording there, instead of saying one is already running.
- Recents no longer hides its title, search box or top bar under your
  desktop's panel.
- Opening Snipux while it is already running shows Settings instead of taking a
  screenshot.
- On Windows, a silent install (winget, scripts) now starts Snipux, so it is in
  the tray and the Start menu straight away.

## 1.9.0 — 2026-12-02

### Added

- **Zoom in on clicks.** Open a recording in the editor and Clicks… zooms in
  wherever you clicked while recording, with a ring round each click and your
  shortcuts as captions if you want them. Zoom in (Shift+Z) does it by hand,
  anywhere. Clicks are seen on Windows and X11; Wayland lets no program see
  them. Shortcuts are off until you turn them on in Settings → Saving, and what
  you type is never kept.
- **Copy text from anywhere.** Ctrl+Alt+C, or the tray, then drag over the words:
  they are on your clipboard, in no picture. QR codes are read too, with nothing
  to install.
- **Measure the screen.** Point at anything for how wide and tall it is, or drag
  for a distance. It is in the tray, with a shortcut if you give it one.
- **Record steps.** Do something once and get a numbered how-to: a picture at
  every click, with a circle where you clicked. Add words, put them in order, and
  save it as a web page, a PDF or one picture. On Wayland press Take step
  yourself.
- **Backdrop.** In the image editor: put a picture on a background with round
  corners and a shadow.
- **Search your recents.** Start typing on the clothesline or the stack to find a
  snip by the words in it. The words are read into memory, and kept nowhere.
- **Join snips.** Ctrl+click several in your recents and join them side by side
  or one under the other, with arrows between them or Before and After on them.
- **Drag a snip out** of your recents into a chat, an email or a folder. A copy
  still never goes on your disk.
- **Accent colour.** Settings → Tray & startup → Looks: pick one, or follow your
  desktop's.
- **The clothesline moves.** Snips drop onto the line when it opens, and what you
  delete falls off it.

### Changed

- **Big buttons on your recents.** Point at anything on the clothesline or in the
  stack and Copy, View and Delete show up large in the middle of its picture,
  instead of two small ones in its corner.

## 1.8.1 — 2026-12-01

### Fixed

- **Updating the AppImage works on Arch, Omarchy and Fedora.** It looked for
  security certificates where only Ubuntu keeps them, so every check said "Try
  again when you are online". A broken version cannot fetch this one: download
  the new AppImage once, or run
  `SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt ./Snipux.AppImage --update`.
- **Checking for updates works on a fresh Windows.** Windows downloads most
  security certificates only when one of its own programs needs them, and
  without GitHub's every check said "Try again when you are online".

### Changed

- **A failed update says what failed**, such as a certificate, a full disk or an
  error from GitHub, instead of always saying you are offline.

## 1.8.0 — 2026-12-01

### Added

- **Recents as a stack.** If the clothesline is not for you, Settings → Tray &
  startup → Show recents as: Stack shows the same things in a strip the height of
  the screen, down the side your tray is on.

### Changed

- **More recents.** Up to 30 copies and 20 saves are kept, where it was 10 and 5.
  Very big pictures take more room, so fewer of those are kept. The tray's own
  menus are as short as before.
- **Show clothesline is now Show recents**, and its shortcut is the Recents
  shortcut. It is still Ctrl+Alt+H.
- **On Wayland, what you copy stays in memory** all the way. `wl-copy`, which
  keeps the last copy for pasting after Snipux quits, could leave it in a file on
  disk.

## 1.7.0 — 2026-12-01

### Added

- **Crop a screenshot in the editor.** Crop is the first of the tools: drag out
  the part you want and press Enter. Press it again to change it.
- **The clothesline.** Press Ctrl+Alt+H, click the tray icon or pick Show
  clothesline, and everything you copied and saved lately hangs on a line across
  the monitor you are on. Click one to see it big, then copy it again, edit it,
  pin it, save it, show it in its folder or delete it. Deleting a saved file
  puts it in the trash. It takes the place of the history list, and Show history
  is now Show clothesline.
- **A clothesline shortcut**, Ctrl+Alt+H: press it again to put the line away.
  Change it or turn it off in Settings. On Linux an update does not bind it by
  itself: press Save in Settings once, or run `snipux --setup`.
- **Recordings show their first frame** there, in the tray menu and beside the
  editor.
- **Ctrl+C and Ctrl+S in the editor** copy and save what is open, or export it
  when it is a recording.

### Changed

- **The editor is one tool for screenshots and recordings.** The drawing tools
  are there as soon as a file opens, with no Edit button to press first, in the
  same place for both. The buttons along the bottom are the same for both too,
  and Crop has moved up to the tools.
- **On a recording**, drawing pauses it, and with Select a click on the picture
  plays it. Start here, End here and Loop are now Shift+I, Shift+O and Shift+L,
  for the plain letters pick tools.

## 1.6.1 — 2026-11-29

### Changed

- **Updating has a window.** Check for updates opens it, and everything happens
  there: what was found, an **Update now** button, how much has been downloaded
  with a bar and a Cancel, and what went wrong if something did. When the new
  version opens it says so. The tray's Update item opens it too, and reads
  "Downloading X…" meanwhile; hiding the window does not stop the update. The
  Windows installer now shows its progress as well. All of this starts with the
  first update made *from* this version.

### Fixed

- **An update that lost its connection halfway** says it could not be
  downloaded, and gives up after a minute of nothing arriving rather than five.

## 1.6.0 — 2026-11-29

### Added

- **The portable `snipux.exe` updates itself on Windows.** Pick Update to X in
  the tray, as with the installer and the AppImage: the new version is
  downloaded, checked, put in place and started. If it does not start, the
  version you had is put back and Snipux tells you. The version you are on now
  still has to be replaced by hand once: quit Snipux, then download the new
  `snipux.exe` and run it.
- **Record what the computer plays, on Windows.** Pick System from the audio
  menu on the recording bar and the sound you hear goes into the recording with
  the picture, with nothing to install. It follows you to headphones plugged in
  halfway. If there is nothing to listen to the recording goes on without it,
  and you are told.
- **Scrolling screenshots.** Choose Scroll (`S`) above the screen, frame the
  part that scrolls, and scroll down: Snipux joins what it sees into one tall
  picture, in any program. Press Done, or your snip shortcut, when you have
  enough. It says so when you go too fast, and scrolling back up does no harm.
  On Windows, X11 and Hyprland; greyed on other Wayland desktops.
- **A shortcut that goes straight to recording.** Ctrl+Alt+R opens the same
  overlay as Ctrl+Alt+S, already switched to Record: drag a region and it is
  ready to record. Nothing records until you press Record, and while a
  recording is running either shortcut stops it. Change the key under **Record
  shortcut** in Settings, or press **Clear** to have none;
  `snipux --setup --record-shortcut 'Super+Shift+V'` (or `off`) does the same
  from a terminal. Snipux never takes a key something else already uses: it
  tells you and leaves that alone. **On Linux, updating does not turn it on**:
  open Settings and press Save, or run `snipux --setup`. On Windows it works
  the next time Snipux starts; on a keyboard with AltGr, AltGr+R fires it too,
  so pick another key or clear it if that gets in the way of typing.

### Fixed

- **Save As… works in the editor.** The button reported an internal error.
- **A rare crash of the running Snipux**, when something connected to it and was
  slow to say what it wanted.
- **A snip no longer shrinks your maximised windows.** On Omarchy, a window
  maximised on a workspace in the floating layout dropped back to its small
  size the moment a snip started, on every monitor, and stayed that way
  after the snip. It now looks the same after a snip as before it. The same
  goes for starting a recording.
- **The keyboard works after snipping an open menu.** On Omarchy, taking a
  snip while another program had a menu or dropdown open left every key
  going to that program: Esc closed its menu, then nothing Snipux listens
  for did anything until you clicked on the snip. Snipux now takes the
  keyboard as soon as that menu closes. The first key still goes to the
  menu -- nothing can take the keyboard from an open one.
- **The countdown's "1" leaves the screen before a recording starts.** It stayed
  in the middle of the region until you pressed Stop.
- **A recording that cannot be exported to MP4 says so** where Snipux could stop
  with an error instead.
- **A settings file edited by hand cannot stop Snipux working.** A value that
  makes no sense is ignored, whatever it is.

## 1.5.0 — 2026-11-28

### Added

- **Draw on a recording.** The player has the same Edit button and the same
  tools the image editor has: arrows, boxes, text, steps, blur, pixelate,
  blackout and spotlight. What you draw is in whatever you export -- MP4, WebM,
  GIF or a single frame.
- **Choose when a mark shows.** Select one on a recording and press Show from
  here or Show to here, or drag the ends of its bar under the timeline. Marks
  you leave alone stay on the whole clip. `,` and `.` step a frame at a time.
- **Change a mark after you draw it.** In the editor, Select (`V`) picks one
  up: drag it to move it, drag a handle to resize it, change its colour, size
  or fill in the style popover, or press Delete. Arrow keys nudge it, and a
  double-click edits the words of a label or callout. Every change can be
  undone.
- **Cut out the middle of a recording.** Press `X` (or Cut from here) where the
  cut starts and again where it ends. Playing skips what is cut, you can drag
  its edges on the timeline, and its × puts it back.
- **Crop a recording.** Press Crop, drag out the part of the picture you want,
  and press Enter. Press it again to change it.
- **GIFs without ffmpeg.** Exporting one, and recording straight to one, works
  on every computer now.
- **One editor for screenshots and recordings.** Both open in the same
  window now, with everything you have open, and everything you saved
  lately, down the left side as thumbnails. Click one to switch. Your marks
  and your trim stay where you left them, so switching never asks you to
  save first. Ctrl+Tab goes to the next file, Ctrl+W closes one, and the
  button at the left of the title bar hides the list.

- **`snipux --history` and `snipux --quit`**, for desktops with no tray icon.
  Both are also under Snipux's icon in the app menu once `snipux --setup` has
  been run again.

### Changed

- **Exporting an MP4 without ffmpeg is faster.** It always took as long as the
  clip plays; now a small one takes a second or two. Large, busy clips and GIFs
  can still take about as long as they play.

- **Settings, the editor and the history work without a mouse and with a screen
  reader**: every control says what it is, Tab shows where it is, and history
  cards and hide-list rows answer Enter. Grey text and switches that are off are
  a little lighter, so they can be read.

- **Snipux Editor in the app menu** replaces Snipux Image Editor and Snipux
  Video Editor, and **Open editor** in the tray replaces "Edit an image" and
  "Edit a recording". Files already set to open with Snipux still do, and
  `snipux --editor` joins the two older commands, which keep working.

- **The Tray & startup page works.** Start with the session, the tray icon
  and the recent saves in the tray menu all do what they say now; before,
  nothing on that page did anything. With the icon off, `snipux --settings`
  opens Settings.
- **Shutter sound and Save at native resolution are gone** from Settings.
  Neither ever did anything.

### Fixed

- **On Windows, opening the editor while Snipux is busy no longer starts a
  second Snipux** now and then.
- **`snipux --remove` removes everything Snipux keeps**: its settings,
  watermark image and logs as well. Your snips, recordings and Hide sensitive
  word list stay.
- **Report a problem works with no browser set up**: the report's link is put
  on the clipboard and you are told, where nothing happened before.
- **History copies without an error.** Clicking an entry rebuilt the list
  under the click and reported an internal error. An entry whose file is gone
  now says so instead of "Copied to clipboard", and cards are no longer cut
  off down the right when the list scrolls.
- **File name tokens all work.** Settings offered %c as a counter and %w as
  the active window; what they wrote was a whole date with colons, which
  Windows cannot save, and a number. Both are gone, and a pattern still using
  them is saved without them.
- **The frame rate can be read on a light theme.** Settings showed it in
  black on near-black.
- **Settings keeps what you changed.** Closing the window with changes in it
  asks first, however you close it. Save writes only what you changed, so it
  no longer undoes something set from the capture row meanwhile, and it only
  rebinds the shortcut when you changed the shortcut.
- **Failures show without a tray icon.** On a desktop with no tray, "Snip
  failed" and every other message went to a terminal nobody had open. They
  are desktop notifications there now.
- **Each person on a shared computer has their own Snipux.** On Linux, a
  second user logged in on the same machine found the first one's: their
  shortcut did nothing and their Snipux would not start.
- **The editor's footer fits.** The file's path sat against the bottom edge
  of the window, and a long one pushed the buttons off the side.

- **One description per button.** Hovering a button showed two on Windows:
  a tooltip, and the line under the toolbar or the capture row. Only the
  line is left, and it now also gives the tool's key, and describes undo,
  clear, the colour dot and the watermark.
- **Clicking a tool always picks it.** A click in the corner of the shapes
  or redaction button opened its menu and left the old tool selected. The
  first click now selects the tool wherever it lands; click it again, or
  right-click, for the menu.
- **The first drag after picking a colour or a shape draws.** With the
  colour panel or a menu open, that drag only closed it. This goes for the
  editor too.
- **Last region opens ready to draw.** It framed the region with no tool
  selected, and dragging inside it started a new region. Your opening tool
  is selected now and drags inside draw. To frame somewhere else, drag
  outside the region, press Esc, or pick Region.
- **Last region shows its toolbar with Instant.** It came up with no
  toolbar at all, so there was nothing to do but drag another region.
- **Keys go to the monitor you are working on.** With a window per monitor
  (Wayland, or Windows monitors of different scale), pressing a tool's key
  could throw away the selection on the other monitor.
- **Hide sensitive checks what you actually send.** It read the selection
  once, when you made it. Moving or resizing the frame afterwards is now
  checked too before anything is copied, saved, opened or pinned; so is
  turning the switch on with a selection already made. Pressing Esc to
  throw away your drawing no longer throws its boxes away with it, and a
  box you removed yourself still stays removed.
- **Enter and Ctrl+C wait for a selection.** Pressed while dragging one out
  they could copy the whole screen, and over a window in Window mode they
  copied it without Hide sensitive looking at it.
- **No stray full-desktop screenshots on Wayland.** Where a snip goes
  through the desktop's own screenshot service, that service left its
  picture of the whole desktop behind every time -- in Pictures, on GNOME.
  Snipux now removes it as soon as it has read it.
- **Your own words to hide can be in any alphabet.** An entry in Cyrillic,
  Greek, Chinese or any other script than plain Latin was saved and then
  never matched. A line that could never match anything is now refused in
  Settings, with the reason. A Chinese, Japanese or Korean one can be as
  short as two characters.
- **A callout stays put while you type in it.** Its body disappeared until
  the text was done, and Esc before typing anything deleted it.
- **A delay works when you just drag.** It was ignored unless you also
  picked a mode. The region you drag is now kept while the delay counts
  down, and taken from the fresh picture.
- **A delayed snip starts clean.** Marks drawn before the delay came out on
  the new picture, the countdown itself could be in it, and a monitor
  plugged in, unplugged or resized meanwhile left the overlay the wrong
  size.
- **A save that fails leaves you the picture.** It was said to be on the
  clipboard instead, which on Wayland was often not so, and the snip was
  gone. It now opens in the editor, whatever you had chosen, and closing
  that asks first.
- **Copy gets out of the way at once.** On Wayland the frozen screen stayed
  up while the picture was prepared for the clipboard -- a third of a
  second for a large one, and three seconds where `wl-copy` did not answer.
  That now happens after the overlay has closed.
- **A recording that could not be saved is kept.** When stopping or saving
  failed, or Snipux was killed while recording, the only copy was deleted
  the next time Snipux started, and nothing said where it was. It goes to
  your recordings folder now, or to `Videos/snipux/Recovered`, and the
  notice gives the full path.
- **Quitting while recording saves the recording.** It was lost, and the
  recorder could go on running with nothing to stop it. The same goes for an
  update, which now installs itself once you have finished, and for logging out.
- **A GIF that cannot be made leaves you the recording**, saved as a video,
  and finished GIFs are in Recent.
- **A GNOME recording that ends by itself is noticed**, and what there is of
  it saved, instead of the clock counting on. A pause that fails no longer
  leaves the bar stuck, and a GNOME Shell that has stopped answering no
  longer freezes Snipux with it.
- **You are told when the sound is not being recorded** on GNOME, while
  there is still time to start again. One part of a paused recording
  without sound no longer costs the others theirs.
- **A recording never replaces an earlier one.** With a name pattern without
  the time in it, the second recording overwrote the first. It is saved as
  "name (2)" now, as a snip is.
- **Exporting works without ffmpeg again**, with its sound. It failed, or left
  a file that would not play.
- **Windows exports are called what they are**: the menu said MPEG-4 that only
  desktop players open, where the file was H.264 that plays anywhere.
- **Exporting works with the ffmpeg Ubuntu 22.04 has**, which refused one of
  the options it was given.
- **A failed export leaves no broken file**, and closing a recording while
  it is being exported asks first. An edit made during an export is no
  longer marked as saved by it.
- **Trims land on the frame you see.** Stepping with the arrow keys showed
  the frame before the one the trim was made on, and an export could start
  one late. "End here" now keeps the frame on screen.
- **A GIF of a small clip is not blown up** to 640 pixels wide.
- **Snipux can live in a folder with a space in its name.** On Linux the app
  menu entry, starting at login and the shortcut all did nothing there.
- **A file that is gone is not listed in History**, under Copied either.
- **The eyedropper works in the editor**: a click copies the colour under it.
  It did nothing there.
- **The editor shows a blur as it will be saved**, over the ink under it. That
  ink looked untouched until you opened the file.
- **Fields in Settings can be seen**: their outline is brighter.
- **The watermark preview in Settings fits**, instead of being cut off at the
  right.
- **A setup that failed is not announced as done** the first time Snipux
  starts.
- **A shortcut that could not be set is not announced as working** the first
  time Snipux starts; the notice says what was wrong.
- **Settings are not lost when they cannot be read for a moment**, and a
  settings file saved in another encoding no longer stops every save.
- **Snipux starts even when an old temporary recording cannot be deleted**,
  and two people on one computer no longer share that folder.

## 1.4.1 — 2026-11-23

### Added

- **Hide sensitive works on Linux.** With `tesseract` installed, the switch
  on the capture row blacks out passwords, API keys, card numbers and email
  addresses on Linux the way it already did on Windows. Snipux never
  installs it for you: without it the switch is greyed and says what to
  run -- `sudo pacman -S tesseract tesseract-data-eng` on Arch and Omarchy,
  `sudo apt install tesseract-ocr` on Ubuntu -- and it works from the next
  snip, with no restart. If a snip cannot be read within five seconds you
  are told nothing was hidden, exactly as on Windows.
- **The AppImage updates itself.** When a newer release is out, the tray
  item becomes **Update to 1.5.0**, and one click now does the rest on
  Linux too: it downloads the new AppImage, checks it against the SHA-256
  the release published, puts it where the old one was, and restarts
  Snipux on it. Your shortcut, autostart entry and app menu entry keep
  working untouched, because the file is still at the same path. The
  version you were on is kept beside it as `Snipux.AppImage.<version>.bak`
  (only the most recent one; older `.bak` files are removed), so going
  back is renaming a file. `snipux --update` does the same from a
  terminal. Nothing is installed without the click, and a download that
  does not match is thrown away. An AppImage in a folder you cannot write
  to (`/opt`, from the AUR package) is not touched: Snipux says so and
  names what to do instead.

### Changed

- **"A newer version is available" names the right command.** It used to
  say `snipux --update` or "the Releases page" whatever you had installed.
  It now says `pipx upgrade snipux` for a pipx install, and for the `.deb`
  names the file to download and the `apt` command to install it.

## 1.4.0 — 2026-11-22

### Changed

- **The portable `snipux.exe` starts as fast as the installed one.** It
  used to unpack itself into a temporary folder every time it started --
  at every login, about a second. It now does that once: the first run
  installs it in `%LOCALAPPDATA%\snipux` (about 90 MB) and starts Snipux
  from there, and after that it opens in a fraction of a second. It is
  still one file with no installer. Running a newer `snipux.exe` replaces
  the old version; quit Snipux from the tray first.
- **A snip opens sooner on Windows.** Every monitor is now photographed at
  the same moment instead of one after the other, which roughly halves the
  wait between the shortcut and the frozen screen on a desk of several
  monitors.
- **Dragging a selection is smoother.** Only the part of the screen that
  changed is redrawn while you drag, resize or nudge a selection, and the
  moving dashes no longer redraw every monitor 30 times a second. With
  nothing selected the overlay now sits completely still.
- **Annotating stays quick however much you draw.** Pen strokes, arrows
  and the rest are drawn once and kept, rather than redrawn from scratch
  many times a second, so a snip with a lot of ink on it no longer makes
  the overlay drag.
- **The first snip after starting Snipux is as quick as the rest.** It
  used to take about twice as long to open as every snip after it.
- **Saving a snip hands the screen back at once.** The frozen screen used
  to stay up while the picture was written to disk -- a third of a second
  for a large desktop. It now goes the moment you save, and the file is
  written behind it; the "Saved to" notice, the Recent list and the review
  window follow as soon as the file is really there. A save that fails
  still puts the snip on the clipboard and says why, and a save cut off
  part-way no longer leaves a broken picture behind.

### Fixed

- **Running the portable `snipux.exe` no longer damages an installed
  Snipux.** On a PC that had Snipux from the installer, running the
  portable file as well wrote it over the installed program. It now runs
  from where it is and leaves the installed one alone, and
  `snipux --remove` leaves it for the uninstaller.
- **Hide sensitive no longer freezes the screen while it reads.** The
  overlay used to lock up, with nothing to say why, for as long as the
  text in a selection took to read -- several seconds when that went
  badly. It now says "Checking for sensitive text…" and stays usable:
  Esc cancels the snip, and a Copy, Save, Open or Pin pressed meanwhile
  waits for the boxes rather than sending the picture off without them.
- **Ctrl+C no longer takes a screenshot while you are setting up a
  recording.** With the chooser on Record and a region the recorder had
  turned down, Ctrl+C copied a still of it and closed the snip. It now
  does nothing there, the same as Enter never takes one.
- **Window mode no longer shows the toolbar until you click a window.**
  The whole annotation toolbar came up under every window the pointer
  passed over, and the pen was armed before anything had been picked.
- **Right-click or Esc cancels a region you are still dragging.** A
  right-click used to take the box as it stood -- with Instant, it
  captured it and closed -- and after Esc the box came back on the next
  mouse move.
- **A blackout or blur drawn over earlier ink covers it on screen too.**
  The copy always had the ink covered; the overlay showed the pen stroke
  on top of the blackout, so what you saw was not what you got.
- **The size and "Frozen" labels stay on the monitor you are snipping.**
  On a selection that reached the top of its monitor -- Full screen
  always does -- they were drawn on the monitor above, or off the desk
  where nothing showed them; they now move just inside the selection.
  On a narrow selection they sit side by side instead of on top of each
  other.
- **Keys work again when a delayed capture comes back.** On Windows the
  overlay returned after the countdown without the keyboard, so Esc,
  Enter and the tool letters went to the window behind it until you
  clicked.
- **A recording Snipux cannot start no longer strands the overlay.**
  With no recorder available, or a recording already under way, the
  overlay was left showing the region with no toolbar and no chooser.
  The chooser now comes back and Esc steps back to it.
- **Switching to Record over a region you already selected sets up the
  recording.** The screenshot toolbar used to stay, nothing was ready to
  record, and Enter took a screenshot instead.
- **Two fixes where each monitor has its own overlay** (several monitors
  on Wayland, or monitors set to different scales). A toolbar you had
  once dragged to the next monitor could be placed off screen, and a
  last region recalled on the other monitor disappeared as the pointer
  reached it.
- **Snipux no longer freezes while a Linux recording is saved.** Stopping
  a recording that had been paused, or one with sound, left the whole app
  unresponsive on "Saving…" until the pieces were joined. It still reads
  "Saving…" for as long, but the tray and every other window keep
  working.
- **Marks you can no longer see are not counted.** After drawing a new
  selection somewhere else, the size label still counted the marks left
  behind in the old one, and Esc spent a press "discarding" them before
  it would step back.
- **A recording that could not be finished says so.** On Windows, if the
  recorder was still writing when Snipux stopped waiting for it, the file
  was saved as though it were whole. Snipux now waits longer, and reports
  that the recording may be incomplete rather than saving it.
- **Stopping a recording on Windows is a second quicker.** Snipux waited a
  full second after every recording in case the file was not finished. It
  now looks at the file instead, and waits only if it is not.
- **The recording bar says "Saving…" while a recording is finished off.**
  After Stop it went on showing the clock and the Stop button until the
  file was ready, which can take seconds for a recording that was paused.
- **Discarding a recording on Windows no longer finishes the file first.**
  It waited for a complete video and then deleted it. If the file cannot
  be deleted straight away, Snipux now says so instead of saying nothing.
- **Exporting a recording with only its sound removed keeps the picture
  exactly as recorded.** With ffmpeg installed, the whole video was
  encoded again to drop the audio, which took longer and lost a little
  quality. An export that is trimmed is still encoded, so the cut lands
  on the frame you chose.
- **Hide sensitive now tells you when it could not check a snip.** If text
  recognition times out, cannot start, or Windows has no recognition
  language installed, Snipux says nothing was hidden and why -- and an
  instant snip waits for your yes before it is copied or saved. Before,
  the snip went out unredacted with no warning. Recognition also gives up
  after 5 seconds rather than 10.
- **An update is checked before it is run.** The installer Snipux downloads
  must match the checksum published with the release, or it is discarded
  and you are told. It is saved to a private folder, and old installers
  are no longer left behind in your temp folder.
- **Starting Snipux offline no longer skips that day's update check.** The
  check is tried again on the next launch until it gets an answer.
- **Closing a pin, the review window or the player gives its memory back
  straight away.** Left running for days, Snipux could keep every closed
  window's full-size picture.
- **A copy on Wayland can no longer hang Snipux.** If `wl-copy` does not
  answer within three seconds Snipux stops waiting; the copy is still on
  the clipboard.
- **Problems Snipux worked around are now written down.** Notes such as a
  shortcut that could not be created used to go to a console the Windows
  app does not have. They are kept in `snipux.log` beside `crash.log`, and
  "Report a problem" offers to include them.
- **Recent copies no longer hold on to hundreds of megabytes.** The list
  still keeps your last ten copies, but drops the oldest pictures once
  they add up to more than 128 MB -- a handful of full-desktop snips.
- **Snipux starts without stopping to read your recent saves,** and saving
  a snip no longer reads the picture back from the file it just wrote. The
  tray menu's previews are prepared in the background instead.
- **Snipux no longer keeps a preview of every snip you ever saved.** Left
  running for days, it held one for each save until it quit.
- **A second, different problem is no longer kept quiet.** After one error
  notice, later errors of the same kind from somewhere else were written
  to the log without telling you.

## 1.3.1 — 2026-11-20

### Fixed

- **A snip no longer squeezes the windows on your other monitors.** On
  Omarchy, with the pointer on a workspace in the floating layout, starting
  a snip halved every window on the other monitors until the snip ended.

## 1.3.0 — 2026-11-20

### Fixed

- **One title bar, not two, in Omarchy's floating layout.** Settings, the
  image editor and the player draw their own title bar, and on a floating
  workspace Omarchy added a second one above it, with a second set of
  buttons.
- **Maximise works on Hyprland.** The button in Snipux's title bar did
  nothing there, and showed Restore from the moment the window opened.
  Minimise works on Omarchy's floating workspaces, where the dock brings
  the window back.
- **A Snipux window can be dragged by its title bar on Wayland.** It stayed
  where the desktop put it.
- **Snipux's windows have names.** The task switcher and dock listed every
  one as "snipux"; they now say Snipux Settings or the file that is open,
  and show Snipux's icon however it was installed.
- **A label you are still typing is in the snip.** Clicking Copy, Save or
  Pin with a text label or a callout still open left it out of the image
  -- for a callout, box and tail too -- though it was on screen. Choosing
  another tool keeps the label as well, instead of dropping it.
- **A second text label no longer repeats the first.** After a label was
  finished with Enter, placing another added the first one's words again
  with nowhere to draw them, and the snip could then not be copied or
  saved until that was undone.
- **The tray icon turns up when Snipux starts before the panel.** Started
  at login, Snipux was running a few seconds before anything could show a
  tray icon; it looked once, found nowhere to put one, and went the whole
  session with no icon, no menu and no notifications -- not "Copied", not
  "Saved to", not an error. It now keeps looking.
- **A damaged settings file is no longer wiped by the next snip.** If
  `config.json` could not be read -- a stray comma from a hand edit, or a
  write cut short -- the next snip replaced it with one setting and
  everything else was gone. The unreadable file is now kept beside it as
  `config.json.unreadable`, and settings are written so that an
  interrupted write leaves the old file intact.
- **Undo and Redo work in the image editor.** Both buttons stayed grey
  whatever was drawn, and Ctrl+Z and Ctrl+Shift+Z did nothing, so a slip
  or a Clear could not be taken back.
- **Closing the image editor asks before dropping unsaved marks.** The
  close button, or a second Esc, threw every annotation away without a
  word.
- **Two spotlights look the same in the editor as in the saved file.** On
  screen the second one dimmed the first.
- **Saved snips use the filename pattern from Settings.** Settings stored
  the pattern and previewed the name it would give, and every snip was
  still called "Screenshot from ...".
- **A save never replaces an earlier snip.** Two saves in the same second
  -- or any two under a pattern with no time in it -- wrote to one file
  and the first was lost. The later one now gets " (2)".
- **Save As writes the kind of file its name says.** Typing `shot.jpg`
  produced a PNG called `.jpg`. JPEG and WebP are offered in the dialog.
- **A paused recording looks paused.** The bar kept its red border and
  red clock through a pause, so only the word on the button said it was
  not recording. Both go neutral until it resumes, and the tray says
  Paused.
- **A recording whose recorder crashes is not called saved.** The bar went
  on counting as if nothing had happened, and Stop then reported an
  unplayable file as "Recording saved". The recording now ends when the
  recorder does, and the message says what the recorder reported.

### Changed

- **Recording sound stays how you left it.** Every recording used to start
  muted, with System or Mic two clicks away each time. The source you pick
  on the recording bar is now what the next recording starts with, after a
  restart too. It is still off until you choose one.
- **On Hyprland, a commented-out binding no longer blocks the shortcut.**
  Setting the snip shortcut was refused as "already bound" when the same
  keys appeared in a line of `bindings.lua` that was commented out.
- **Dragging a region past the edge of the screen stops at the edge.** The
  selection kept growing off the monitor, and the snip came out wider
  than the screen with solid black where it ran off.

## 1.2.9 — 2026-11-20

### Fixed

- **On Hyprland, the recording bar no longer takes over the screen.** While
  a recording ran, the bar turned into a full-size window and back about
  once a second, so the desktop flickered, the flicker was in the video, and
  the finished bar was often left covering the whole monitor.
- **No title bar on the recording outline in Omarchy's floating layout.**
  On a workspace set to float, the red outline around a recording grew a
  window title bar reading "snipux-recording-frame-0-...".
- **Starting a snip takes the "recording saved" bar down first.** It used to
  be photographed into the snip and stay on top of it.
- **Edits made in the Video Editor reach a file.** On desktops where
  recordings are MP4s (Hyprland), exporting without a trim failed with
  "Error opening output files", "Export GIF" wrote an MP4 or nothing, and
  "Export WebM" renamed the MP4 instead of converting it.
- **Copy file copies the clip you edited.** After a trim it copied the
  original, untrimmed recording. It now exports the edit first if needed
  and copies that.
- **The Video Editor keeps saying where an export went**, shows it in
  Recent, exports on Ctrl+S, and asks before closing over a trim that was
  never exported.

### Changed

- **Snips open sooner on Wayland desks with several monitors.** The
  screenshot behind the snip area is taken from every monitor at once
  rather than one after another: about a third less waiting between the
  shortcut and the snip area on a three-monitor Hyprland desk.

### Added

- **Pause and resume a recording on Hyprland and other Wayland desktops
  that record with gpu-screen-recorder.** The Pause button was greyed out
  there. The paused stretch is left out of the video, as on Windows.

## 1.2.8 — 2026-10-25

### Fixed

- **On Windows, the Image and Video Editor always open in the Snipux that is
  already running.** Opening one from the Start menu or "Open with" could
  miss the running Snipux and start a separate copy just for that window.

## 1.2.7 — 2026-10-25

### Added

- **Report a problem, from the tray or Settings.** It opens a new GitHub issue
  in your browser with a short form to fill in and your Snipux, system and Qt
  versions already written down. If there is an error log, Snipux asks first
  whether to add its newest part. Nothing is sent until you post it yourself.

## 1.2.6 — 2026-10-25

### Fixed

- **The maximize button looks like one.** It showed four corner brackets,
  which reads as full screen; it is now a square, and two stacked squares
  (restore) while the window is maximized.
- **The video editor says when a recording is empty.** Opening a recording
  that never got anything saved to it said only "Could not open file". It
  now says the recording is empty, and Export and Copy are turned off for it.

## 1.2.5 — 2026-10-24

### Fixed

- **On Windows, "Snipux Image Editor" and "Snipux Video Editor" now show up
  in the Start menu and its search.** Windows was folding them into the
  Snipux entry, so they were installed but impossible to find. The first
  launch after updating puts them back.
- **The current Snipux logo everywhere.** The Start menu tile, the Windows
  taskbar and the Linux app grid still showed the old logo, a dark window
  with a dashed box; they now show the lime bracket mark the rest of Snipux
  uses. The first launch after updating swaps the icon.

## 1.2.4 — 2026-10-24

**After updating, quit Snipux from the tray and start it again.** The
Snipux that was running before the update does not know about the new
editors. Until it is restarted, opening an editor still works, but in a
window of its own beside the old Snipux.

### Added

- **The image editor and the video editor work as apps of their own.**
  `snipux --image-editor` and `snipux --video-editor` open one with nothing
  in it, ready to open or drop a file into, without taking a snip or a
  recording first.
- **On Linux, "Snipux Image Editor" and "Snipux Video Editor" are in the
  app list** and under "Open With" for pictures (PNG, JPEG, WebP, BMP, GIF)
  and recordings (MP4, WebM, MKV, MOV). Snipux does not set itself as the
  default app for any of them.
- **On Windows, both editors are in the Start menu** and under "Open with"
  for the same pictures and recordings. Snipux does not set itself as the
  default app.
  Uninstalling, or `snipux --remove`, takes them out again.
- **`snipux clip.mp4` opens the recording in the video editor.** Handing
  Snipux a file now opens it in the right editor: a recording (.mp4, .webm,
  .mkv, .mov) in the trim editor, anything else in the image editor. A file
  that is missing, or isn't an image or recording, gets a plain error
  instead of an empty window.
- **Open… in the image editor.** A button in the footer, or Ctrl+O, loads
  another image into the same window. Opened on its own, the image editor
  now shows what it is for, an Open… button and a place to drop a file.
- **Open… in the video editor too**, with Ctrl+O or by dropping a recording
  on the window. If the current recording has a trim you haven't exported,
  Snipux asks before discarding it. A file it can't play now says so
  instead of showing a black frame.
- **Drop a file on the wrong editor and it opens in the right one** -- a
  recording dropped on the image editor goes to the video editor, and a
  picture dropped on the video editor goes to the image editor.

## 1.2.3 — 2026-10-24

### Fixed

- **On Windows, snips were wrong when monitors use different scaling** (say
  a laptop at 150% beside a monitor at 100%). The frozen screen could show a
  black strip and sit out of line with the real monitors, and a snip could
  come out blurred. Each monitor now gets its own frozen image at its own
  sharpness, and a snip has that monitor's real pixels.
- **Ctrl+C now copies the snip.** It used to pick the Callout tool and copy
  nothing, so whatever was on the clipboard before stayed there. Ctrl, Alt
  and Win chords no longer switch tools.
- **"Checking for updates…" could be the last thing you saw.** A reply from
  GitHub cut off halfway stopped the check without a word. It now says it
  could not check.
- **The snip hotkey could stop working until Snipux was restarted** after a
  recording failed to stop cleanly, or a delayed snip failed to come back.
  The next press now works.
- **Errors no longer happen silently.** When something goes wrong, Snipux
  now says so in a notification and points to the crash log, instead of
  appearing to ignore the hotkey.
- **A save that fails no longer says "Copied to clipboard".** It says the
  save failed and why, and puts the snip on the clipboard so it isn't lost.


### Changed

- **Snips open faster on Windows** — about a quarter of a second sooner on
  every snip, and the first snip after starting Snipux is no slower than
  the rest.
- **Snipux starts much faster on Windows when installed with the
  installer.** It used to unpack about 120 MB into a temporary folder every
  time it started, which took one to two seconds. The installer now puts
  those files in place once, so starting takes a fraction of a second. The
  portable `snipux.exe` still unpacks on every start, but it is about 15 MB
  smaller and starts a little faster too.

### Removed

- **Copy text** (the button and the X key that put the words in a snip on
  the clipboard). It was easy to set off by accident and leave text on the
  clipboard where the picture should have been. Hide sensitive still reads
  text the same way.

## 1.2.2 — 2026-10-23

### Fixed

- The Windows one-line installer no longer prints "Ignoring invalid
  distribution ~nipux" warnings. It now closes a running Snipux before
  updating it, cleans up what an earlier update over a running copy left
  behind, and starts Snipux again afterwards.
- **On Hyprland, the whole desktop shrank and sprang back open every time a
  snip started (AppImage).** Snipux turns off Hyprland's window-open
  animation for the snip by running `hyprctl`, but from inside the AppImage
  every `hyprctl` call failed on the AppImage's own libraries, so the
  animation played. Programs Snipux starts now get a clean environment. The
  same fault also stopped `snipux --setup` reloading Hyprland.
- **On Hyprland, Esc, Enter and the tool letters went to the window behind a
  snip.** Snipux asked for the keyboard but Hyprland does not hand it over
  on request, so whether the snip had it depended on where the pointer
  happened to be. In testing the snip held the keyboard in none of 8 tries
  before and all 8 after. It now takes focus on the screen you are working
  on as soon as it appears.
- **Update notices never appeared.** The daily check for a new version
  failed every time it found one, so Snipux never told you an update was
  available.


### Changed

- **Snips open faster on Hyprland** — roughly 330ms down to about 125ms
  from pressing the shortcut to seeing the frozen screen on a quiet
  machine. Taking the screenshot skips a 37MB temporary file, Snipux asks
  the desktop where the focused monitor and window are once per snip (while
  the screenshot is still being taken) instead of several times afterwards,
  icons and fonts are no longer looked up again for every screen, and the
  shortcut now reaches the running Snipux directly instead of starting the
  whole AppImage first. Run `snipux --setup` to pick up the faster
  shortcut; the old one keeps working.

## 1.2.1 — 2026-10-06

### Fixed

- On Hyprland (Omarchy), the capture bar could sit behind the top bar for a
  whole session when Snipux started at login before the bar did. Snipux now
  checks the space the bar takes on every snip.

## 1.2.0 — 2026-10-05

### Added

- **History panel.** Click the tray icon (or choose Show history)
  for a column down the right of the screen with big previews of what you
  recently copied and saved, on two tabs. Click one to copy it again;
  saved snips also have Open.
- **Recent copies.** The tray menu now lists the last 10 things you copied
  with Snipux (pictures, text and recordings), next to Recent saves, each
  with a small preview, so a snip you copied but never saved can be copied
  again. Nothing is written to disk: the list is cleared when Snipux quits,
  and you can clear it yourself sooner.
- **Edit an image / Edit a recording** in the tray menu. Pick a file and
  it opens in Snipux's editor, without taking a new snip or recording first.


### Changed

- Settings now opens with a double-click on the tray icon; a single click
  opens the history panel.

### Fixed

- The bottom edge of a snip can now be dragged all the way to the bottom of
  the screen. When there is no room for the toolbar below a tall snip, it sits
  inside the snip's bottom instead.

## 1.1.4 — 2026-09-27

### Fixed

- Installing over a different copy of Snipux — the Windows installer on top of
  a `pip install`, say — left the Start Menu and login entries starting the old
  copy, so the next sign-in quietly put you back on the version you replaced.
  Snipux now notices its shortcuts point somewhere else and repairs them.

## 1.1.3 — 2026-09-27

### Added

- **One-click updating.** Snipux now checks for a new release once a day, and
  when there is one the tray menu offers to install it by name — it downloads
  the installer, runs it, and starts Snipux again. Nothing installs itself:
  every update is still a click. On builds that cannot update themselves --
  a pip install, a `.deb` — it says what to do instead.

## 1.1.2 — 2026-09-24

### Fixed

- Hyprland shortcut commands keep POSIX path separators when generated by
  cross-platform tooling, so the Windows CI suite validates them correctly.

## 1.1.1 — 2026-09-24

### Fixed

- Linux `.deb` packaging now substitutes the launcher in every desktop action,
  restoring the Debian artifact after launcher actions were added in 1.1.0.
- **The mode menu's own shortcuts work.** Every row prints its key down the
  right-hand side -- R, W, F, A, B -- and none of them did anything while the
  menu was open.
- **Mode shortcuts work again once a selection exists.** Space reopens the
  row over your selection and its letters pick a capture mode again; with the
  row collapsed they stay the toolbar's tools.
- **Keyboard shortcuts work again on Windows.** Every shortcut in every
  window -- the overlay's tool keys, Escape, the arrow-key nudge, the
  player's transport keys -- did nothing, because the window was on top and
  visible without ever being the one the keyboard was pointed at. Windows
  refuses that to an application that was not already in front, which
  Snipux never is: the hotkey opens it over whatever you were using.

## 1.1.0 — 2026-09-24

### Added

- **Arch, Omarchy and Hyprland support.** Snipux records the selected region
  with `gpu-screen-recorder`, installs and removes Ctrl+Alt+S in either
  Hyprland's Lua or classic config without disturbing other bindings, and
  reports package-manager-specific install hints when capture tools are absent.
- **Useful Linux launcher actions without a system tray.** The application
  menu now exposes New capture and Settings directly.


### Changed

- Finished recording summaries now move to the top-centre of their monitor,
  while the live Stop controls remain attached to the recorded region.

### Fixed

- Starting a recording on Hyprland no longer makes the workspace jump while
  the live controls and red boundary change from tiled to floating windows,
  or flash as the dimmed selection surface closes.
- The red recording boundary and controls remain visible and stoppable after
  the frozen selection overlay closes.
- Saving Settings now keeps the window open and confirms the save in its
  footer, so further changes do not require reopening it.
- Hyprland capture surfaces are now placed with retained output-specific
  rules instead of true fullscreen, so opening and closing a snip no longer
  hides and restores the desktop underneath it or plays a compositor zoom.
- Capture startup on large Wayland desktops is substantially faster by using
  uncompressed PNG only for grim's short-lived in-memory source frame.
- Capture controls now respect Hyprland's per-output reserved edges, keeping
  the top rail below Omarchy's bar without cropping the captured pixels.
- Saving Settings on Hyprland now rebinds the Hyprland shortcut instead of
  incorrectly trying GNOME's custom-keybindings service.
- **Monitor and window picking now work across Hyprland outputs.** Qt hides
  the global pointer position on this Wayland compositor, so Snipux asks
  Hyprland for its focused output, keeps one stationary interactive surface
  on every display with a shared capture session, and uses Hyprland's client
  geometry for Window mode. Escape from any display closes the whole snip.
- **The GNOME Shell screenshot fallback no longer claims to be available on
  every Wayland desktop.** It now checks that GNOME Shell actually owns its
  session-bus name.
## 1.0.2 — 2026-09-23

### Added

- **A Windows installer, and `winget install snipux`.** Download
  `snipux-setup-<version>.exe` from the Releases page: it installs without an
  admin prompt, shows up in Add/Remove Programs, and starts Snipux when it
  finishes. The portable `snipux.exe` is still there and still works -- it is
  what to use if Smart App Control refuses the installer, since both are
  unsigned. An old 0.1.0 install from the installer Snipux used to ship is
  removed automatically if you still have one.

- **Record the pointer, or don't -- from the row itself.** The chooser row's
  record side now carries the flag beside Delay, so it is decided where the
  recording is being set up rather than in Settings, where it was easy to
  miss. Settings keeps the switch and the two stay in step. On Windows both
  are greyed with the reason: its recorder has no cursor option at all, so
  the switch there never did anything.

- **"Check for updates" in the tray menu.** Snipux never checked before, so
  a new release went unnoticed unless you happened to visit the repository.
  It only ever asks when you pick it -- there is no check at startup, no
  timer, and no traffic of any kind otherwise -- and it tells you how to
  update the build you are actually running.


### Changed

- **One green, not five.** The accent, the "free to register" tick, the
  "Saved" tick, the filename preview and the app icon were five greens
  within a few percent of each other, which read as an imprecise palette
  rather than five meanings. They are all the accent now -- what separates
  them is weight, not hue -- and the icon matches the app it opens.

### Fixed

- **A recording that fails to start no longer leaves the red outline on
  screen.** It could sit there over a recording that was not running, with
  no way to dismiss it, until Snipux was killed.
- **Pause really pauses when a recording has audio on Windows.** The bar
  could show paused while the microphone kept recording.
- **A failed recording start cleans up after itself**, instead of leaving an
  unplayable part-file where your recording was meant to be.
- **Step numbers stay put.** Deleting step 2 left 1 and 3 alone on screen but
  the export renumbered them anyway.
- **Hovering windows in Window mode cannot freeze the pointer** if the X
  server stops answering.
- **A highlighter no longer changes the opacity of marks drawn after it.**
- **An annotation that fails to draw cannot corrupt the exported image.**

## 1.0.1 — 2026-09-22

### Added

- **A `.deb` and an AppImage on the Releases page.** Installing Snipux on
  Linux no longer means having Python, pipx or a virtual environment: the
  `.deb` installs with `sudo apt install ./snipux_<version>_amd64.deb`, and
  the AppImage runs from wherever you save it after a `chmod +x`. Both carry
  their own Python and Qt, so neither cares what the distribution ships.
  Both are built for every release alongside the wheel.


### Changed

- **One colour for the whole application.** The overlay's bars, menus and
  hint pills were a warm grey while Settings, review and the player were a
  cool one, so the two halves read as different applications. They are one
  family now. Nothing changed weight -- every surface kept the exact
  lightness it had, so the bars still sit over a screenshot the way they did.

### Fixed

- **Clicking a menu's own control closes it again.** Every dropdown --
  capture mode, recording delay, audio, destination, the player's speed and
  export menus -- reopened instead of closing when you clicked the control
  that opened it.
- **Menus stay on screen.** The recording delay menu opened downward from
  a bar low on the screen, so its rows ran off the bottom edge and under
  the taskbar. Every menu now flips to the other side when there is no
  room, and stays inside the screen's edges.
- **An instant snip shows no annotation toolbar.** It finishes the moment
  you let go, so the toolbar only ever appeared for the length of the drag
  and then disappeared; the capture region is what you see now.

- **A copy from the review window now survives Snipux closing.** On Wayland
  it went through Qt's clipboard alone, so quitting took the image with it.
- **"Copy file" in the player pastes into Nautilus.** It was missing the one
  clipboard flavour GNOME's file manager reads, and left spaces in the
  filename unencoded -- which every default filename has.
- **Settings no longer says "Everything saved" when it saved nothing.** If
  the config file cannot be written, the window stays open and says so
  instead of closing on a success message.
- **A snip that cannot be written says why.** A full disk or a read-only
  folder used to toast "Saved to ..." and list a file that was never there;
  the image is still handed to Open/Review so it isn't lost with the write.
- **Save uses the folder you chose in Settings.** The overlay and a pinned
  snip both wrote to `~/Pictures/snipux` whatever the setting said.
- **The player shows the recording's real frame rate**, and its arrow keys
  step one of that recording's frames -- a 60 fps clip was labelled 30 fps
  and stepped two frames at a time.
- **Paths read the same way throughout on Windows** -- one of them mixed
  `/` and `\` in a single line.
- **`snipux --update` tells you how to update the build you actually
  have.** Every standalone build was told to download `snipux.exe` — on
  Linux, a file that does not exist.
- **An AppImage binds its shortcut to a path that survives the run.** The
  desktop entry and the Ctrl+Alt+S shortcut named the temporary location the
  AppImage unpacks itself to, which is gone the moment it exits, so both
  would have stopped working the first time you closed it.

## 1.0.0 — 2026-09-21

The first release since 0.8.2. 0.9.0 was prepared but never published,
so everything it would have carried is here too.

### Added

- **Choose the tool a snip opens with.** A dropdown in Settings →
  Annotation lists every tool the toolbar can start on, plus "No tool" for
  a toolbar that arms nothing until you pick. It was always the pen.
- **A default ink colour.** Also in Settings → Annotation: one colour every
  tool that draws in a colour starts with, picked from the swatches or
  typed as a hex. "Each tool's own" keeps the colours they ship with.
- **Per-tool defaults.** Below that, pick any tool and set what it starts
  with -- its colour, size, line style, fill, blur strength or highlighter
  sweep, whichever it has. "Reset all tools" puts them back. A change made
  mid-snip still lasts only for that session.
- **Pick what happens to a recording right beside Record.** The recording
  bar now has a Copy / Save / Open / GIF menu next to the Record button.
  It shows what Stop will do, and changing it applies to this recording
  only, without changing your default.
- **Pause and sound when recording on Linux.** With ffmpeg installed, Pause
  works on Linux as it does on Windows -- the paused time is simply left
  out -- and the audio menu records what you hear or your microphone.
  Without ffmpeg both are greyed and say what they need.
- **Style your watermark.** Settings → Watermark now picks the text's
  colour (a preset or any colour you like), its font, and whether it sits
  on a dark box. Without the box the text gets a thin edge in the opposite
  shade so it still reads on light and dark snips, and a preview shows it
  on both before you save.
- **Open an image you already have.** `snipux path/to/shot.png` opens it in
  the review window with the full toolbar, instead of re-snipping it off
  your own screen at whatever size it happens to be displayed. Dropping an
  image file onto an open review window opens it there too, after
  confirming if the window has unsaved edits. Save writes back to the file
  it came from, in its own format, where Qt can write that format; where it
  cannot, Save opens Save As instead.
- **Copy text**, on the floating bar after a selection (Windows only for
  now). Reads the words out of the selection and puts them on the
  clipboard as plain text instead of a picture -- for text you cannot
  select yourself: a VM, a remote desktop, an error dialog, a screenshot
  someone sent you. Greyed with why wherever it cannot run. Does not
  change what the next snip's Copy, Save or Open does.
- **Pin a snip on top of everything.** Choose Pin from the destination menu
  next to Copy/Save/Open and the selection becomes a small frameless window,
  always on top, opened exactly where you snipped it. Drag it by the image,
  resize it (it keeps its own proportions), and close it with Escape or the
  × that appears on hover. Right-click for Copy and Save. Greyed on Wayland,
  where an app can't place its own window or keep it on top.
- **Eyedropper.** Pick a colour off the frozen frame: hover to preview it
  magnified with its hex underneath, click to copy the hex to the clipboard.
  The tool stays active, so several colours can be taken in a row.
- **Recent captures in the tray menu.** The last few things you saved --
  stills and recordings both -- now show up under a Recent section, newest
  first, named by their filename. Click one to open it in whatever your
  system opens that kind of file with. A capture that only went to the
  clipboard adds nothing; a row whose file has moved, been renamed or been
  deleted quietly drops out.
- **Land a recording straight to GIF**, no trip through the player. GIF now
  sits alongside Copy/Save/Open on the record side, in the chooser and as a
  default in Settings' Recording pane. Greyed with why on a machine with no
  system ffmpeg to convert with.
- **Pause and resume a recording** (Windows). Pause sits beside Stop on the
  recording bar; the clock stops with it, and Resume carries on in the same
  file with the paused time left out. Greyed with why on Linux for now.
- **Record your microphone** (Windows). Pick Mic from the audio menu on the
  recording bar and the recording carries what it hears, paused and resumed
  with the picture. Desktop sound (System) is greyed for now, with why, as
  is Mic on a machine with no microphone. Each recording starts muted.
- **Nudge the selection with the arrow keys** — one logical pixel a press,
  ten with Shift, for framing a region precisely without the mouse.
  Alt+arrow resizes it instead, from the bottom-right corner. Both are in
  the shortcuts overlay (`?`).
- **Callout**, a new shape in the shapes menu: a box with a tail, pointing
  at wherever the drag began. Click into it and type -- the text wraps to
  fit the box rather than spilling out of it. Colour, fill, line style and
  size come from the same style popover every other shape uses, and the
  whole thing -- box, tail and words -- undoes and erases as one mark.
- **Spotlight**, a fourth sibling on the redaction tool (B cycles to it
  after Blackout). Drag a rectangle and everything outside it dims instead
  of everything inside it being replaced -- the inverse of a redaction, for
  pointing at one part of a snip rather than hiding one. Its strength
  slider sets how strong the dim is. Several spotlights on one snip all
  stay lit together.


### Changed

- **Settings shows just the Snipux version** at the foot of its sidebar,
  without the Qt version and session type after it.
- **The recording bar sits under the region, like the screenshot
  toolbar,** and moves with it while you resize it, instead of staying at
  the top of the screen. If there is no room below the region, it goes to
  the top of the screen.
- **A tidier recording bar.** It matches the screenshot toolbar now. Audio
  is an icon with a small corner marker instead of a labelled dropdown (on
  Linux it stays greyed, with the reason as its tooltip). A delay you set
  shows its seconds on the bar. The desktop no longer shows through the bar
  behind its buttons.

### Fixed

- **"Remember my last tool instead" does something.** The switch in
  Settings → Annotation was saved and never read. With it on, a snip opens
  with the tool the last one ended on.
- **The recording bar's audio menu opens where you can see it.** It always
  opened upward, so with the bar at the top of the screen it opened
  off-screen. It now opens below when there is no room above.
- **The audio source can't be changed mid-recording any more.** The menu
  still opened while recording, but the choice only applied to the next
  recording.
- **Recording on Wayland no longer films Snipux's own chrome.** GNOME
  placed the recording bar and the red outline wherever it liked, which
  could be inside the area being recorded. On Wayland the bar now stays
  under the region until you press Record. While recording, nothing of
  Snipux's is on screen. Stop with your shortcut or the tray, whose Snip
  item reads "Stop recording" while a recording runs.
- **Enter copies your snip on Wayland.** It closed the snip instead: the
  close button had the keyboard, so Enter pressed it, and Space would have
  too. Every button over the snip now leaves the keys to it.
- **What you copy on Wayland stays on the clipboard** when the snip closes
  straight after.
- **A clearer message when GNOME refuses a screenshot on Wayland.** It now
  says to allow Snipux when GNOME asks, instead of suggesting the portal
  is not installed.
- **Snipux says why when it can't start.** If Snipux couldn't open the
  socket your shortcut talks to, for example because `$TMPDIR` pointed at a
  folder that doesn't exist, pressing the shortcut did nothing and said
  nothing. Now it shows a message naming the folder to check.
- **Keyboard shortcuts work straight away on two monitors under Wayland.**
  With more than one monitor, Enter, Esc and the tool keys did nothing
  until you clicked the snip first.
- **Settings saves again on Windows.** If Snipux could not claim its own
  shortcut when it started, Save refused with "Shortcut already in use"
  and nothing was kept -- not the watermark, not the hide list, nothing.
  Save now only checks a shortcut you have changed.
- **The eyedropper's magnifier no longer hides behind the toolbar.** It
  opens in whichever corner around the pointer is clear of the toolbar,
  its menus and the hint, and stays on the monitor you are pointing at.
- **The toolbar fades while a tool works right under it** -- the
  eyedropper reading next to it, or a stroke passing beneath it -- and
  comes back as soon as you move away or reach for it. It is never part
  of the snip either way.
- **The eyedropper looks like an eyedropper.** Its button showed a plain
  slanted bar, easy to mistake for the pen beside it; it is a pipette now.
- **Snipux's own icon in the Windows taskbar.** Its windows showed the
  Python logo there. Run `snipux --setup` once after updating so the Start
  Menu and Startup shortcuts match.

## 0.8.2 — 2026-09-15

### Fixed

- **The toolbar follows the region onto the monitor it is on.** A region
  drawn across the whole of another monitor, begun a few pixels the wrong
  side of the bezel, left its controls behind on the monitor the drag
  started on. The start still wins while a fair share of the region is on
  it, so a drag that spills a little past the bezel keeps its toolbar where
  it began.

## 0.8.1 — 2026-09-15

### Fixed

- **Highlights on tightly packed lines no longer overlap each other.** On a
  terminal or a dense editor, where a line's type is taller than the space
  between lines, each band now stops halfway to the line above and below.

## 0.8.0 — 2026-09-15

The highlighter snaps to the text you sweep, and recording is always chosen
on purpose.

### Added

- **The highlighter snaps to text.** Sweep roughly over a line and it becomes
  a clean band over the words you covered. Across several lines, swipe each
  one or drag diagonally from the first word to the last, the way you would
  select text. Switch it back to freehand from the highlighter's style
  button.


### Changed

- **The highlighter is yellow.** It started out orange.
- **Snipping and recording: a camcorder icon, and a fresh start every time.**
  The record side of the capture row now shows a camcorder rather than a dot,
  and every snip opens on stills. Recording is chosen for the snip you are
  taking, so the one after a recording can no longer start filming by
  accident.

## 0.7.2 — 2026-09-15

The toolbar stays on the monitor you are snipping.


### Changed

- **The toolbar stays on the monitor you are snipping.** When a selection
  filled most of a monitor, the toolbar jumped to the next monitor over. Now
  it sits along the bottom of your selection. Drag it anywhere, another monitor
  included, and it remembers the spot.

## 0.7.1 — 2026-09-15

The shapes and redaction menus open from a second click, Crop is gone, and
there are patch notes now.

### New

- **Patch notes.** What changed in each release is written up in
  CHANGELOG.md, back to 0.2.0.


### Changed

- **The shapes and redaction buttons open their menu on a second click.** The
  first click still picks the shape the button shows; click the same button
  again to choose a different one, and once more to close the menu. The small
  triangle in the corner still opens the menu too, and is easier to hit.

### Removed

- **Crop**, which only drew a dashed box and cropped nothing. To crop a snip,
  drag the handles on the selection; for a dashed box, draw a rectangle with a
  dashed line.

## 0.7.0 — 2026-09-15

A redesigned capture flow, and snips that open about four times faster.

### New

- **A one-row chooser.** The row across the top of a snip is slimmer: capture
  or record, the mode, where the capture goes, Hide sensitive and a delay. Once
  something is selected it folds into a small tab; click it or press Space to
  open it again.
- **Last region is a mode.** Pick it from the mode menu, or press Shift+R, to
  reuse the rectangle from your previous capture. The menu shows its size.
- **Active window** (A) captures the window you were using, with nothing to aim
  at.
- **Full screen on several monitors** highlights the monitor under the pointer;
  click the one you want.
- **A one-row toolbar.** Rectangle, ellipse, line, arrow and crop share one
  button, and blur, pixelate and blackout share another. R, O, L, A and B still
  pick them.
- **A style for each tool.** The dot on the toolbar opens colour, fill, solid,
  dashed or dotted lines, and size, and every tool remembers its own. 1–7 pick a
  colour, [ and ] change the size, and D changes the line style.
- **Filled rectangles and ellipses, and dashed or dotted lines** on any shape.
- **Watermark.** Stamp a line of text or an image in a corner of your captures.
  Set it up in Settings, then switch it on from the toolbar.
- **Frosted bars.** The chooser, the toolbar and their menus sit on a blur of
  the screenshot behind them.
- **Move the toolbar.** Drag it by its edges when it is in the way, and it
  remembers the spot. On a desk with several monitors, a snip that fills a
  monitor puts the toolbar on the next one, where it covers nothing.
- **Your hide list as rows.** The words, field names and patterns Hide sensitive
  looks for are edited one per row in Settings, with Edit as text for pasting a
  whole list.
- **A one-line installer** for Windows and Linux.


### Changed

- The redaction tool called Solid is now called Blackout.

### Faster

- **Snips open in about 110ms instead of about 475ms**, measured on Linux (X11,
  GNOME). The shortcut passes its request to the running Snipux without loading
  the whole app first, and a snip no longer waits for GNOME's window animation.

### Fixed

- Window mode could crash Snipux as soon as the pointer moved.
- The toolbar and its menus could sit under the dock or taskbar, where nothing
  on them could be clicked.
- Controls could open on a different monitor from the one you were working on.
- A delay picked on the chooser row did not delay the capture.
- On a display scaled above 100%, saved snips had thinner lines than you drew.
- A shape menu's first row could not be clicked while a tool's name hint was
  showing.
- On Windows, Snipux ran behind a console window, and closing that window closed
  Snipux. The Start Menu and Startup shortcuts now start it with no console.
- If something unexpected goes wrong, Snipux keeps running and writes the
  details to `~/.config/snipux/crash.log`.

### Removed

- Freeform (lasso) capture.

## 0.6.0 — 2026-09-15

The first release on PyPI.

### New

- **Install from PyPI** with `pip install snipux` (or `pipx install snipux` on
  Linux), and update with `snipux --update`.
- **Hide sensitive**, a switch on the capture row that blacks out passwords, API
  keys, card numbers, IDs and personal details before a screenshot leaves your
  screen, using the text recognition built into Windows. Add your own words,
  field names and patterns in Settings.
- **Solid**, a third way to obscure part of a snip beside blur and pixelate.
  Blur can be reversed; a solid fill cannot.
- Clicking the tray icon opens Settings.


### Changed

- A readable font when IBM Plex is not installed, a softer accent green, and
  scrollbars that match the rest of the app.

## 0.5.0 — 2026-09-05


### Changed

- **Browser** (B) captures just your browser's page — none of the tabs, address
  bar or bookmarks — from whichever browser you were last in, on whichever
  monitor it is on, every time.

### Removed

- Full-page capture. It failed on pages that change while they scroll — live
  charts, animated ads, video — and a mode that only sometimes works is worse
  than none.

## 0.4.5 — 2026-09-05

### Fixed

- A capture indicator could be left on screen after a full-page capture.

## 0.4.4 — 2026-09-05

### Fixed

- Full-page capture failed with "frames 0 and 1 do not overlap" on long pages,
  because it started before the page had finished scrolling to the top.
- On Windows, the browser sometimes would not come to the front for a
  full-page capture.

## 0.4.3 — 2026-09-05


### Changed

- Full-page capture keeps a green outline on the page while it scrolls, counts
  the screens it has taken, and says how it ended — including when it stops on
  an endless feed.

## 0.4.2 — 2026-09-05

### Fixed

- In Browser mode the Visible / Full page switch, the toolbar and the colour
  tray piled up on top of each other and over the browser's tab bar.

## 0.4.1 — 2026-09-05

### Fixed

- Marks drawn before a full-page capture were silently dropped. The drawing
  tools now step aside while Full page is chosen; annotate the result in the
  review window instead.
- With *Capture and finish*, choosing Browser captured straight away, before the
  Visible / Full page switch could be used.


### Changed

- The overlay says "Scrolling the page…" before it steps aside.

## 0.4.0 — 2026-09-05


### Changed

- **Tab and Full page are one Browser mode.** The page is outlined first, then a
  Visible / Full page switch decides how much of it to take. Visible never
  touches your browser.

## 0.3.0 — 2026-09-05

### New

- **Tab** captures the page area of the browser in front, without its tab strip,
  address bar or bookmarks bar.
- **Full page** scrolls the browser to the end and joins the page into one tall
  image, and stops with a message on an endless feed.
- Both are greyed out, with the reason, when there is no browser to capture.

### Fixed

- On a scaled Windows display, window outlines were measured in the wrong units.

## 0.2.1 — 2026-09-05

### Fixed

- The toolbar covered the selection when the selection was near the bottom of
  the screen. It now moves above the selection instead.

## 0.2.0 — 2026-09-04

The first tagged release, for Windows and Linux, installed with pip.

- Snip a region, a window, a whole monitor or a freeform shape from a frozen copy
  of your screen, and annotate it in place: pen, highlighter, rectangle,
  ellipse, line, arrow, numbered steps, text, blur, pixelate and crop.
- Copy or save straight away, or open the review window afterwards.
- Record the same kind of selection to video, and trim it in the built-in
  player.
- Last region, a chooser row that follows the pointer across monitors,
  destinations that are remembered, and a tray notification when a capture is
  taken.
- Ctrl+Alt+S from anywhere, with Start Menu and Startup entries on Windows and a
  desktop entry and shortcut on GNOME.
