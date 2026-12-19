# Platform capabilities

Every OS facility snipux reaches for, what it is used for, and what the user
sees. This is the list to check before adding a new one -- and a new one
belongs on this page in the same change.

Rule of thumb: ask the OS for as little as possible, as late as possible,
and only for something the user just asked for.

## Everywhere

| Facility | Used for | Notes |
| --- | --- | --- |
| Clipboard (`QClipboard`) | Copy, player copy | Written only when the user clicks Copy. Never read in the background; no clipboard history. |
| Local socket (`QLocalServer`/`QLocalSocket`) | a second `snipux --snip` (or `--record`, `--settings`, `--history`, `--quit`, `--editor`, `snipux FILE`, or `snipux mcp`'s copy and ask) hands its request to the running one | Local only, one per user: a socket in `$XDG_RUNTIME_DIR` (in `$TMPDIR` when that is set, `/tmp` when neither is) or a named pipe on Windows. A socket owned by anyone else is never connected to. Carries a command, a file's path or an AI tool's one-line prompt, never pixels. |
| Files | saving captures, `config.json` and friends | Only the save/recording folders, the config folder, and a file the user opened. |
| `ffmpeg` (subprocess) | H.264 on Linux, re-encoded WebM, and faster exports | Carried by the Windows downloads and the AppImage (a pinned LGPL build in `_internal/ffmpeg/`, found first), recommended by the .deb, else found on `PATH`. Never required. |
| GitHub Releases API (`urllib`, HTTPS) | the update check, and the download behind Update | One unauthenticated GET, at most once a day plus whenever the tray asks; a second GET of the release file only if the user clicks Update. No token, no identifiers, nothing sent about the machine. On Linux the system's certificate list (`platform/linux/certificates.py`) is read for it. On Windows, when Python refuses GitHub's certificate, WinINet opens the same address once so that Windows fetches the authority behind it (`platform/windows/certificates.py`); nothing is read from that reply. |
| snipux.com (`urllib`, HTTPS, a GET of `snipux.com/api/ping`) | the daily count of the people using snipux (`snipux/usage/`) | One unauthenticated GET a day while Settings' "Count me as a user" is on (the default), sent when snipux becomes resident and looked for again every hour it stays so. It names the version, `windows` or `linux`, the update channel and how snipux was installed (`installer`, `portable`, `appimage`, `deb`, `pip` or `other`), and nothing else: no ID, no file names, nothing about the person. The day is stored only once the server answers. Same certificate handling as the update check. |
| Lemon Squeezy License API (`urllib`, HTTPS, form POSTs to `api.lemonsqueezy.com/v1/licenses/`) | Snipux Pro: activating a key, checking it, freeing this computer's place on it | Nothing while Pro is not enforced (`pro/switch.py`, off today), and nothing for anyone who has not entered a key. Activate sends the key and the computer's name (its host name); validate and deactivate send the key and the instance id Lemon Squeezy gave this computer. A check runs in the background at most once every 30 days, never while starting; an offline one is forgiven for 60 days after the last answer. Same certificate handling as the update check. |
| A clear, always-on-top, fullscreen window per monitor (`WA_TranslucentBackground`) | Draw on screen | The desktop, live, under the marks, until Done or Esc; clicks go to the drawing and not the programs under it. No pixels are read: it is not a capture. Its windows are never kept out of a recording, so the marks are in one. Each pixel is 1/255 black, not clear, because Windows passes a click on a clear pixel to the window under it. |
| Camera (`QMediaDevices`, `QCamera` -> `QVideoSink`, QtMultimedia) | the camera bubble in a recording | Only when the user picks a camera for recordings (off by default), and only from arming a recording to its end; the camera's own light shows then. The pictures go to the bubble on screen and nowhere else: they are in the video because the bubble is on the screen being recorded, and none is kept. The bubble is deliberately not kept out of captures. A camera that is missing, fails or sends nothing for 8 seconds (busy, or blocked in Windows' privacy settings) is said once, and the recording goes on without it. |
| Microphone level (`QAudioSource`, QtMultimedia) | the meter on the recording bar | Only while a recording with Mic on is running, on the same device, and closed when it ends. A few samples are measured ten times a second and dropped; no sound is kept or written. Where it cannot be read the bars stay flat. Not under test: `tests/conftest.py` stubs the one function that opens it. |
| Standard input and output | `snipux mcp`, which an AI tool the user set up starts and talks to (docs/MCP.md) | Nothing on screen. Each screenshot, recording and text reading is noted on standard error, which the AI tool keeps in its log. Only while that tool runs it; nothing is listening otherwise. Its `open_in_editor`, `copy_to_clipboard` and `ask_user_to_snip` use the resident's socket as `snipux FILE` does, or start snipux detached, with nothing on its pipes, when no resident answers. An ask keeps its connection open until the user's snip is over, up to 3 minutes. |
| Default browser (`QDesktopServices.openUrl`) | Send feedback, and Report this crash on the notice an unexpected error puts up | Opens the feedback page on snipux.com with the version, the OS and a line about the system (desktop, session, Qt, kind of install) filled in, all of it in the URL's fragment, which the browser does not send to the server. No GitHub account is needed; the page links to GitHub's issue forms for anyone who would rather post there. Snipux makes no request itself; the user reads the report in the browser and sends it or not. Send feedback adds the logs only if they say yes; Report this crash adds the end of `crash.log`, the one thing it was asked to report, and nothing else. |
| System locale (`QLocale.system()`), Qt's `qtbase_<language>.qm` (`QTranslator`) | the language snipux speaks, when Settings says to follow the system; Qt's own words in it | Nothing: read once, at start. A locale snipux has no translation for is English. The `.qm` files ship with Qt; the bundles keep only the six languages snipux speaks. |

