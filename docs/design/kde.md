# KDE Plasma

Snipux was built and tested on GNOME, and Hyprland has its own package. This
page covers KDE Plasma 6, Wayland first (KWin 6.0 to 6.8; Bazzite and Fedora
Kinoite are the target), with Plasma on X11 kept working. **None of it has
been run on a real Plasma desktop yet.** Every path is tested only with a
faked session bus and faked processes. TODO.md, "Unwatched on a real KDE
desktop", lists what to watch first.

The session counts as Plasma when `XDG_CURRENT_DESKTOP` contains `KDE` or
`KDE_FULL_SESSION=true` (`setup_desktop/kde/session.py`;
`capture/session.py` asks the same thing, because it cannot import that
package while the platform seam is still loading). On top of that,
Wayland-only routes also check that Qt itself runs on Wayland
(`platform/linux/session.on_kde_wayland`), the same way the Hyprland routes do.

## What each facility uses

| Facility | Plasma Wayland | Falls back to | Plasma X11 |
| --- | --- | --- | --- |
| The one grab | `org.kde.KWin.ScreenShot2.CaptureWorkspace`, at the densest screen's scale (`capture/kwin.py`) | grim, then the Screenshot portal (non-interactive) | qt-native, maim, import, scrot (unchanged) |
| Window / Active window | a KWin script over `org.kde.kwin.Scripting` that calls back with JSON (`capture/geometry/kwin.py`) | Region dragging | wmctrl, xwininfo (unchanged) |
| Global shortcuts | a hidden desktop entry with `X-KDE-Shortcuts` actions, read by kglobalacceld (`setup_desktop/kde/`) | a note in Settings | the same entry |
| Recording | gpu-screen-recorder, its own or the Flatpak's; region via KMS, full screen via `-w portal -restore-portal-session yes` | GNOME's recorder is unavailable here, so the error names what to install | X11 recorders (unchanged) |
| Instant replay | gpu-screen-recorder's replay mode, own or Flatpak | none | unchanged |
| Pin, result card | a KWin script setting `frameGeometry` and `keepAbove` (`platform/linux/kde/placing.py`) | the window shows where KWin puts it | Qt (unchanged) |
| Tray | Qt's StatusNotifierItem, which Plasma hosts | -- | the same |
| Notifications | `org.freedesktop.Notifications`, as elsewhere | -- | the same |

Still not offered on Plasma Wayland: scrolling screenshots and clicks shown in
recordings. Both need windows Snipux places itself, the bar and the frame,
outside the overlay. KWin scripting could do that the way `placing.py` does
for a pin; it has not been built.

## The grab

`CaptureWorkspace(a{sv} options, h pipe) -> a{sv}` on the bus name
`org.kde.KWin.ScreenShot2`, at `/org/kde/KWin/ScreenShot2`. KWin replies
first and then writes the raw pixels into the pipe from a thread of its own.
Snipux reads the pipe on a thread while it waits, so the order does not
matter. The reply gives `width`, `height`, `stride` and `format` (a
`QImage::Format`). KWin 6.8 sends `RGBX8888`, which Snipux converts to
`RGB32` so nothing downstream sees a format that no other backend produces.

Options sent:

- `native-resolution: true`. Without it the image is the logical size at
  scale 1. With it, the image is logical size times the largest output
  scale; screens with a lower scale are upscaled into it. `Frame` derives
  the ratio from the image size, as it does for every backend.
- `include-cursor: false`.
- `hide-caller-windows: false`. KWin 6.6 and later leave the caller's own
  windows out by default, and every other route includes them.

It is marked `is_unnoticed`: a D-Bus call and a pipe, with no dialog, flash
or sound. That alone does not turn on scrolling screenshots, which also need
the bar placed (above).

### Who KWin lets call it

KWin 6.0 to 6.7 answer only a caller whose desktop entry lists
`X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2`. KWin finds that
entry like this (`src/utils/serviceutils.h`):

1. It takes the caller's PID from the bus.
2. It reads the symlink target of `/proc/<pid>/exe`.
3. It asks KSycoca for application entries whose first `Exec=` word,
   canonicalised, is that file.
4. It reads the **first** match only.

`NoDisplay=true` entries count. `Hidden=true` entries do not, because KDE
treats them as deleted. A refused caller gets
`org.kde.KWin.ScreenShot2.Error.NoAuthorized`. KWin 6.8 dropped the check
entirely (commit 0ea31ae7), so on the owner's Bazzite none of this applies.

The first `Exec=` word is never what the app menu runs:

| Install | `/proc/<pid>/exe` | What KWin needs to see |
| --- | --- | --- |
| `.deb` | `/opt/snipux/snipux` | the menu entry's `/usr/bin/snipux` already resolves to it |
| AppImage | a binary inside `/tmp/.mount_snipuxXXXXXX/`, different at every launch | an entry naming this launch's path |
| pip / pipx | the real Python, e.g. `/usr/bin/python3.13` | an entry whose `Exec=` starts with that Python |

