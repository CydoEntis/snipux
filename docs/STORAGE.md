# Storage

snipux has **no database**, and that is deliberate. Everything it keeps is a
small JSON file and a few plain files beside it. Captures themselves are
ordinary image and video files in folders the user chose.

Don't add SQLite, an ORM, `QSettings` or a settings framework without an
issue that shows a problem the current approach cannot handle.

## Where things live

| What                   | Where                                                    |
| ---------------------- | -------------------------------------------------------- |
| Settings               | `config.json`                                            |
| Hide list              | `hide-list.txt`, beside `config.json`                    |
| Watermark image        | `watermark/`, beside `config.json`                       |
| Pictures of the bars   | `bar-pictures/`, beside `config.json`: what the capture bars looked like, shown until they are drawn again. At most 80, and safe to delete |
| Unexpected errors      | `crash.log`, beside `config.json`                        |
| Handled failures       | `snipux.log`, beside `config.json`                       |
| Snips                  | `save_folder` setting, default `~/Pictures/snipux`       |
| Recordings             | `recording_folder` setting, default `~/Videos/snipux`    |
| Recording in progress  | `snipux-recording-<uid>` in the system temp folder (`snipux-recording` on Windows, whose temp folder is already per user), mode 0700; `~/.cache/snipux/recording` where that name is somebody else's |
| Recovered recordings   | `~/Videos/snipux/Recovered`                              |
| Instant replay buffer  | `snipux-replay-<uid>` in the system temp folder (`snipux-replay` on Windows), mode 0700; `~/.cache/snipux/replay` where that name is somebody else's |
| Saved replays          | `replay_folder` setting, default `Replays` in the recordings folder |
| Linux desktop entries  | `$XDG_DATA_HOME/applications` (`snipux.desktop` and the editor's `snipux-editor.desktop`; `snipux-image-editor.desktop` and `snipux-video-editor.desktop`, which it replaced, are kept hidden where they already exist), `$XDG_CONFIG_HOME/autostart`, `$XDG_DATA_HOME/icons/hicolor` |
| Windows shortcuts      | `%APPDATA%\Microsoft\Windows\Start Menu\Programs` (`snipux.lnk`, `Snipux Editor.lnk`, + Startup) |
| Windows Open with      | `HKCU\Software\Classes`: `Snipux.ImageEditor`, `Snipux.VideoEditor`, `Applications\<launcher>.exe`, and one value under each suffix's `OpenWithProgids` |
| Windows exe + icon     | `%LOCALAPPDATA%\snipux`: `snipux.exe`, its libraries in `_internal\`, `snipux.ico` |

The settings folder is `$XDG_CONFIG_HOME/snipux`, falling back to
`~/.config/snipux` -- on every OS, Windows included, so one folder backs up
everything. `config/store.py` is the one module that knows it.
With `SNIPUX_TRIAL=1` it is `snipux-trial` beside that one.

`%LOCALAPPDATA%\snipux` holds the same thing whichever download put it
there. The installer writes `snipux.exe`, `_internal\` and its own
`unins000.*`. The portable `snipux.exe` writes the first two itself on its
first run (`platform/windows_portable/`), about 90 MB, and replaces them
when a different version of the portable exe is run, or the tray's Update
runs one. While it does, `.staging\` holds the copy being
prepared and `.replaced\` the one being swapped out; both are gone when it
finishes, and one left by a run that was killed is deleted by the next. An
update keeps `.replaced\` until the new version has come up once (it is
renamed `.discarded\` and deleted), and moves it back if the new version
crashes first. The download itself is in `snipux-update-*` in the temp
folder, with an empty `started` or `cancelled` file the two versions leave
each other, and is deleted shortly after the new version starts. A
folder with `unins000.exe` in it is the installer's, and the portable exe
writes nothing to it.

A snip is written as `<name>.png.part` (or `<name>.jpg.part`) beside where it
is going and renamed once it is complete (`output.write_image`), so the real name never holds
half a picture. A `.part` file left in the save folder is a write that was
cut off -- by a crash or a power loss -- and is safe to delete.

The player writes an export the same way, as `<name>.part.<suffix>` -- the
suffix stays last because ffmpeg reads the container from it -- and deletes
it if the export fails or is cancelled.

A recording moved to another disk is written as `.part` and renamed the same
way. The working folder is tidied at every launch: what Copy put on the
clipboard (its `copied/` folder), takes marked `.discarded`, empty files and
the joiner's own files are deleted (the fast Windows recorder's among them:
its `.video.txt` and `.sound<n>.txt` lists, ffmpeg's `.progress.txt` and
`.log.txt`, and a `.joining.mp4` cut short; its `.piece<n>.mp4` pieces and
the `.mix.wav`, `.system.wav` and `.mic.wav` beside them are kept, as they may
be all there is of a recording). Anything else there is a recording that
was never saved -- snipux died, or the save failed and nowhere else would
take it -- and is moved to the recovered folder and announced. Nothing in it
that could be the only copy of a recording is ever deleted.

`crash.log` holds unhandled exceptions. `snipux.log` holds the failures
snipux dealt with and would once only have printed -- a shortcut that could
not be written, a snip that failed with no tray to say so -- one dated line
each, written through `log.note()`. Both are cut back to their newest half
once they pass 256 KB, both can contain paths with the user's name in them,
and Send feedback offers the end of each (Report this crash, on the
notice an unexpected error puts up, adds the end of `crash.log` alone). Nothing else is logged, and
neither file ever leaves the machine unless the user posts that report.

The Instant replay buffer is never kept between runs. While Instant replay
is on it holds the last minutes of the screen -- gpu-screen-recorder's own
replay files, or 20-second pieces on GNOME and Windows, the oldest deleted as
each new one is finished (with the fast Windows recorder, ffmpeg's own pieces,
their CSV list, 20-second WAVs of the sound and ffmpeg's progress and log
files for the take running) -- and a `saving-<n>/` folder for a save in
progress, which is moved into the replays folder (or cut and exported there)
and then deleted. The whole folder is deleted when Instant replay is turned
off, when Snipux quits, and at every start in case a run was killed before it
could. Its size is about what Settings estimates: the bitrate of the chosen
quality and resolution times the length kept, plus one piece.

A saved replay is an ordinary recording in the replays folder, named
`Replay from <date> <time>`. Snipux remembers each one it saved in
`saved_replays`; the tidy-up deletes only those, only in that folder, and
only when "Delete old replays automatically" is on. It runs at start and once
a day, moves what is older than the chosen age to the trash (or deletes it
where there is none), and forgets entries whose file has gone.

**Not stored anywhere:** the copy history -- the last 100 things snipux
copied, and no more than 256 MB of pictures among them, oldest dropped
first -- lives in memory only (`output.copy_history()`) and is gone when
snipux quits. The one exception is what the user pins (see Recents, below). Where was clicked and which shortcuts were pressed during a
recording (`recording.taps.session_taps`) is kept the same way. That is deliberate: a copied snip can show a password or a
private message, and saving every copy to disk without asking would keep it
after the user thought it was gone.

## config.json

One flat JSON object. Keys in use today:

```text
after_capture               last_tool                   save_folder
bar_position                recent_captures             setup_complete
default_ink                 recording_after             shortcut
default_tool                recording_draw_cursor       tool_defaults
filename_pattern            record_shortcut             tray_toggles
hide_sensitive              recording_filename_pattern  update_checked_on
hints_enabled               recording_folder            watermark_backing
instant_saves               recording_frame_rate        watermark_color
integration_revision        remember_tool               watermark_font
integration_target          reuse_last_region           watermark_image
last_region                 recording_audio             watermark_kind
editor_grid                 updating_to                 watermark_text
backdrop_always
history_shortcut            recents_style               accent
backdrop                    text_shortcut               measure_shortcut
steps_shortcut              recording_clicks            recording_keys
click_ring_colour           click_ring_size             shutter_sound
last_stamp                  draw_shortcut               recording_camera
camera_bubble_size          camera_mirror               language
copy_on_save                check_updates               confirmations
screenshot_format           jpeg_quality                recording_delay
recording_microphone        recording_camera_last       recent_colours
card_corner                 replay_enabled              replay_keep
replay_resolution           replay_frame_rate           replay_quality
replay_sound                replay_monitor              replay_folder
replay_after                replay_cleanup              replay_cleanup_days
saved_replays               replay_shortcut             update_channel
pro_licence                 editor_timeline_height      count_usage
usage_counted_on
```

`screenshot_format` is what a screenshot is saved as: `png` (the default) or
`jpg`. `jpeg_quality` is a whole number from 50 to 100, 88 when missing or out
of range. Neither touches the clipboard, which is always PNG.

`check_updates` and `confirmations` are both on unless stored `false`. The
first is the daily update check only; asking from the tray is unaffected. The
second is the "Copied" and "Saved" notifications; errors and warnings are
shown either way.

`count_usage` is Settings' "Count me as a user": on unless stored `false`.
On, snipux sends one GET a day to `https://snipux.com/api/ping` naming its
version, the OS, `update_channel` and how it was installed (`snipux/usage/`).
`usage_counted_on` is the day, as `YYYY-MM-DD`, that request last had a 2xx
answer; a day with no answer is tried again an hour later.

`update_channel` is which updates are offered: `stable` (the default, and
what anything else reads as) for stable releases only, or `nightly` for the
nightly builds from `dev` as well, whichever is newest (docs/releasing.md,
"Nightly builds").

`editor_timeline_height` is how tall the video editor's rows of tracks were
left by a drag of the divider over them, in logical pixels: a whole number of
at least the Video and Effects rows' height. Missing, `null` or anything else
shows every row. A double-click on the divider removes the choice (`null`).

`card_corner` is where the card that confirms a capture shows: `bottom_right`
(the default, and what anything unknown reads as), `bottom_left`, `top_right`,
`top_left`, `bottom_centre` or `top_centre`.

`copy_on_save` is Settings' "Finish with: Both": `true` means a snip that is
saved is copied to the clipboard as well. It sits beside `after_capture` and
`instant_saves`, which keep their meaning; missing is `false`. A pick in the
menu beside the overlay's green button writes `after_capture` (or, where that
is `instant`, `instant_saves`) as Settings would; Pin is never stored.