**Not used anywhere:** crash upload, accounts, location,
keylogging. The camera only for the camera bubble, above. The only network is the GitHub row above: a daily check for a newer
release, and a download only if the user clicks Update; the snipux.com row,
a daily count that names the version, the OS, the update channel and the
kind of install and nothing else (Settings can switch it off) -- and the Lemon
Squeezy row, only once Snipux Pro is switched on and a key is entered. Send feedback
and Report this crash hand a URL to the browser and sends nothing from snipux. Nothing installs
itself. The microphone is used only
when the user picks Mic for a recording (to record it, and to draw its level),
and what the computer plays is
heard only when they pick System, while it records. The
global hotkey registers one chord each. Other keystrokes are looked at only while
the user is recording steps, or a recording with Remember shortcuts turned on
(off by default): which keys are down is asked of the system, shortcuts and keys
that type nothing are told on, and anything that types is dropped on the spot
(`platform/base/inputwatch.py`). It is kept in memory only.

## Linux

| Facility | Used for | What the user sees |
| --- | --- | --- |
| `org.freedesktop.portal.Screenshot` (D-Bus, via jeepney) | the one-shot grab on Wayland | GNOME asks once, before the first snip -- "Allow Snipux to Take Screenshots?" -- and remembers the answer. It names the app by the systemd scope it runs in: started from its desktop entry or at login, that is Snipux; started from a terminal, it is asked as that terminal. The prompt gives up after 25 seconds. The portal leaves its PNG behind (GNOME's in the Pictures folder); snipux removes that one file once it has read it, and only if it was made for this request. |
| `org.freedesktop.Notifications` (D-Bus, via jeepney) | saying something happened when there is no tray icon to show a balloon from | A desktop notification. With a tray icon, the balloon is the icon's own and this is not used, except for the row below. |
| `org.freedesktop.Notifications`: `GetCapabilities`, `Notify` with actions and an `image-data` hint, then the `ActionInvoked` and `NotificationClosed` signals | the notification after a snip is copied or saved, with or without a tray icon, where there is no result card (GNOME and other Wayland desktops that let no program place a window) | A thumbnail, the size, and Open / Edit (saved) or Edit / Save (copied); clicking it edits. A server without `actions` shows it with no buttons. Nothing is written to disk for it: a copied snip stays in memory while its buttons work. The five most recent are listened to, each on a thread and bus connection of its own, until clicked or closed. Settings → General turns it off. Windows keeps its balloon, where a click edits. |
| a small window of snipux's own: placed by Qt on X11, by a Hyprland window rule (`hyprctl eval`) there | the result card after a screenshot or recording, in place of the notification | Up to three cards stacked in one window, in the corner Settings → General names (bottom right unless changed), each with a thumbnail that drags out and its own buttons. The window is as big as three cards and takes clicks only on the cards. It never takes the keyboard; a card goes after 5 seconds unless the pointer is on it. Settings → General turns it off with the notifications. |
| `pactl list sources` (from `pulseaudio-utils`, which PipeWire ships too) | listing microphones for the record bar | Nothing. Without it the choice is greyed and says why; the default microphone still records. |
| `org.kde.KWin.ScreenShot2.CaptureWorkspace` (D-Bus, via jeepney, with a pipe) | the one-shot grab on KDE Plasma's Wayland session, tried before grim and the portal | Nothing: no dialog, flash or sound. KWin 6.0-6.7 answer only a program whose desktop entry asks for it, so on Plasma `--setup` writes a hidden `snipux-kwin-screenshot.desktop` naming the running executable (the Python interpreter for pip, this launch's mount for the AppImage) and rewrites it when KWin refuses; KWin 6.8 checks nothing. Refused anyway, the portal takes the snip and the log says why once. docs/design/kde.md. |
| `org.kde.kwin.Scripting` (`loadScript`, `Script<id>.run`, `unloadScript`) with a script that answers through `callDBus` | Window and Active window modes on Plasma Wayland; placing a pin or the result card there and keeping it above (`keepAbove`) | Nothing. The script is a temp file, loaded under a name of its own and unloaded at once; it reads only window titles and frames on the current desktop, or moves one of Snipux's own windows. |
| `snipux-shortcuts.desktop` (hidden) with `X-KDE-Shortcuts` actions; kglobalaccel's `setShortcutKeys` and `globalShortcutsByKey` (D-Bus) | the global shortcuts on KDE Plasma, Wayland and X11 | Snipux's shortcuts under Snipux in System Settings → Shortcuts, changeable there. Pressing one runs `snipux --snip` (or `--record`, ...), as GNOME's keybinding does. One that something else holds is refused, with its owner named. |
| `kbuildsycoca6` / `kbuildsycoca5` (subprocess) | telling KDE one of those two entries changed | Nothing. Only when Snipux wrote or removed one. |
| `org.gnome.Shell.Screenshot` | a grab on GNOME older than 41, which answered any caller | Nothing. GNOME 41 and later refuse callers not on its allowlist ("Screenshot is not allowed"), so the portal is the route there. |
| `org.gnome.Shell.Screencast` / `ScreencastArea` | recording | GNOME's recording indicator. WebM; the interface has no audio and no pause. |
| `gpu-screen-recorder`, or the Flatpak `com.dec05eba.gpu_screen_recorder` through `flatpak run --command=gpu-screen-recorder --filesystem=<output folder>` | region/full-desktop recording on Wayland compositors such as Hyprland and KDE Plasma | MP4. Started only after the frozen-frame selection; stopped with SIGINT so the container is finalized -- for the Flatpak, sent to the recorder's own process found under bubblewrap in `/proc`, since bubblewrap passes no signal on. A region is recorded through KMS (polkit may ask for a password for the Flatpak); full screen off Hyprland goes through the ScreenCast portal, which asks which screen once (`-restore-portal-session yes`). Can record the default output, a microphone, or both: three tracks, the two mixed and then each alone. Pause and resume are SIGUSR2, in place in the one file. |
| `gpu-screen-recorder` replay mode (`-r <seconds> -replay-storage disk -o <folder>`; SIGUSR1 to save, SIGINT to stop) | Instant replay, where gpu-screen-recorder is the recorder | The tray icon's red ring and "Instant replay: on" in its menu, the whole time it runs; nothing else. Only once the user turns Instant replay on. Keeps the replay on disk in Snipux's own temp folder, never in memory, so an hour does not eat RAM; needs a gpu-screen-recorder new enough to have `-replay-storage` (an older one exits at once and Settings says so). Runs beside an ordinary recording. Hardware encoding as for recording, falling back to the CPU. |
| `org.gnome.Shell.Screencast`, in 20-second pieces, joined by a system `ffmpeg` (`-f concat -c copy`) | Instant replay on GNOME | The same ring and menu line, and GNOME's own recording indicator while it runs. Without a system ffmpeg the switch is greyed with the sentence "Instant replay here keeps short pieces and joins them when you save, which needs ffmpeg installed." and the command that installs it. About half a second may be missing where one piece ends and the next begins. Gives way to an ordinary recording (GNOME records one thing at a time) and starts again after it. |
| system `ffmpeg` (optional), PulseAudio input | recording sound, and joining a paused recording's pieces | Nothing. Without it, Pause and the System/Mic sources are greyed and say why. With both sources on, one capture of each runs beside every piece, and the join writes three Opus tracks: the two mixed, then each alone. |
| system `tesseract` (optional, subprocess) | Hide sensitive, in a snip and in the player (each frame read is one image) | On-device. Found on `PATH`, never installed by us; without it the switch is greyed with the command that installs it (`sudo pacman -S tesseract tesseract-data-eng`, `sudo apt install tesseract-ocr`). The selection goes to temp `.bmp` files, cut into bands read by one process each, and the folder is deleted after the call. Reads in the desktop's language where its data is installed, and English. Gives up after 5 seconds and says nothing was hidden. |
| `grim`, `scrot`, ImageMagick `import` | capture backends when present | Nothing. Each is one backend among several. |
| `xprop` | window geometry on X11 (Window/Browser modes) | Nothing. |
| `$APPIMAGE`, a rename in its folder, a detached relaunch (`subprocess`, new session) | the AppImage replacing itself after the user clicks Update | "Updated to Snipux X, restarting…", then the tray icon comes back. Only for an AppImage in a folder the user can write to; the file is replaced atomically and the old one kept as `<name>.<version>.bak`. No `.desktop` file or keybinding is rewritten. |
| `wl-copy` | clipboard on Wayland when Qt's is not enough | Nothing. |
| `gsettings` (`org.gnome.settings-daemon.plugins.media-keys` custom keybindings; `shell`/`mutter`/`desktop.wm` keybindings to find clashes) | binding the three global shortcuts, each in a custom-keybinding slot of its own (`snipux`, `snipux-record`, `snipux-history`), and finding chords that clash | Written by `--setup` and by Save in Settings; undone by `--remove`. The record and recents shortcuts are not bound over a chord GNOME already uses. |
| Hyprland `bindings.lua` / `hyprland.conf`, `hyprctl` | binding and validating the three global shortcuts on Hyprland | A backed-up, delimited block per shortcut (`snipux shortcut`, `snipux record shortcut`, `snipux clothesline shortcut`) is written by `--setup` and by Save in Settings, and removed exactly by `--remove`; existing bindings are not overwritten. |
| `/usr/share/omarchy/default/hypr/bindings/*.lua` | finding a chord one of Omarchy's default bindings already holds | Read only, and only on Hyprland with a Lua config. A default the user's own `bindings.lua` releases with `hl.unbind` counts as free. |
| libX11 `XQueryPointer` / `XQueryKeymap` (`ctypes`), about 60 times a second | clicks and shortcuts in other programs, for Record steps and Zoom in on clicks | Nothing. X11 sessions only, and only during one of those. Wayland shows no program another's input, so except on Hyprland steps are taken by hand there. |
| Hyprland binds that pass input on (`hyprctl eval`) and its event socket | the same, on Hyprland | Binds mouse buttons and shortcuts, never a key that types by itself; removed when the recording or steps end. |
| `$XDG_RUNTIME_DIR` (a folder in memory) | a file for what is dragged out of the recents | Nothing. Deleted when Snipux quits; never on disk. |
| Omarchy's current theme file, `gsettings` accent-color | the accent colour, where Settings says to follow the desktop | Nothing. Read only. |
| `.desktop` files, autostart, hicolor icons | app launcher and start at login | Written by `--setup`; undone by `--remove`. |
| `MimeType=` in the editor's `.desktop` file | "Snipux Editor" under "Open With" for images and recordings | Listed; Snipux does not set itself as the default -- nothing writes `mimeapps.list`. But where no default is configured for a type, XDG/GLib may pick the first entry claiming it, and user entries are searched first, so on a bare system Snipux could end up opening that type. Not yet checked: on a bare Hyprland system, run `xdg-mime query default image/png` (and `video/mp4`) after `--setup`. The `.deb` also installs it system-wide. |

