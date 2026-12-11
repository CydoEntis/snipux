<h1 align="center">Snipux</h1>

<p align="center">
  <strong>Snip, annotate and record your screen — a Snipping Tool workalike for Linux and Windows.</strong>
</p>

<p align="center">
  <a href="https://github.com/CydoEntis/snipux/actions/workflows/ci.yml"><img alt="tests" src="https://github.com/CydoEntis/snipux/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://pypi.org/project/snipux/"><img alt="PyPI" src="https://img.shields.io/pypi/v/snipux"></a>
  <a href="https://pypi.org/project/snipux/"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue"></a>
  <img alt="Linux and Windows" src="https://img.shields.io/badge/platform-Linux%20%7C%20Windows-lightgrey">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-green"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#using-snipux">Using Snipux</a> ·
  <a href="#recording">Recording</a> ·
  <a href="#the-player">The player</a> ·
  <a href="#tools-and-shortcuts">Shortcuts</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img src="docs/screenshots/hero.png" width="900"
       alt="Snipux's overlay: a region selected on a frozen desktop, marked up with a box, numbered steps, an arrow and a label, with an email address in the chat blacked out automatically">
</p>

Snip an area, a window, or the whole screen. Draw on it, blur out the parts
that shouldn't be shared, and copy or save it. Or record the same
region to a video file and trim it down. The workflow Windows gives you for
free, on Linux too — and a slightly better one back on Windows.

## Features

- **Snip anything** — a region, a window, the whole monitor, the window you were
  just using, just your browser's page, or the same rectangle as last time.
- **Annotate in place** — pen, highlighter, arrows, boxes, numbered steps, text
  and blur, drawn straight onto the frozen screen. No separate editor to open.