`language` is the language snipux speaks: `system` (the default) to follow
the system's, or one of `en`, `es`, `pt_BR`, `de`, `fr`, `ja`, `zh_CN`. It is
read once, at start, so a change applies the next time snipux starts.

`recording_camera` is the id Qt gives the camera shown in recordings (on Linux
usually its `/dev/video` path), or empty for none. A camera that is not
plugged in is kept, and the first one there is is used meanwhile.
`recording_camera_last` is the one used last, which the record bar's webcam
button turns back on. `camera_bubble_size` is `small`, `medium`, `large` or
`auto` (the default), which sizes the bubble to what is being recorded.

`recording_microphone` is the id of the microphone a recording listens to
(on Linux the PulseAudio source name), or empty for the system's default.
`recording_delay` is the countdown last chosen on the record bar: `No delay`,
`3s`, `5s` or `10s`. `recording_frame_rate` is the frame rate asked for, from
1 to 240 (30 when missing), or 0 for "Match the monitor": the refresh rate of
the monitor being recorded, worked out as each recording starts. Windows
records it with the fast recorder; its Qt recorder takes about 30 a second
whatever is stored.

`recent_colours` is up to three custom inks picked in the overlay's style
popup, newest first, each as `#rrggbb`.

`pro_licence` is the Snipux Pro key this computer was activated with, and is
written only while Pro is enforced (`snipux/pro/switch.py`; off today, so no
config has one yet): `key`; `instance_id`, which Lemon Squeezy gave this
computer; `computer`, the name it was activated under; `checked_at`, when
Lemon Squeezy last answered a check, in seconds since the epoch; and `refused`,
what it said the last time it said no (a key turned off or refunded), or empty.
A key is asked about again 30 days after `checked_at`, in the background, and
stays unlocked offline until 60 days after it. Deactivate in Settings → Pro
empties it. It is the one secret-ish value in the file, kept as plainly as the
rest of it: a key only unlocks features, and each one is good for 3
computers. `snipux --remove` deletes it with the file without freeing the
computer's place on the key; Deactivate first does that.