Pin works on Hyprland, which is asked to float and pin the window. It is greyed on other Wayland desktops: a client cannot place its own window or keep it on
top there.

The camera bubble works on Wayland, with the same two limits, said in its
menu and in Settings: it opens where the compositor puts it, not in the
corner of the recorded area, and other windows can cover it (and be what is
recorded instead). It can still be dragged anywhere, since dragging is the
compositor's own move (`QWindow.startSystemMove`). On X11 and Windows it opens
in the bottom-left corner of the recorded area and stays on top. Linux finds
cameras through Qt's own backend (V4L2 devices), not the camera portal.

Scroll takes the region's picture several times a second, from the moment it
is framed until Done or Cancel and never otherwise: through Qt under X11 and
through `grim` on Hyprland, and nothing is shown by either. Every other Wayland
desktop grabs through the portal, which may ask or flash, so Scroll is greyed
there (`follows_scrolling()`).

## Windows

| Facility | Used for | What the user sees |
| --- | --- | --- |
| `QScreenCapture` (QtMultimedia) | the one-shot grab | Nothing. |
| `QScreenCapture` -> `QMediaRecorder` | recording, pause/resume, where the fast recorder below cannot | Windows' own recording indicator. H.264 video. No cursor option -- the pointer is never in the file, so the Settings switch is greyed with that reason. About 30 frames a second whatever is chosen, which Settings says under the frame rate. |
| system `ffmpeg` (optional): `ddagrab` (Desktop Duplication) -> `h264_nvenc`, `h264_amf` or `h264_qsv`, one process per piece, stopped with `q` on stdin | recording, pause/resume (pieces joined on stop), the pointer on or off (`draw_mouse`), the frame rate chosen | No indicator of its own: Desktop Duplication shows none. Used only where snipux has an ffmpeg (the one the Windows downloads carry, else one on the PATH) and one of the card's encoders passes a five-frame trial (once a session, on a thread); otherwise, or if it fails to start, the Qt recorder above records. The sound is still snipux's (loopback and microphone below), written to WAVs beside the video and put in, lined up, by a second ffmpeg on stop. Settings -> Recordings names the recorder ("Fast recorder: NVIDIA graphics card"). Only monitors of the first graphics card. Not yet run on a real Windows machine (docs/design/fast-windows-recorder.md). |
| DXGI `IDXGIFactory1::EnumAdapters` / `IDXGIAdapter::EnumOutputs` / `IDXGIOutput::GetDesc` (raw `ctypes`) | which `ddagrab` output a monitor is | Nothing. Read when a fast recording starts. |
| system `ffmpeg`'s segment muxer, the same grab and encoders | Instant replay, where the fast recorder records | The same ring and menu line. One ffmpeg writes 20-second MP4 pieces with no gap between them, listed in a CSV; the sound goes to 20-second WAVs beside them. A save stops it, keeps the pieces and starts another, so about a second at the moment of the save is not recorded. A smaller resolution is scaled on the card where ffmpeg has `scale_d3d11` (8.0 and later), else the monitor's own size is recorded. Gives way to an ordinary recording and starts again after it. |
| `QScreenCapture` -> `QMediaRecorder` in 20-second pieces, joined by a system `ffmpeg` | Instant replay | The tray icon's red ring and "Instant replay: on" in its menu, and Windows' own recording indicator while it runs. Resolution and bitrate go to `QMediaRecorder` (`setVideoResolution`, `setVideoBitRate`), which an ordinary recording never sets. One monitor at a time, as for recording. Qt alone cannot join the pieces without re-encoding the whole buffer at playback speed, so without a system ffmpeg the switch is greyed with the sentence that says it is needed. Gives way to an ordinary recording and starts again after it. Not yet run on a real Windows machine. |
| `QAudioInput` (the default input device, or the one chosen on the record bar, listed by `QMediaDevices`) | Mic audio in a recording | Only when the user turns Mic on. Windows may ask for microphone access. |
| WASAPI capture: the same COM interfaces as loopback below, on the default input device or the one chosen on the record bar (`IMMDeviceEnumerator::GetDevice` with Qt's device id) | Mic audio in a recording that has System on as well, mixed into System's buffer input by snipux itself | Only when both are on, and only while recording. Windows may ask for microphone access, as for `QAudioInput`. Each sound is also written alone to a WAV beside the video while it records; on stop a system ffmpeg, if there is one, adds them to the MP4 as audio tracks 2 and 3 (the mix stays track 1), and the WAVs are deleted either way. |
| a small window of snipux's own, with `SetWindowDisplayAffinity` | the result card after a screenshot or recording, in place of the balloon | The same cards, which never take the keyboard. |
| WASAPI loopback: COM `IMMDeviceEnumerator` / `IAudioClient` / `IAudioCaptureClient` (raw `ctypes`) on the default output device -> `QAudioBufferInput` | System sound in a recording | Only when the user picks System, and only while recording. Hears every app, as the speakers do. No permission is asked for and nothing is installed; Windows shows no indicator for it. Greyed when there is no output device. |
| `user32.RegisterHotKey` / `UnregisterHotKey` | the three global shortcuts | One chord each (`MOD_NOREPEAT`), under ids 1 (snip), 3 (record) and 4 (recents); `WM_HOTKEY`'s `wParam` tells them apart. Id 2 is the probe Settings uses to ask whether a chord is free. Save replay, when given a chord, is id 9. AltGr is Ctrl+Alt to Windows, so AltGr+R fires the default record chord. |
| `user32.SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` | keeping snipux's own bars out of a recording or a scrolling screenshot | Nothing. Windows 10 2004+. Where it takes, the recording bar may sit over what is filmed: top-centre of the recorded monitor when nothing beside the region is free. |
| `user32.SetWindowPos(HWND_TOPMOST, SWP_NOACTIVATE)`, once a second | the recording bar back in front of a borderless full-screen game that is always-on-top too | Nothing; the game keeps the keyboard. |
| `BitBlt` from the screen, several times a second | Scroll, from the moment a region is framed until Done or Cancel | Nothing but snipux's own outline and bar, which are excluded from the grabs. |
| `user32.GetAsyncKeyState`, about 60 times a second | clicks and shortcuts in other programs, for Record steps and Zoom in on clicks | Nothing. Only during one of those. |
| `FileGroupDescriptorW` / `FileContents` drag formats | a file for what is dragged out of the recents | Nothing. A virtual file: never on disk. |
| `winreg`, `HKCU\Software\Microsoft\Windows\DWM` | the accent colour, where Settings says to follow the desktop | Nothing. Read only. |
| `kernel32.AttachConsole` | printing `--help`/`--update` output from the windowless launcher | Nothing. |
| `kernel32.GetStdHandle`, `msvcrt.open_osfhandle` | `snipux mcp` in the windowed exe: the pipes an AI tool started it with, where Python left `sys.stdin`/`sys.stdout` as None | Nothing. Not yet tried on a real Windows machine. |
| COM `IShellLinkW` / `IPersistFile` (raw `ctypes`) | Start Menu and Startup shortcuts, and the editor's Start Menu shortcut (`SetArguments` carries its flag) | Written by `--setup` / first run of the exe; undone by `--remove`. |
| `winreg`, `HKCU\Software\Classes` | "Open with" for images and recordings: a ProgID for images and one for recordings, `OpenWithProgids` on each suffix, `Applications\<launcher>.exe` for the name | Per user, no elevation. Does not set itself as the default -- that is `UserChoice`, which nothing here writes. Written by `--setup`; undone by `--remove`, which leaves other apps' values on the same suffixes alone. |
| `shell32.SHChangeNotify(SHCNE_ASSOCCHANGED)` | telling Explorer the associations changed | "Open with" updates at once rather than after sign-in. |
| `Windows.Media.Ocr` via `powershell.exe` | Hide sensitive, in a snip and in the player (each frame read is one image) | On-device. The image goes to a temp `.bmp`, which is deleted after the call. Needs an OCR language installed; greyed with the reason if not. |
| Self-relocation to `%LOCALAPPDATA%\snipux` | the standalone exe survives a Downloads cleanup | First run only. |
| A detached start of the downloaded `snipux.exe` (`subprocess`), renames in `%LOCALAPPDATA%\snipux` | the portable exe replacing itself after the user clicks Update | "Updating Snipux…", the tray icon goes and comes back, "Updated to Snipux X." Only when that folder can be written to. The old version is kept in `.replaced` until the new one has come up, and put back if it crashes. |
| `user32.MessageBoxW` | saying a portable update failed, from a process with no tray icon | One message box, after the version they had has been started again. |

The exe is unsigned, so SmartScreen warns on first run (see
`docs/releasing.md` for why).

## macOS

Nothing yet. `platform/darwin.py` raises `UnimplementedPlatformError` for
every operation. The port will need **Screen Recording** permission for
capture and recording and **Accessibility** for the global shortcut, both
granted by the user in System Settings; this table gets filled in when it
lands.

## Adding a capability

1. Put the call in `snipux/platform/` (or a backend the platform chooses).
2. Add a `can_<x>()` / `<x>_unavailable_reason()` pair (or a per-option
   reason, like `audio_source_unavailable_reason()`) if some OSes can't do
   it, so the control is greyed with a reason rather than hidden.
3. Add its row here: what it is, what it is for, what the user sees.
4. Call out anything new that touches the network, the clipboard in the
   background, the microphone, or other apps' windows in the PR description.
   Those need the owner's explicit yes.