- **Hide sensitive** — one switch blacks out passwords, API keys, card numbers
  and email addresses before the snip leaves your screen *(built in on
  Windows; on Linux it needs [tesseract](#about-tesseract))*.
- **Record the same selection** — to MP4 on Windows or WebM on GNOME, with an
  optional countdown.
- **Trim and export** — a player with a filmstrip and waveform, exporting MP4,
  WebM, GIF or a single frame.
- **Edit any screenshot or recording** — with the same tools, in one window, with everything
  you have open and saved lately beside it. Open it from the app menu, or pick
  Snipux under "Open with" for a picture or a recording.
- **Zoom in on clicks** — a recording zooms in wherever you clicked, in one
  press *(clicks are seen on Windows, X11 and Hyprland; anywhere by hand)*.
- **Copy text from anywhere** — Ctrl+Alt+C and drag over it. Reads QR codes too.
- **Record steps** — do it once, get a numbered how-to as a web page, PDF or
  picture.
- **Draw on screen** — point something out on a call or in a recording with a
  pen, highlighter, arrow or box that fades after a few seconds.
- **Measure the screen**, put a picture on a **backdrop**, and **search, join,
  compare and drag out** what you recently copied and saved.
- **Watermark** — stamp text or an image in a corner of every capture.
- **Keep the pointer out of a recording** — or in it, decided on the same row
  you pick the region on *(Linux; Windows' recorder has no cursor option)*.
- **Two shortcuts** — Ctrl+Alt+S to snip and Ctrl+Alt+R to record, on both
  platforms. Change either, or turn the second one off.
- **Speaks your language** — English, Español, Português (Brasil), Deutsch,
  Français, 日本語 and 简体中文: the system's, or pick one in Settings → General.

MIT licensed. Install it with the Windows installer, a `.deb`, an
AppImage, or `pip install snipux` — see [Install](#install). What changed in
each release is in [CHANGELOG.md](CHANGELOG.md).

## Platform support

| Platform | State | How it captures |
|----------|-------|-----------------|
| **Linux** (Ubuntu 22.04+ GNOME; Arch/Omarchy Hyprland) | Supported | Wayland via `grim`/the screenshot portal; recording via GNOME Shell or `gpu-screen-recorder`. X11 captures directly. |
| **Windows** (10 2004+ / 11) | Supported | Qt's `QScreenCapture`, plus Win32 for the hotkey and shortcuts. |
| **macOS** | Not yet | The platform seam exists; nothing behind it is implemented. Every operation raises `UnimplementedPlatformError`. |

Linux is tested against Ubuntu/GNOME and Arch/Omarchy/Hyprland. Other desktops
can use the same Wayland capture tools; recording needs either GNOME Shell or
`gpu-screen-recorder` (see [Recording](#recording)).

## Why

Linux has capable screenshot tools, but the Ubuntu/GNOME/Wayland combination is
where most of them get awkward — Wayland deliberately forbids applications from
reading the screen whenever they like, so every capture has to go through a
permission broker, and the tools that predate that constraint fight it. Snipux
treats it as the primary target rather than an afterthought.

## How it works

Capture the entire virtual desktop in a single shot, then run selection against
that frozen frame in our own overlay. The compositor is involved for exactly one
instant, which is what lets the same code path behave identically on X11 and
Wayland — and what made the Windows port a backend swap rather than a rewrite.
Everything downstream — region select, annotation, export — is ordinary drawing
on an image already held in memory.

Recording rides the same rule: **the frozen frame is still how you choose, and
recording starts once you have chosen.** The compositor is never involved while
you are dragging.

## Install

### Linux

**A file to download, if you would rather not install Python at all.** Both
artifacts on the
[latest release](https://github.com/CydoEntis/snipux/releases/latest) carry
their own Python and Qt:

```sh
# Ubuntu, Debian, Mint -- anything with apt
sudo apt install ./snipux_1.1.2_amd64.deb

# or, on any distribution, with no root and no install step at all
chmod +x Snipux-1.1.2-x86_64.AppImage
./Snipux-1.1.2-x86_64.AppImage
```

On Arch, Omarchy and other Arch-based systems, install FUSE 2 before running
the AppImage:

```sh
sudo pacman -S fuse2
```

Either way the first launch writes the same three things `--setup` does —
the desktop entry, the autostart entry and the Ctrl+Alt+S shortcut — so
there is no second command to run. Two things worth knowing:

- **Keep the AppImage somewhere it will stay.** The shortcut points at the
  file itself, so if you move it later, run it once from its new home to
  re-point the shortcut.
- **The AppImage updates itself**: pick **Update** in the tray when it
  offers one, or run `snipux --update`. It replaces the file where it is
  and keeps the previous version beside it as
  `Snipux.AppImage.<version>.bak`. The `.deb` is updated by downloading
  the newer one and installing it over the old.
- **Uninstalling the `.deb` wants `snipux --remove` first.** `apt remove`
  clears what the package installed, but the desktop entry, autostart entry,
  icons and Ctrl+Alt+S shortcut that the first launch wrote live in your own
  home directory, where no package can reach them.

The rest of this section installs Snipux as a Python package instead, which
is what `snipux --update` upgrades in place.

First, the things Ubuntu may not already have — [pipx](https://pipx.pypa.io/)
and one library Qt needs that nothing else on a stock desktop pulls in:

**One line, if you would rather not read the rest of this section:**

```sh
curl -fsSL https://raw.githubusercontent.com/CydoEntis/snipux/main/packaging/install.sh | bash
```

That checks the prerequisites below by name, installs Snipux into an
environment of its own, runs `--setup` and starts it. The rest of this
section is the same thing by hand.

```sh
sudo apt install pipx libxcb-cursor0 libva2 libva-drm2
pipx ensurepath      # only needed once, and only if pipx was just installed
```

On Arch/Omarchy the equivalent prerequisites, plus the native Hyprland capture
and recording tools, are:

```sh
sudo pacman -S python-pipx xcb-util-cursor libva grim slurp gpu-screen-recorder
pipx ensurepath
```

The libraries are not optional: without `libxcb-cursor0` Snipux installs cleanly
and then crashes on launch, behind four lines of Qt plugin text that name the
library but not the package, and without `libva` it stops at an import error.
Then:

```sh
pipx install snipux
snipux --setup
snipux &
```

**pipx, not `pip`, on Linux.** On Ubuntu 23.04 and newer (and Debian 12+) a
system-wide `pip install` is refused outright — "externally-managed-
environment" — because that Python belongs to apt. On 22.04 pip does not
refuse, which is worse rather than better: it installs into `~/.local`,
where a later `apt upgrade` of PySide6 can leave two versions disagreeing
about which one is loaded. pipx gives Snipux and its dependencies an
environment of their own and puts a `snipux` launcher on `PATH`. `--setup`
writes the pieces pipx can't — the `.desktop` entry, the autostart entry, and
the GNOME or Hyprland shortcut — and is safe to re-run. On Omarchy it adds a
delimited block to `~/.config/hypr/bindings.lua`; classic Hyprland uses
`hyprland.conf`. Existing bindings are left alone and `--remove` removes only
Snipux's marked block.

**The third line is not optional the first time.** The shortcut runs
`snipux --snip`, which needs a resident Snipux to talk to, and `--setup` only
*writes* the autostart entry — it doesn't start anything. Without it the key
you just bound does nothing until your next login. (`packaging/install.sh`
does this step for you, which is why it isn't mentioned there.)

That's it — press **Ctrl+Alt+S**.

Contributing rather than just using it? Install the repository itself, so
`pipx upgrade` refetches the branch rather than the last release:

```sh
pipx install git+ssh://git@github.com/CydoEntis/snipux.git
```

**From a clone instead.** `packaging/install.sh` does the same job without
pipx — it builds a virtual environment under `~/.local/share/snipux/venv`,
installs into it, drops a launcher in `~/.local/bin`, runs `--setup`, and
starts the app. It checks for the `python3-venv`, `libxcb-cursor0` and
`libva-drm2` prerequisites first and names the package to install if one is
missing:

```sh
git clone https://github.com/CydoEntis/snipux.git
cd snipux
./packaging/install.sh
```

### Windows

**One line, in PowerShell:**

```powershell
irm https://raw.githubusercontent.com/CydoEntis/snipux/main/packaging/install.ps1 | iex
```

That finds a Python 3.10+, installs one with winget if there is none,
installs Snipux from PyPI, writes the Start Menu and Startup entries and the
Ctrl+Alt+S shortcut, and starts it. Re-running it upgrades an existing
install. Nothing needs administrator rights.

**Or by hand.** The one prerequisite is
**[Python 3.10+](https://www.python.org/downloads/)** — tick *"Add python.exe
to PATH"* in the installer. Nothing else: no Git, no pipx, no file to
download by hand. Then, in PowerShell:

```powershell
py -m pip install snipux
py -m snipux
```

The first line takes a few minutes because it pulls down Qt. The second
starts Snipux.

**The first launch sets itself up**: a Start Menu shortcut, a Startup entry so
it is running after every login, and the **Ctrl+Alt+S** shortcut. After that,
Ctrl+Alt+S is all anyone needs — no terminal again.

`snipux --setup` does the same thing explicitly, but is not a step to hand
anyone: it is for redoing the integration after a move.
`AppController.run_first_launch_setup` already runs it the first time the app
is ever the resident instance.

**Snipux has to actually be running for the hotkey to do anything.** Unlike
GNOME's shortcut on Linux, which the desktop itself owns, Windows' hotkey is a
registration the Snipux process holds only while it's alive. That's what
autostart is for: the Startup entry means Snipux is already running by the time
you'd want to press the shortcut, from the next login onward. The first time,
start it yourself with the second command above.

**Nothing in the pip route trips Smart App Control or SmartScreen**, which
is part of why it exists. Both react to unrecognised *executables*; this is
Python source installed by the `python.exe` the user already trusts. The two
downloads below are executables, and both are unsigned — see
[what that means](#a-word-on-the-warnings).

### Or download it

Neither needs Python. Both are on the
[latest release](https://github.com/CydoEntis/snipux/releases/latest):

- **`snipux-setup-<version>.exe`** — the installer. Installs per-user (no
  admin prompt), appears in Add/Remove Programs, and starts Snipux when it
  finishes.
- **`snipux.exe`** — the same app as a single portable file. No installer,
  no Add/Remove entry: run it and it sets itself up, installing itself
  somewhere stable first so a tidy-up of Downloads doesn't break it and
  later starts are as quick as the installer's.

### A word on the warnings

Both downloads are unsigned, deliberately: a certificate Windows trusts
costs a few hundred a year plus a hardware token, which is not a trade worth
making for a tool this size.

What that means in practice:

- **SmartScreen** shows "Windows protected your PC" on first run. *More
  info → Run anyway* gets past it. Most people see this one.
- **Smart App Control**, on some Windows 11 machines, blocks the *installer*
  outright — no "Run anyway", and the message reads as though the file is
  corrupt. It does not block the portable exe, which is why both are
  published: if the installer refuses to run, download `snipux.exe` instead
  and it will work.

Full reasoning in
[docs/releasing.md](docs/releasing.md#why-the-installer-is-shipped-unsigned-alongside-the-portable-exe).

### Updating

```powershell
snipux --update
```

If that answers `'snipux' is not recognized`, use:

```powershell
py -m snipux --update
```

Then quit Snipux from the tray and press Ctrl+Alt+S to start the new one.

**Why two.** Neither form works everywhere, because it depends on how Snipux
was installed, and the same machine cannot tell you which:

| Installed with | `snipux --update` | `py -m snipux --update` |
|---|---|---|
| `py -m pip install …` (this README) | only if Python's `Scripts` folder is on `PATH` | ✅ |
| `pipx install snipux` (Linux) | ✅ | ❌ `No module named snipux` |

`pipx` puts Snipux in an environment of its own and a launcher on `PATH`, so
the bare command works and `py -m` cannot see it at all — `py` runs the
*system* Python, which has no Snipux in it. A plain `pip install` is the other
way round. Try the bare command first, since it is shorter and covers the
older instructions people may already have followed.

**Installed with pipx? There is nothing to undo.** `pipx upgrade` is the
cleanest route for those installs, and needs no reinstalling and no
uninstalling first:

```sh
pipx upgrade snipux
```

**Installed from a GitHub URL, before Snipux was on PyPI?** Also nothing to
undo. It is the same package under the same name, so upgrading replaces it in
place — pip uninstalls the old copy itself:

```powershell
py -m pip install --upgrade snipux
```

An install made from `git+https://github.com/CydoEntis/snipux.git` is the one
exception: pipx recorded that URL and keeps tracking the branch, so it
upgrades to the tip of `main` rather than to the newest release. That is
usually what someone who installed that way wanted. There is no reason to
switch a working pipx install over to `pip`, and doing so without uninstalling
first leaves two copies fighting over one Ctrl+Alt+S registration and two
Startup entries.

Either way `--update` runs exactly this on their behalf (or `pipx upgrade
snipux`, for a pipx install) — it is not a second update mechanism, just the
same one without a command to keep somewhere findable:

```powershell
py -m pip install --upgrade snipux
```

Nothing else to run: the shortcut and hotkey point at a location that does not
change between versions.

**Check it worked:** tray → Settings, bottom-left, e.g. `Snipux 1.4.1`.

> `--upgrade` compares versions, so **every release needs a new version
> number** in `pyproject.toml`. Left the same, pip decides the requirement is
> already satisfied and changes nothing — no error — so a fixed build
> published under an old number is a silent no-op and the bug gets reported a
> second time. `.github/workflows/release.yml` refuses to publish a tag whose
> number disagrees with `pyproject.toml`, which is the half of this a person
> can get wrong. (`--force-reinstall` overrides the comparison, but it also
> re-downloads Qt, so it is not what to tell people.)

**Snipux checks once a day and offers one click.** The first time you open it
on a new day it asks GitHub whether there is a newer release. If there is, the
tray says so and its menu item becomes **Update to 1.2.0** — which downloads
the new version, checks it against the SHA-256 the release published,
installs it, and starts Snipux again. On Windows that is the installer, or
for the portable `snipux.exe` the new `snipux.exe`, with the version you were
on put back if the new one does not start; on Linux it is the AppImage,
replaced where it is, with the version you were on kept beside it as `Snipux.AppImage.<version>.bak`.
Installed with pip or pipx, it runs the same upgrade `snipux --update` does,
in the background, and then starts Snipux again; if pip cannot install it,
nothing changes and the window says why and what to run by hand.

Nothing installs itself. The check can only put a sentence in the tray; every
update is a click. To stop the daily check altogether, turn off **Check for
updates automatically** in Settings → General; **Check for updates** in the
tray still works.

Where that one click is not possible, it tells you what is: `git pull` for a
copy run from its source folder, and the file to download for a `.deb` or for
an AppImage or portable exe in a folder Snipux cannot write to (installing a
package needs root, which a tray app should not be asking for).

Those are the only times Snipux touches the network, and nothing is sent but
the request: no token, no identifiers, nothing about the machine.

### Installing a specific version, or offline

Any published version installs by name:

```powershell
py -m pip install snipux==0.5.0
```

An unreleased commit still installs from this repository directly:

```powershell
py -m pip install https://github.com/CydoEntis/snipux/archive/refs/heads/main.tar.gz
```

For a machine with no network, or to pin exactly what someone runs, build a
wheel and hand them the file instead:

```powershell
python -m build --wheel
```

That writes `dist/snipux-<version>-py3-none-any.whl`, which installs the same
way — `py -m pip install snipux-1.0.2-py3-none-any.whl`. Every release
also carries its wheel and sdist on
[its GitHub release page](https://github.com/CydoEntis/snipux/releases), so
there is nothing to build for this.

### The shortcut

The default is **Ctrl+Alt+S** on both platforms.

Not Win+Shift+S, the combination the Windows Snipping Tool uses: Windows won't
hand that to a second application — `RegisterHotKey` refuses it — so Snipux
would have needed a different key on Windows regardless. One combination on both
platforms beats two. See
[docs/gnome-shortcut.md](docs/gnome-shortcut.md#why-controlalts-and-not-supershifts).

#### Using a different shortcut

```sh
snipux --setup --shortcut 'Super+Shift+X'
```

Either spelling is accepted — the readable `Super+Shift+X` or gsettings'
`<Super><Shift>x` — since both normalise to the same thing. `'Print'` and
`'F9'` work too. Anything that isn't a shortcut is rejected with an explanation
rather than bound and silently ignored.

The choice is remembered in `~/.config/snipux/config.json`, so later `--setup`
runs — including the one `packaging/install.sh` performs on every install —
keep it instead of reverting to the default. `snipux --remove` deletes it along
with everything else `--setup` wrote.

Or set it from **tray → Settings… → Shortcuts**, which records the combination
you press rather than making you spell out any syntax, and warns you if GNOME or
Hyprland already uses it. That warning only sees the desktop's own shortcuts — an
application that grabs a key directly owns it just as effectively and can't be
detected, so "No clash" is not a promise the key is free.

#### The record shortcut

A second shortcut, **Ctrl+Alt+R** by default, opens the same overlay with the
chooser row already switched to Record: drag a region and it is armed to record
instead of being taken as a screenshot. Nothing starts recording until you press
Record, exactly as when you flip the switch yourself. While a recording is
running, this or the snip shortcut stops it.

| | Default | What it runs |
|---|---|---|
| Snip | Ctrl+Alt+S | `snipux --snip` |
| Record | Ctrl+Alt+R | `snipux --record` |
| Recents | Ctrl+Alt+H | `snipux --history` |
| Copy text | Ctrl+Alt+C | `snipux --copy-text` |
| Measure | none | `snipux --measure` |
| Record steps | none | `snipux --steps` |
| Draw on screen | none | `snipux --draw` |

Change it in **Settings → Shortcuts**, or turn it off with the **×** beside it
— recording is still one click away on the overlay. From a terminal:

```sh
snipux --setup --record-shortcut 'Super+Shift+V'
snipux --setup --record-shortcut off
```

It is held separately from the snip shortcut — its own block in Hyprland's
`bindings.lua`, its own GNOME custom-keybinding slot, its own registration on
Windows — so changing or removing one never touches the other. The two cannot
share a combination, and Snipux will not bind the record shortcut over a key
something else already holds: a line of your own in the Hyprland config, one of
Omarchy's default bindings, or another GNOME shortcut. It says so and leaves
that binding alone.

**Upgrading from a version without it:** an update does not bind a new key on
its own. Run `snipux --setup`, or change a shortcut in Settings, and the record
shortcut is bound from then on. On Windows it is registered the next time
Snipux starts.

#### The recents shortcut

A third shortcut, **Ctrl+Alt+H** by default, runs `snipux --history`: what you
copied and saved lately, over the monitor you are on. Press it again to put it
away. **Settings → General** says whether it opens as the clothesline, the
stack (a strip the height of the screen) or the grid; `G` switches to the grid
and back. Copies are only ever in memory, so quitting Snipux forgets them,
except the ones you pin. It works like the record shortcut in every way above: it is in
**Settings → Shortcuts**, the **×** turns it off, it is never bound
over a key something else holds, and an update does not bind it on its own.

```sh
snipux --setup --history-shortcut 'Super+Shift+H'
snipux --setup --history-shortcut off
```

On Windows, keyboard layouts with AltGr (German, French, Polish and others)
type AltGr as Ctrl+Alt, so AltGr+R fires Ctrl+Alt+R. If that gets in the way of
typing, pick another combination or clear it.

No tray icon? `snipux --settings` opens the same window, `snipux --history`
hangs up what you recently copied and saved, and `snipux --quit` stops Snipux.

## Using Snipux

Snipux runs resident in the background (with a tray icon, where one is
available) so the shortcut reaches an already-warm process instead of paying
startup cost on every snip.

The first time it starts, a short tour shows the shortcuts you have. See it
again any time with **Show the tour** in the tray menu or in Settings.

1. **Press Ctrl+Alt+S.** The whole virtual desktop freezes into a full-screen
   overlay. This single frozen frame is what selection and annotation both work
   against, which is why the flow is identical on Wayland and X11.
2. **Choose what to capture, and what happens to it.** A row docked at the top
   of the screen carries both: a capture mode, and a destination.
3. **Drag.** Or, in Window mode, hover — the window under the cursor is
   outlined and named — and click to accept it.
4. **Annotate in place**, directly on the frozen desktop; there's no separate
   editor window. You can keep reframing as you go: drag any edge or corner of
   the selection and the ink you've already drawn stays exactly where it was
   drawn, over the same pixels, instead of moving with the selection or getting
   clipped away.
5. **Copy or save** from the bar that appears under the selection.

<p align="center">
  <img src="docs/screenshots/chooser.png" width="560"
       alt="The chooser row at the top of the screen with its capture-mode menu open: Region, Window, Full screen, Active window, Browser and Last region">
</p>

### Capture modes

| Mode | What it captures |
|------|------------------|
| **Region** | Any rectangle you drag |
| **Window** | One application's window |
| **Full screen** | The whole monitor you are on — not every monitor |
| **Active window** | The window you are in, without picking it |
| **Browser** | Your browser's page, without its toolbars |
| **Scroll** | Something longer than the screen: frame it, scroll it, press Done |
| **Last region** | The region you captured last, ready to draw on |

### What happens after a snip

Set per-capture from the chooser row, or as a default in **Settings →
Screenshots**, where it is two choices: what happens after you select a region,
and whether to finish with Copy or Save:

| Destination | What it does |
|-------------|--------------|
| **Capture and finish** | Straight to the clipboard the moment the selection is made — no overlay, no toolbar, nothing to dismiss |
| **Capture and annotate** | The frozen frame stays up with the tools on it. Copy or save when you're done. *(default)* |
| **Capture and save** | The same frozen frame and tools, with Save as the button already under the cursor instead of Copy |
| **Capture and review** | Opens the review window afterwards, which annotates too |

<p align="center">
  <img src="docs/screenshots/settings.png" width="640"
       alt="The Settings window on its General page: a search box and six sections down the side, the startup switches, how recents are shown and the accent colour">
</p>

### The review window

Copy and Save both dismiss the overlay immediately, so a snip saved to the wrong
place — or copied when you meant to save — means taking the capture again. The
review window is the answer: the image, where it went, and Copy / Save As… /
Show in Folder.

<p align="center">
  <img src="docs/screenshots/review.png" width="760"
       alt="The editor: an annotated snip, the tools over it, and Copy, Save As and Save in the footer">
</p>

Over the image are the overlay's *own* tools — the same widget, the same mark
model, so there is no second tool set to drift. They are there as soon as the
picture is. The only difference is **Crop** where the overlay has its
destination: drag out the part you want, adjust it by its handles, and press
`Enter`. Pressing Crop again shows all of it, to change your mind.

`Ctrl+C` copies the picture as it looks and `Ctrl+S` saves it.

Marks made here live in image coordinates rather than screen coordinates, so
they survive zooming and export exactly where they looked.

### One window for everything

Screenshots and recordings open in the same window. Down its left side is what
you have open and what you saved lately, as thumbnails; click one to go to it.
Each keeps its marks or its trim while you look at another, so switching never
asks you to save. A dot marks the ones with unsaved work.

**Open…** (or Ctrl+O, or dropping files on the window) opens more beside them.
Ctrl+Tab goes to the next file and Ctrl+W closes one. The button at the left of
the title bar hides the list. To open the window on its own: **Snipux Editor**
in the app menu, `snipux --editor`, or tray → **Open editor**.

## Recording

Switch the chooser row from snipping to recording — or press **Ctrl+Alt+R**,
which opens the overlay with that switch already flipped — and the same
selection you'd have screenshotted becomes the thing that gets filmed. Region,
Window and Full screen all record.

Committing a selection **arms** a recording rather than starting one, so you can
still reframe it with the handles. A row under it switches the microphone (`M`),
the computer's sound (`A`), the webcam (`W`), the pointer and a 3s / 5s / 10s
delay, and ends in **Record** (`Enter`). A delay counts down inside the region;
`Esc` goes back. While it records, a small bar shows the time and the
microphone's level, with Pause, Stop and Discard.

<p align="center">
  <img src="docs/screenshots/record.png" width="900"
       alt="A recording armed over a code editor: the selection with its handles, and the pill above it with Record, the audio source, a delay and Cancel">
</p>

Window mode films **where the window is right now**. It does not follow a window
that moves mid-recording; there's no window-following in the API to build it on.

**What you get, per platform:**

| | Linux (GNOME) | Linux (Hyprland/wlroots) | Windows |
|---|---|---|---|
| Backend | GNOME Shell D-Bus | `gpu-screen-recorder` | Qt `QScreenCapture` |
| Container | WebM — GNOME Shell picks it | MP4 | MP4 |
| Audio | System sound or mic with system `ffmpeg` | System sound or mic directly | System sound or mic |
| Pause | Yes, with system `ffmpeg` to join pieces | Not yet | Yes |
| Frame rate | Up to 30fps | Configured frame rate | ~30fps ceiling |

On GNOME the route is `org.gnome.Shell.Screencast`; on Hyprland and other
wlroots compositors it is `gpu-screen-recorder`, using the exact region chosen
on Snipux's frozen frame and SIGINT on Stop so the video is finalized. Run
`snipux --list-backends` to see which route is available and an install command
when an optional recorder is missing.

### Where a recording goes

Set the same way as a snip's destination:

| Destination | What it does |
|-------------|--------------|
| **Copy to the clipboard** | The video goes to the clipboard as a file reference, and into no folder of yours: Snipux tidies it away when it next starts. Paste it somewhere that accepts a file. *(default)* |
| **Save to a folder** | Moved into your recordings folder |
| **Open in the player** | Saved as above, then opened in the trim editor |

## The player

The `Open` destination's other half: playback, a rail with a decoded filmstrip
and a real waveform, in/out handles with a plain-language readout, and export.

<p align="center">
  <img src="docs/screenshots/player.png" width="820"
       alt="The player: a paused recording with its transport bar, and a trim rail below showing the filmstrip, waveform and the kept range">
</p>

| Key | What it does |
|-----|--------------|
| `Space` | Play / pause |
| `Shift+I` | Set the start at the playhead |
| `Shift+O` | Set the end at the playhead |
| `Shift+Z` | Zoom in from here, round what was just clicked or the middle |
| `X` | Cut out the middle: once where the cut starts, once where it ends |
| `F` | Play faster: once where it starts, once where it ends |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo a cut, a speed, Reset, or a mark |
| `←` / `→`, or `,` / `.` | Previous / next frame |
| `M` | Mute — drops the audio track on export |
| `Shift+L` | Loop the trimmed range |
| `Ctrl+S` | Export |
| `Ctrl+C` | Copy the file |
| `Esc` | Close an open menu, drop a cut you have only started, or stop Hide sensitive |

**Export formats:**

| Format | Notes |
|--------|-------|
| **WebM** | What was recorded — no re-encode when untrimmed |
| **MP4 (H.264)** | Plays anywhere. Slack, Teams, browsers. *(default)* |
| **GIF** | Silent, loops. Big above ~10 seconds. |
| **Current frame as PNG** | Just the frame under the playhead |

You can cut out as many pieces as you like. Each is hatched on the timeline:
drag its edges to change it, or press its × to put it back. Playing skips them,
so what you watch is what you will export.

**Shorten…** has two more ways to make a clip shorter. *Faster from here*, then
again where it should end, plays that stretch 2× faster: it is a blue band on
the timeline, and its label makes it 4×, 8× or normal speed again. *Cut silence*
listens to the recording and cuts out every pause longer than a second and a
half, leaving a quarter of a second either side; one Ctrl+Z puts them all back.
Quiet is judged against the recording's own loudness, so a soft voice and a
noisy room both work. Both are in every export, with or without ffmpeg: with
it, a faster stretch keeps the pitch of its sound; without it, its sound is
played in short slices so it still keeps its pitch.

Trimming re-encodes; the untrimmed original stays at its own path until you
overwrite it.

The tools are the ones a screenshot has, Crop with them, and they work the same;
drawing pauses the recording. With Select, a click on the picture plays it.
What you draw is on the whole clip unless you say otherwise: select a mark
(`V`, then click it) and **Show from here** and **Show to here** set when it
comes and goes, or drag the ends of its bar under the timeline. It is in
everything you export.

**Hide sensitive** reads the recording and puts a black box over every
password, key and card number for as long as it is on screen, the same things
it finds in a screenshot (and your own hide list). It needs the same text
recognition: Windows' own, or a system `tesseract` on Linux; without it the
button is greyed and says what to install. The boxes are ordinary marks: move,
resize or delete any of them, change when it shows, or take them all away with
one `Ctrl+Z`.

Closing a recording with a trim or marks you haven't exported asks before
throwing them away.

### About ffmpeg

Snipux does not depend on `ffmpeg`, does not bundle it, and never installs it.
But if one is already on your `PATH`, the player uses it — because Qt's bundled
FFmpeg is an LGPL build with no software x264, so it cannot encode H.264 in
software at all.

**With a system ffmpeg**, all four export formats work. **Without one**, MP4 and
GIF still work, sound included, and take a little longer. On Windows the MP4 is H.264 all the same; on Linux it is MPEG-4
Part 2, and the row says so. Only a trimmed WebM greys out, with its reason.

## Tools and shortcuts

| Key | Tool | What it does |
|-----|------|--------------|
| `V` | Select | Click a mark to move, resize, restyle or delete it |
| `P` | Pen | Drag to draw freehand |
| `H` | Highlighter | Sweep over the text that matters and it snaps to the lines, one band per line. Its style button switches it to freehand |
| `R` | Rectangle | Drag to box something in. Its button also holds Ellipse (`O`), Arrow (`A`), Straight line (`L`) and Callout |
| `A` | Arrow | Drag from tail to head. Shift keeps any line or arrow to 45° steps, and a box square |
| `Shift+C` | Callout | Drag from the thing it points to, to where the words go, then type. A click puts the words there with no tail |
| `N` | Numbers | Click to drop the next numbered marker |
| `K` | Stamp | Click to drop a check, cross, star, warning, question, info, heart, thumbs up or pointer, or a NEW/FIXED/BUG/TODO/OK/NO badge; drag to size it |
| `T` | Text | Click, then type into the label |
| `B` | Blur | Drag over anything private to obscure it. Press again for Pixelate, Blackout (nothing underneath is left to recover) and Spotlight (dims everything else) |
| `X` | Eraser | Click a mark to remove it |
| `C` | — | Colour and width |
| `I` | Eyedropper | Click a pixel to copy its colour as hex, or Shift+click for `rgb(…)` |
| `Ctrl+Z` / `Ctrl+Shift+Z` | — | Undo / redo |
| `Ctrl+H` / `Ctrl+Backspace` | — | Hide the marks / clear them all |
| `Ctrl+C` / `Ctrl+S` / `E` | — | Copy / save / open in the editor |
| `Enter` | — | Finish the way the green button says |
| `Tab` | — | Switch the selection between screenshot and video |
| `Space` | — | Open the capture-mode menu |
| `Esc` | — | Close the open menu, or let go of a selected mark; otherwise close without capturing |
| `?` | — | Toggle the on-screen shortcut hint bar |

Tool shortcuts and `Enter` are suppressed while a text label or a slider has
keyboard focus; `Esc` and undo/redo always work regardless. The image and video
editors keep their own keys, where `E` is the eraser, `S` numbered steps and `C`
the callout.

## Where files go

| | Folder | Default filename |
|---|---|---|
| Snips | `~/Pictures/snipux` | `Screenshot from YYYY-MM-DD HH-MM-SS.png` (or `.jpg`) |
| Recordings | `~/Videos/snipux` | `Recording from YYYY-MM-DD HH-MM-SS.webm` |

Both directories are created if they don't exist yet, and a toast confirms the
path each time. The folder and filename pattern are both configurable in
Settings.

If Snipux runs into an error it did not expect, it keeps running and writes the
details to `~/.config/snipux/crash.log`, beside its settings. To tell us about
it, pick **Report a problem...** in the tray menu or in Settings: it opens a
GitHub issue in your browser with your versions filled in, and asks first
before adding the log.

## Command reference

| Command | What it does |
|---------|--------------|
| `snipux --grab [FILE]` | Write the whole desktop as a PNG to `FILE`, or to standard output |
| `snipux` | Start the resident/tray instance (or open Settings in the one already running) |
| `snipuxw` | The same, with no console window. On Windows this is what the Start Menu and Startup entries run, and what a bare `snipux` starts before giving the terminal back — so closing the terminal does not close Snipux |
| `snipux --snip` | Ask the running instance to start a capture, starting one first if needed. This is what the shortcut runs |
| `snipux --record` | The same, with the overlay already switched to Record. This is what the record shortcut runs |
| `snipux --settings` | Open Settings — the way in on a machine with no tray icon |
| `snipux --history` | Show what you recently copied and saved, as the clothesline, the stack or the grid, or put it away. This is what the recents shortcut runs |
| `snipux --copy-text` | Copy text, or a QR code, from anywhere on the screen |
| `snipux --measure` | Measure something on the screen |
| `snipux --steps` | Start recording steps, or take one while they are being recorded |
| `snipux --draw` | Draw over the screen, or stop drawing |
| `snipux --quit` | Stop the Snipux that is running |
| `snipux FILE` | Open FILE in its editor: a recording (`.mp4`, `.webm`, `.mkv`, `.mov`) in the player, an image in the review window |
| `snipux --editor` | Open the editor window, to open or drop a screenshot or a recording into. The older `--image-editor` and `--video-editor` do the same |
| `snipux --setup` | Install desktop integration — including the editor's app-menu entry and "Open with" — without setting Snipux as the default app for anything. Safe to re-run |
| `snipux --setup --shortcut '…'` | Same, binding a specific accelerator and remembering it |
| `snipux --setup --record-shortcut '…'` | Same, for the record shortcut. `off` leaves recording without one |
| `snipux --setup --history-shortcut '…'` | Same, for the recents shortcut. `off` leaves it without one |
| `snipux --remove` | Undo everything `--setup` wrote, and delete Snipux's settings, watermark image and logs. Snips, recordings and your Hide sensitive word list are kept |
| `snipux --update` | Fetch and install the newest Snipux from PyPI, then say what to restart. `py -m snipux --update` is the same thing where `PATH` has no `snipux` on it |
| `snipux --list-backends` | Print every capture *and* recording backend, its availability, and why the unavailable ones aren't |

## Uninstall

Run `snipux --remove` **first**, so the desktop entry, the autostart entry,
the installed icons and the bound shortcut all go with it. So do Snipux's own
settings, watermark image and logs; your snips, recordings and Hide sensitive
word list (`hide-list.txt`) stay.
Then remove the package the way it was installed.

Installed with pipx:

```sh
snipux --remove
pipx uninstall snipux
```

Installed with pip:

```powershell
py -m snipux --remove
py -m pip uninstall snipux
```

If you are unsure which you have, `pipx list` and `py -m pip show snipux`
answer it — and if both do, you have two copies, which is worth fixing:
they fight over one Ctrl+Alt+S registration, and whichever loses simply
never answers the shortcut. Remove one of them.

Uninstalling only removes the installed package — it has no idea `--setup`
also wrote files outside it, so skipping `--remove` first leaves an autostart
entry pointing at a binary that no longer exists, a dead keyboard shortcut, and
a ghost entry in your application list. `--remove` only ever splices its own
custom-keybinding slot out of GNOME's list, so any other shortcuts you've set up
by hand are left alone. Safe to re-run, same as `--setup`.

On Windows, `snipux --remove` also removes the copy of itself it relocated into
`%LocalAppData%\snipux` on first run.

## Troubleshooting

**No tray icon.** Stock Ubuntu/GNOME ships no legacy tray icon support at all
unless the
[AppIndicator and KStatusNotifierItem Support](https://extensions.gnome.org/extension/615/appindicator-support/)
GNOME Shell extension is installed and enabled. Without it, Snipux still runs
and still answers the shortcut, and says what it has to say in desktop
notifications instead. Use `snipux --settings`, `snipux --history` and
`snipux --quit` — or the same three under Snipux's icon in the app grid — in
place of the menu. Install the extension if you want the icon and menu back.

**Capture fails, or a permission prompt appears every time.** On Wayland,
capture goes through `xdg-desktop-portal`, which owns the permission prompt
itself. If a capture reports the request was cancelled, press the shortcut again
and approve the prompt when it appears. If it instead reports the request failed
outright, check that `xdg-desktop-portal` and a desktop-appropriate portal
backend (e.g. `xdg-desktop-portal-gnome`) are installed and running — Snipux
can't get pixels if the portal that owns them refuses, or isn't there at all.

**Recording is unavailable.** `snipux --list-backends` answers this directly:
capture and recording are separate registries with separate answers. On Linux,
recording needs GNOME Shell — see [Recording](#recording).

**`No module named snipux` when updating.** `py` runs the *system* Python,
and Snipux is not installed in it — which is normal if it was installed with
`pipx`, whose whole job is to keep it in an environment of its own. Use the
bare command instead:

```powershell
snipux --update
```

If neither that nor `py -m snipux --update` works, nothing is installed where
either can see it. `pipx list` says whether pipx has it; `py -m pip show
snipux` says whether the system Python does. Install per
[Windows](#windows) above and both will work.

**`'snipux' is not recognized`.** The opposite case: it is installed in the
system Python, but that Python's `Scripts` folder is not on `PATH`. Use
`py -m snipux --update`, which does not need `PATH` at all. (Re-running the
Python installer and ticking *"Add python.exe to PATH"* fixes it properly.)

**Nothing happens when I press the shortcut.** Check `snipux --snip` works when
run by hand from a terminal. On Windows, check Snipux is actually running: the
hotkey is a registration the process holds, and Windows releases it the moment
the process exits.

**Something stopped working partway through a snip.** Look in
`~/.config/snipux/crash.log` (on Windows, `%USERPROFILE%\.config\snipux\crash.log`).
Each unexpected error is written there once, with the version it happened in.
**Report a problem...** in the tray menu or Settings opens a GitHub issue in
your browser with your versions filled in, and offers to add the newest part of
that log; nothing is posted until you post it.

## What hasn't been tested yet

Development has happened on Windows and in an Ubuntu VM. These are believed to
work from the design but haven't been verified on real hardware:

- Fractional display scaling on a real machine at 1.25× — the test suite is kept
  green at 1.0× and 1.5×
- X11 sessions end to end — the D-Bus recording route works, but the overlay and
  capture path under a real X11 session remain less exercised than Wayland
- Pasting into a file manager or chat app — the clipboard mime data is verified
  correct on the wire, but nobody has watched a paste land
- macOS, entirely

If one of these is where something goes wrong, that's a known gap, not a
mystery.

## Requirements

- **Python 3.10+** (not needed for the Windows `.exe`)
- **PySide6 6.8+** and **jeepney** — installed automatically
- **`libxcb-cursor0`** on Linux (`sudo apt install libxcb-cursor0`). Qt 6.5+
  needs it to load its xcb platform plugin, and nothing else on a stock Ubuntu
  desktop pulls it in. Without it Snipux installs cleanly and then crashes on
  launch; `packaging/install.sh` checks for it before doing anything.
- **`python3-venv`** on Debian/Ubuntu if you use `packaging/install.sh`
- **Ubuntu 22.04+** (Wayland or X11), **Arch/Omarchy with Hyprland**, or
  **Windows 10 2004+ / 11**
- **`ffmpeg`** — genuinely optional, never installed. See
  [About ffmpeg](#about-ffmpeg).
- **`tesseract`** — genuinely optional, never installed. Hide sensitive on
  Linux uses it. See [About tesseract](#about-tesseract).

### About tesseract

Windows can read the text in a picture by itself. Linux cannot, so on Linux
**Hide sensitive** uses `tesseract` if it is installed. Snipux does not
depend on it, does not bundle it, and never installs it. Without it the
switch is greyed and says what to run:

```sh
sudo pacman -S tesseract tesseract-data-eng   # Arch, Omarchy
sudo apt install tesseract-ocr                # Ubuntu, Debian
```

It takes effect on the next snip, with no restart. Text is read on your
machine and nothing is sent anywhere. Snipux reads in English, and in your
desktop's language as well if that language's tesseract data is installed.
If a snip cannot be read within five seconds, Snipux says the sensitive
text was not hidden rather than letting it go out unchecked.

## Development

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

QT_QPA_PLATFORM=offscreen python -m pytest -q     # the verify step
python -m snipux                                  # run it
```

Tests must pass headless — a build machine has no display. `QWidget.grab()`
runs a full `paintEvent` into an offscreen pixmap without showing anything, and
that's the preferred way to test painting code.

[CLAUDE.md](CLAUDE.md) is the working guide to the codebase: the one
architectural rule, the module layout, and the conventions. `docs/design/`
holds the locked design handoffs, each with a `divergences.md` recording what
was built differently and why — read those before "fixing" anything back to a
handoff.

## Contributing

Issues and pull requests are welcome. Please read
[CONTRIBUTING.md](CONTRIBUTING.md) first — it's short, and it covers the two
things that matter most here: the architectural rule that isn't negotiable, and
why a green test suite is weaker evidence in this codebase than you'd expect.

## Licence

MIT — see [LICENSE](LICENSE).