`updating_to` is the version an update is about to start, written just before
snipux restarts into it and emptied by whichever version comes up next: if it is
that one, it says the update worked.

`record_shortcut` is a key where "empty" and "missing" mean different
things. Missing is the default, `Control+Alt+R` -- unless `shortcut` already
holds that very combination, in which case the record shortcut starts off
rather than taking a key the user gave to snipping. An empty string (or
`null`, or `off` or `none` written by hand) is the user turning it off, and is
written rather than removed so that it stays off. `load_record_shortcut()`
returns `None` for off. `history_shortcut` is the same for the recents:
`Control+Alt+H`, unless either of the others holds it. `text_shortcut` is the
same again, `Control+Alt+C` unless one of those three holds it, and so is
`draw_shortcut`: `Control+Alt+D`, unless any other Snipux shortcut holds it.
`draw_shortcut` once had no default: a config.json without it now
gets one, and one where it was turned off keeps it off.

`snipux --remove` deletes `config.json`, `recents.json`, the watermark copy and
both logs, then the folder if nothing else is in it. `hide-list.txt` stays (the
user wrote it), and so do `pinned.json` and `pinned/` (the user asked for what
is in them to be kept). Snips and recordings are never touched.

`replay_enabled` is Instant replay on or off; missing is off, and nothing
records until it is `true`. `replay_keep` is seconds, one of 30, 60, 180,
300, 600, 900, 1800, 2700 or 3600 (1800 when missing or anything else).
`replay_resolution` is `native`, `1080` (the default) or `720`;
`replay_frame_rate` 30 (the default), 60 or 0, which is "Match the monitor" (the recorded monitor's refresh rate, worked out when the replay starts); `replay_quality` `low`, `medium`
(the default) or `high`; `replay_sound` `off`, `system` (the default), `mic`
or `both`; `replay_monitor` a screen's name, or empty for every screen where
the recorder can record them all and the primary screen where it cannot. `replay_folder` is empty
for the default, `Replays` in the recordings folder. `replay_after` is
`save` (the default), `open` or `ask`. `replay_cleanup` is off unless stored
`true`; `replay_cleanup_days` is 7, 30 (the default) or 90. `saved_replays`
maps each replay Snipux saved, by full path, to the day it was saved
(`YYYY-MM-DD`). `replay_shortcut` is the Save replay shortcut, empty (off)
by default, like `measure_shortcut` and `steps_shortcut`.

### Rules

- **Read and write only through `setup_desktop.load_<key>` /
  `save_<key>`.** Nothing else opens `config.json`.
- **A write never loses the file.** It goes to a temporary file beside
  `config.json` and is moved over it, and a `config.json` that exists but
  cannot be parsed is first renamed `config.json.unreadable` rather than
  replaced by the one key being written. One that cannot be read or set
  aside just now is left alone, and the save fails.
- **Reading never raises.** Missing file, unreadable file, bad JSON, a value
  of the wrong type -- each becomes the default. A hand-edited or truncated
  config must make snipux behave as if that setting were unset, never crash
  it. `install.sh` runs `--setup` on every install, so a corrupt config
  breaking setup would be a broken install.
- **Writing never raises.** `save_*` returns `False` on an `OSError`.
- **A write rewrites the whole document**, read-modify-write, so setting one
  key never drops another.
- **Validate on load, not only in the UI.** Paths that come from config (the
  watermark image, for one) must not be able to point outside the folder
  they belong in.
- **Keys are additive.** Renaming or re-typing a key needs a loader that
  still accepts the old form; users upgrade with their config in place.
- Coordinates stored in config (`last_region`, `bar_position`) say which
  space they are in, like everywhere else.
- `snipux --remove` deletes `config.json` along with the desktop integration;
  say so wherever a user might be surprised by it.

### Adding a setting

1. `load_<key>(config_dir=None)` with a sensible default and type checks.
2. `save_<key>(value, config_dir=None) -> bool` via `store.write`, in the `config/` module it
   belongs to, re-exported by `config/__init__.py` and `setup_desktop`.
3. A control on its page in `settings/`, and its name in that page's `values`.
4. Tests with `tmp_path` as `config_dir`: default, round trip, and a
   corrupt or wrong-typed value.

## Recents

Two files and a folder beside `config.json`. Each file is one JSON object,
read and written with `config.json`'s rules: reading never raises, a write
replaces the file whole, one that cannot be parsed is set aside. Both files are
readable by the user alone.

`recents.json` holds what a saved capture's file does not say, keyed by path:

```json
{"captures": {"/home/me/Pictures/a.png": {"window": "Firefox - Docs", "duration": ""}}}
```

`window` is the title of the window it was taken of, cut to 200 characters,
and `duration` how long a recording runs (`0:42`). It only holds files that are
on `recent_captures` or pinned; the rest are dropped at the next write. For
something only copied, both are kept in memory with the copy and nowhere else.
Window titles can be private, which is why no others are written.

`pinned.json` is what the user pinned, which stays until unpinned:

```json
{"pins": [{"id": "9f...", "kind": "image", "at": "2026-01-02T12:00:00",
           "file": "9f....png", "text": "", "window": "", "duration": "",
           "width": 800, "height": 600}]}
```

`kind` is `path` (`file` is the user's own file, left where it is), `text`
(the words are in `text`), `image` or `video`. For the last two `file` is a
name inside `pinned/`, never a path: the picture or recording was only ever
copied, so pinning it writes it there, the folder and the file readable by the
user alone. Unpinning deletes that file and puts the capture back in memory.
A pinned picture that is then saved becomes a `path` pin.

Pressing Delete in Recents touches nothing for four seconds, while Undo is
offered. Quitting inside them keeps the capture.

## Captures

- Snips and recordings are the user's files. snipux creates the folder if it
  is missing and never deletes or rewrites a capture it did not just make,
  except "Open an image" saving back to the file the user opened.
- Filenames come from the user's `strftime` pattern.
- `recent_captures` stores paths only, newest first, capped at 100, pinned
  ones not counted. A path that no longer exists is dropped when the tray menu
  is rebuilt. `snipux mcp` adds what its tools write, by the same call, from
  its own process: the next read sees it. A snip the user takes because an AI
  tool asked (`ask_user_to_snip`) is saved in the save folder even when it was
  only copied, so the AI tool has a file to read; the recording tools write
  beside the recording, under a name not yet taken.
- Temporary files (OCR input, export intermediates) go in the system temp
  directory and are removed in a `finally`.
- A downloaded update goes in a folder of its own there, `snipux-update-*`
  (`updates.new_download_dir`), and only after it has matched the SHA-256
  the release published. The installer is running from that folder when
  snipux quits, so it cannot be removed then: the next daily check and the
  next download remove whatever earlier updates left
  (`updates.remove_old_downloads`).
- An AppImage that updates itself writes beside itself, and nowhere else
  (`platform/linux_appimage.py`). The new file is staged as
  `.<name>.new` in the same folder and renamed over the running one, never
  written into it. The version it replaces stays as
  `<name>.<version>.bak`; any older `<name>.*.bak` is deleted, so there is
  one backup, not one per update. Nothing that points at the AppImage --
  the `.desktop` and autostart entries, the shortcut -- is rewritten,
  because the path does not change.

## Tests

Tests never touch the real config folder or the real Pictures/Videos
folders. Pass `config_dir=tmp_path` or monkeypatch the environment. A test
that leaves a file in a developer's home directory is a bug.