So setup writes `~/.local/share/applications/snipux-kwin-screenshot.desktop`
(`setup_desktop/kde/screenshot_entry.py`), with `NoDisplay=true`. Its
`Exec=` is whatever `/proc/self/exe` resolves to, followed by `-m snipux`
when that is an interpreter. When KWin refuses anyway, the backend calls
`screenshot_entry.grant()`. That rewrites the entry if it names a different
file, which is the AppImage's case at every launch, then runs
`kbuildsycoca6` and asks KWin once more. If KWin still refuses, the portal
takes the snip and the log says why, once per run.

Known weaknesses, all KWin's design:

- For a pip install, any program run by that same Python passes the check.
- Another application's entry for the same Python may be the first match,
  and then KWin refuses Snipux. The portal still works.

## Global shortcuts

Options considered:

- **The GlobalShortcuts portal.** xdg-desktop-portal 1.21 requires an app id
  for it, which an unsandboxed program only has when started from its
  desktop entry. Its first bind opens a dialog, and the shortcuts only work
  while the resident holds the portal session.
- **Registering with kglobalaccel over D-Bus.** A component registered that
  way is tied to the connection that registered it.
- **A desktop entry kglobalacceld reads by itself.** This is the one
  chosen. It needs no session and no dialog, and it is the same model as
  GNOME's custom keybindings: pressing the keys runs a command.

`~/.local/share/applications/snipux-shortcuts.desktop` (`NoDisplay=true`)
has one `[Desktop Action <name>]` per bound shortcut:

```ini
[Desktop Action snip]
Name=Snip
Exec=/path/to/snipux --snip
X-KDE-Shortcuts=Ctrl+Alt+S
```

kglobalacceld finds every application entry whose actions carry
`X-KDE-Shortcuts`, at login and whenever KSycoca changes. Snipux therefore
runs `kbuildsycoca6` after each write, and skips the write when the entry
already says the same thing. When a key is pressed, kglobalacceld runs that
action's `Exec=`, which hands the request to the running Snipux exactly as
on GNOME. The shortcuts show in System Settings → Shortcuts under Snipux.

After writing the entry, Snipux also sends `setShortcutKeys(actionId, keys,
NoAutoloading)` for that action. A shortcut kglobalacceld already knows
keeps its remembered keys rather than taking the entry's new ones, and this
call is what changes them. Before binding an optional shortcut, Snipux asks
`globalShortcutsByKey` who holds the keys. If something else does, the
shortcut is refused the way GNOME's is ("is already Spectacle's “Capture
Rectangular Region”"). Settings' clash check asks the same question.

An upgrade from a Snipux that knew nothing of Plasma binds every shortcut
that is on but not bound, and writes KWin's entry (`catch_up_kde`, through
integration revision 5).

## Recording

gpu-screen-recorder is found on `PATH`, or as the Flatpak
`com.dec05eba.gpu_screen_recorder` installed system-wide or per user
(`recording/gsr_launcher.py`). The Flatpak is started as `flatpak run
--command=gpu-screen-recorder --filesystem=<output folder> <id> ...`, as its
README says. The output folder is shared because the sandbox has a `/tmp` of
its own.

`flatpak run` becomes bubblewrap, and bubblewrap passes no signal on. A
SIGINT sent to it kills the sandbox and leaves an unplayable MP4. So
SIGINT, SIGUSR1 (save replay) and SIGUSR2 (pause) go to the recorder's own
process, found under bubblewrap in `/proc` by its `comm`.

- **A region** is `-w WxH+X+Y`, in logical coordinates, on one monitor, as on
  Hyprland. gpu-screen-recorder records it through KMS. That needs
  `gsr-kms-server` to have `cap_sys_admin`, which distribution packages set.
  For the Flatpak it needs a system-wide install, and polkit may ask for a
  password.
- **Full screen** off Hyprland is `-w portal -restore-portal-session yes`.
  KDE asks which screen once, and the token is kept for the next time.
- **With no gpu-screen-recorder at all**, recording reports that nothing
  could record and names the command that installs one. On a system with
  `flatpak`, that is `flatpak install flathub com.dec05eba.gpu_screen_recorder`.
  The Record switch is not greyed beforehand.

## Window geometry

The script loaded through `org.kde.kwin.Scripting.loadScript` and run at
`/Scripting/Script<id>` walks `workspace.stackingOrder` from the top. It
keeps normal windows and dialogs that are not minimised, are on this desktop
and activity, and are not Snipux's (by PID and app id). It sends
`{windows, active}` back with `callDBus` to the caller's own unique bus name
as one JSON string, and is then unloaded. The fields read are KWin 6's
(`activeWindow`, `desktops`) and KWin 5's (`activeClient`, `desktop`). One
answer serves both the list and the active window for a second: the frozen
frame covers the windows, so none of them can move during a snip.
