# Releasing Snipux

Snipux is MIT-licensed and published from its own GitHub repository.

> **PyPI is being retired.** The release that tells pip installs to switch is
> the last one that should reach PyPI. After it, delete the `pypi` job from
> `.github/workflows/release.yml`. Both install scripts and the app itself
> already use the GitHub Release only.

There are four channels:

1. **PyPI.** `pip install snipux` / `pipx install snipux`, and what both
   installers (`packaging/install.sh`, `packaging/install.ps1`) and
   `snipux --update` fetch. Published automatically when a `v*` tag is
   pushed -- see [What the tag does](#what-the-tag-does).
2. **The GitHub Release** for the same tag, carrying the same wheel and
   sdist. Created by the same workflow.
3. **The Linux `.deb` and AppImage**, built and attached by the same
   workflow. Both carry their own Python and Qt, so they are what someone
   installs who does not have (or want) either -- see
   [Building the Linux artifacts](#building-the-linux-artifacts).
4. **The Windows `snipux.exe` and `snipux-setup-<version>.exe`**, built and
   attached by the same workflow on a Windows runner. Both ship: the installer for everyone, the portable exe
   for the machines Smart App Control refuses to run an unsigned installer
   on (see [Why the installer is shipped
   unsigned](#why-the-installer-is-shipped-unsigned-alongside-the-portable-exe)).

Work lands on `dev`; `main` moves only when a release is cut, so `main` is
always the last released version.

Besides those, every night `dev` is built into the same downloads as a
GitHub **pre-release** -- see [Nightly builds](#nightly-builds). Those are
for the owner to try; nobody is offered one unless they have switched
Settings -> General -> Updates to Nightly.

## Cutting a release

### 1. Merge `dev` into `main`

Open a pull request from `dev` to `main` and merge it once CI is green on
both runners.

### 2. Bump the version, in both places, and date the changelog

```sh
# pyproject.toml     -> version = "0.9.0"
# snipux/__init__.py -> __version__ = "0.9.0"
# CHANGELOG.md       -> "## Unreleased" becomes "## 0.9.0 — YYYY-MM-DD",
#                       with a fresh empty "## Unreleased" above it
```

Commit it as `chore(release): 0.9.0`.

`__version__` is **not** read from `pyproject.toml`. Changing one and not the
other produces a build whose metadata and whose own reported version disagree,
which is the kind of thing nobody notices until a bug report quotes the wrong
number. The release workflow refuses a tag that disagrees with
`pyproject.toml`, but it does not check `__init__.py`.

### 3. Confirm the suite is green, at both scalings

```sh
QT_QPA_PLATFORM=offscreen python -m pytest -q
QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=1.5 python -m pytest -q
```

Both, not one. 1.5 catches a whole class of coordinate-space bug that 1.0
cannot -- see TODO.md, "Fractional display scaling".

A green suite is necessary and **not sufficient** here. Read TODO.md's "The
trap, restated" before treating it as a release gate: 1,444 tests once passed
while the primary Linux recording path could not have worked even once. Drive
whatever changed, on a real screen, before tagging.

### 4. Tag it

```sh
git tag -a v0.9.0 -m "v0.9.0"
git push origin v0.9.0
```

### 5. Watch the workflow finish

Nothing else is needed by hand. The tag builds and attaches every artifact:
the wheel and sdist, the `.deb` and AppImage on an Ubuntu runner, and the
Windows exe and installer on a Windows one.

Both packaging jobs are `continue-on-error`, so a failure leaves a release
that is complete apart from that platform's files. Build the missing ones
with the scripts below and `gh release upload` them, or re-run the job.

## What the tag does

`.github/workflows/release.yml` runs on every pushed `v*` tag:

1. checks the tag matches `version` in `pyproject.toml`, and stops if not;
2. builds the wheel and sdist with `python -m build`;
3. publishes them to PyPI with **trusted publishing** -- no API token is
   stored anywhere; PyPI checks the workflow's own identity, which is why
   the job needs `id-token: write` and why the PyPI project names that
   workflow file exactly (renaming it breaks publishing);
4. creates the GitHub Release for the tag (or adds the files to it) with
   generated notes;
5. builds the Linux `.deb` and AppImage on an `ubuntu-22.04` runner,
   smoke-tests the bundle by running `--list-backends` out of it, and
   attaches both to that release;
6. builds the Windows exe and installer on a `windows-latest` runner,
   smoke-tests the exe the same way, and attaches both.

Steps 5 and 6 are `.github/workflows/packages.yml`, a reusable workflow that
`nightly.yml` calls too, so a nightly is built exactly the way a release is.
For a release they are `continue-on-error` and run *after* the release exists, on
purpose: a packaging step that fails must not hold back a release whose
wheel, sdist and notes are already good. When one does fail, the release is
complete apart from that platform's files -- build them with the scripts
below and `gh release upload` them, or re-run the job.

PyPI refuses a second upload of a version number that has already been
published, even if that upload was later deleted. A mistake after the tag
means a new patch version, not a re-tag.

The notes are generated from the last *stable* release, named outright
(`--notes-start-tag`): the nightlies are releases too, and notes counted
from last night's would leave out nearly everything.

### Publishing by hand (only if the workflow cannot)

```sh
rm -rf dist build *.egg-info
python -m build
twine check dist/*
twine upload dist/*
```

The `rm -rf` matters: `python -m build` does not prune stale files from
`dist/`. `twine` wants `__token__` as the username and a PyPI API token as
the password -- set `TWINE_USERNAME`/`TWINE_PASSWORD` in the shell, and never
write the token into a file in this repository.

## Nightly builds

`.github/workflows/nightly.yml` runs at 03:00 UTC every day, and whenever it
is started by hand (Actions -> nightly -> Run workflow). It builds `dev`:

1. **Plan.** It notes the commit `dev` is at, and stops -- green, having
   done nothing -- if the newest nightly was built from that same commit.
   Each nightly's notes say which commit that was.
2. **Number it.** The next minor after the newest stable tag, as a PEP 440
   development release: after `v1.16.0`, the build of 13 December 2026 is
   `1.17.0.dev20261213`. That is the number in the wheel, in
   `__version__`, and in every file name on the release, so the update
   check finds a nightly's files exactly as it finds a release's. People
   see it as **`1.17.0-nightly.20261213`** (`snipux/updates/versions.py`):
   in Settings, the tray, the update window and a bug report. Both
   spellings sort the same way: `1.16.0 < 1.17.0.dev20261213 < 1.17.0`.
   The number is written into `pyproject.toml` and `snipux/__init__.py`
   inside the build jobs only (`packaging/stamp_version.py`), never
   committed. The `.deb` says `1.17.0~dev20261213`, so apt also counts it
   as coming before 1.17.0.
3. **Build** the wheel and sdist, then the AppImage, `.deb`, portable
   `snipux.exe` and `snipux-setup-<version>.exe` with `packages.yml` -- the
   same jobs a release uses, at the pinned commit.
4. **Publish** it as a pre-release tagged `nightly-YYYYMMDD`, titled
   `snipux 1.17.0-nightly.20261213`. Until then it is a *draft* under a
   throwaway tag (`nightly-draft-<run id>`), which only people with write
   access can see. It is published only once every file is on it, and
   never as "latest" (GitHub will not make a pre-release latest anyway). A
   run that fails or is cancelled deletes its draft, so a half-built
   nightly is never visible and the stable release stays latest. A second
   run on the same day replaces that day's nightly.
5. **Prune.** Only the newest seven nightlies are kept; older ones are
   deleted with their tags. Stable releases are never touched.

A nightly is never uploaded to PyPI.

**How the app picks one.** On the stable channel (the default) the update
check asks for `releases/latest`, which never returns a pre-release, so
nothing changed for anyone who has not opted in. On the nightly channel it
asks for the list of releases instead and offers whichever is newest,
nightly or stable. Either way it is one GET to the Releases API, at the
start, every few hours and when asked. A nightly build switched back to the stable
channel is offered the newest stable release even when its number is
lower, which is the way back.

**Running the first one.** After `nightly.yml` is on `dev`, run it once by
hand: Actions -> nightly -> Run workflow (branch `dev`), or
`gh workflow run nightly.yml --ref dev`. The schedule takes over from the
next night. Scheduled workflows only run from the default branch, which
is `dev`.

### Cutting a stable release from a nightly

When a nightly has been tried and is good, release *that* commit -- the one
its notes name -- rather than whatever `dev` has moved on to since:

1. If `dev` has not moved since, open the `dev` -> `main` pull request as
   usual. If it has, push a branch at the nightly's commit
   (`git push origin <sha>:refs/heads/release/1.17.0`) and open the pull
   request from that branch instead.
2. Bump the version to the nightly's own number without its `.dev` part --
   `1.17.0` for `1.17.0.dev20261213` -- and carry on from [Cutting a
   release](#cutting-a-release), step 2. A stable number lower than the
   nightly's (`1.16.1` here) is not offered to anyone still on the nightly
   channel, since their build counts as newer.
3. Once the tag is pushed, the next nightly numbers itself after it
   (`1.18.0.dev...`).

## Building the Linux artifacts

The release workflow does this, and nothing below is needed to cut a
release. It is here for changing the packaging itself, where the loop is
build, install, run, rather than tag and hope.

```sh
./packaging/linux/build_appimage.sh   # dist/Snipux-<version>-x86_64.AppImage
./packaging/linux/build_deb.sh        # dist/snipux_<version>_amd64.deb
```

Both run on Linux only — PyInstaller bundles the interpreter and libraries
of the machine it runs on, so there is no building either of these from
Windows. Both `source` `build_bundle.sh`, which is what actually produces
`dist/snipux/` (PyInstaller, `packaging/linux/snipux.spec`, in a build venv
under `build/venv-linux`); each then packages that same directory. Building
both in a row builds the bundle twice, which is slower but keeps either
script runnable on its own.

**The AppImage and the Windows exes carry ffmpeg; the .deb recommends it.**
`packaging/fetch_ffmpeg.py` downloads one pinned LGPL build from
BtbN/FFmpeg-Builds, checks its SHA-256 and leaves the program, its licence
and a note of where its source is in `build/ffmpeg*/`, with the archive kept
beside it so a rebuild does not fetch it again. `build_appimage.sh` copies
that into the AppDir's `usr/bin/_internal/ffmpeg/`; `build.ps1` fetches it
before PyInstaller and the Windows spec carries it in both exes. Moving to a
newer build is a change to that one file: the release, the version and both
digests. Pin a month-end autobuild -- BtbN prunes the daily ones after a
couple of weeks, and a pin to one would break every build once it went.

**The bundle is onedir, not onefile, deliberately.** A onefile build unpacks
all of Qt into `/tmp` before `main()` runs, on every launch — dead time
between the keypress and the frozen screen, every single snip. The AppImage
gets the one-file property back anyway by mounting rather than extracting.

**Build on the oldest Ubuntu we support.** glibc is forward- but not
backward-compatible, so an artifact built on a newer release fails on 22.04
with `GLIBC_2.38 not found`. That is why the workflow pins `ubuntu-22.04`
rather than `ubuntu-latest`, and why a hand-built artifact from a newer VM
should not be uploaded to a release.

**What each one installs.** The `.deb` puts the bundle in `/opt/snipux`,
symlinks `/usr/bin/snipux`, and ships a system `.desktop` entry and the
hicolor icons so Snipux is in the application list before it has ever run.
The AppImage installs nothing. In both cases the *first launch* is still
what writes the autostart entry and binds the GNOME shortcut (`app`'s
`run_first_launch_setup`), because neither is something a package can write
on a user's behalf. The user-level `.desktop` that first launch also writes
shadows the system one by XDG precedence rather than appearing beside it,
so the application list shows one launcher either way.

**Why the AppImage needed a code change.** `find_console_script()` returns
`sys.executable` for a frozen build, which inside an AppImage is the
squashfs mount for that one run (`/tmp/.mount_snipuxXXXXXX/...`) — a path
that is gone by the time anything reads the `.desktop` entry or the GNOME
shortcut written from it. It reads `$APPIMAGE` first now, which AppRun sets
to the `.AppImage` file itself. Moving that file therefore breaks the
shortcut until Snipux is run once from the new location, which is why the
README says to keep it somewhere it will stay.

**The AppImage's filename is part of the update.** A running AppImage
finds its replacement on the release by name:
`Snipux-<version>-<uname -m>.AppImage` (`linux_appimage.asset_name`), which
is what `build_appimage.sh` writes. Rename the asset and every installed
AppImage stops offering the one-click update and falls back to "download it
from the Releases page". It also needs the SHA-256 GitHub attaches to an
uploaded asset (`digest` in the Releases API): an asset with none is never
downloaded. Nothing has to be published by hand for either -- the release
workflow's upload does both -- but an asset re-uploaded under another name,
or attached by a tool that bypasses the API, breaks it.

**Trying the update without making a release.** Never against the
installed copy. What worked, on Hyprland:

1. Build an AppImage from the branch and copy it to a scratch folder
   (`/tmp/x/apps/Snipux.AppImage`). A second copy with a few bytes appended
   is the "new release": it still runs, and its SHA-256 differs.
2. Stand in for GitHub with a local HTTPS proxy that answers `CONNECT`
   itself, using a certificate for `api.github.com` signed by a throwaway
   CA, and serves `/repos/CydoEntis/snipux/releases/latest` (a `tag_name`
   of `v99.0.0`, the asset's name, URL and `digest`) and the file. The
   certificate needs the extensions Python's strict verification wants
   (`basicConstraints`, `keyUsage`, `authorityKeyIdentifier`).
3. Run the scratch copy with `https_proxy` pointing at the proxy,
   `SSL_CERT_FILE` at the CA, and `HOME`, `XDG_CONFIG_HOME`,
   `XDG_DATA_HOME` and `TMPDIR` in the scratch folder. `TMPDIR` is what
   keeps it off the real resident's socket. Seed its `config.json` with
   `setup_complete`, `integration_target` (its own path) and
   `integration_revision`, or its first launch binds a shortcut.
4. `Snipux.AppImage --update` exercises download, check and replace. For
   the restart, start it with no arguments, then click its tray item over
   D-Bus: `com.canonical.dbusmenu.GetLayout` on its `/MenuBar` finds
   "Update to 99.0.0", and `Event <id> clicked` presses it.
5. Check the file's SHA-256 is the served one, the `.bak` is the old one,
   the old PID is gone and exactly one new process has the scratch path
   as its `$APPIMAGE`. Stop it by that PID.

**The portable exe's filename is part of the update too.** It looks for
exactly `snipux.exe` on the release (`windows_portable/update.py`), and
needs its published SHA-256 the same way. The running version starts that
file as `snipux.exe --finish-update [single-file]` and waits for it to leave
a file named `started` beside itself; a `cancelled` file there tells it to
stop. Those are read by a *different* version of Snipux, so a release that
changes any of them, or stops carrying the folder build, cannot be updated
to from the ones before it.

## Building the Windows exe

SNX-96 produces a standalone `snipux.exe` that runs with no Python
installed — the sole Windows release artifact (SNX-104: the Inno Setup
installer that used to wrap it, SNX-97, is gone; see "Why there's no
installer" below). This needs a Windows machine (or a VM) with Python
3.10+ and pip on PATH.

```powershell
powershell -File packaging\windows\build.ps1
```

This builds two things with PyInstaller (`packaging\windows\snipux.spec`):
`dist\snipux.exe`, the portable onefile download, and `dist\snipux\` — the
same app as onedir, `snipux.exe` with its libraries in `_internal\` beside
it, which is what the installer ships. Onefile unpacks the whole bundle into
`%TEMP%\_MEI*` on every launch and Defender scans each DLL as it lands: on
the build machine `--list-backends` took about 1.1 s that way against about
0.15 s from the onedir tree (about 2.2 s for an installed onefile 1.2.2).
The portable exe pays that only when the downloaded file itself is run: it
carries the onedir exe inside it (`_folder_build\snipux.exe`, about 3.5 MB)
and on first run lays down the same onedir tree in `%LOCALAPPDATA%\snipux`
from what its bootloader has just unpacked, then finishes every launch from
there (`snipux/platform/windows_portable/`). Measured with `--help` on
the build machine: 1.06 s for the old portable exe on every start; now
1.75 s once per version, 0.13 s from the shortcuts afterwards, and 1.15 s
if the downloaded file is run again. The download grew from 37.6 to
41.0 MB and the install it makes is 89 MB, the same as the installer's.
Both builds also leave out what PySide6's hooks collect but snipux never
loads — software OpenGL, the PDF image plugin and Qt6Pdf, Qt's TLS
backends and their OpenSSL, Qt's translations, the on-screen keyboard; the list and the reason for
each entry are in the spec. Python's own OpenSSL, which the update check's
HTTPS uses, stays.

Only the onefile build installs itself to `%LOCALAPPDATA%\snipux` (below),
and it does so on any launch, `--list-backends` included. Set
`SNIPUX_INSTALL_DIR` to a scratch folder to try a build without that, and
note it leaves a folder holding the installer's `unins000.exe` alone. The
onedir build is safe to run from `dist\snipux\`: its exe cannot start
without the `_internal\` beside it, so it never copies itself over an
install.

That is all the build does — there is no
Add/Remove Programs entry to stamp a version into the way the installer
used to, so the build itself carries no version. The version bump belongs to
[Cutting a release](#cutting-a-release) above, which is also what produces the
tag this exe gets attached to.

What running `snipux.exe` actually does on first launch: installs itself
to a stable location under the user's own `%LocalAppData%\snipux` (so a
later cleanup of the Downloads folder it was likely run from doesn't break
it, and so nothing is unpacked on later starts), starts Snipux from there,
and that copy sets up a Start Menu shortcut, a Startup entry, and the Ctrl+Alt+S
hotkey binding (SNX-95/103) — the same three things `snipux --setup` writes
for a pip/pipx install. `snipux --remove` undoes all of it.

### Building the installer

```powershell
powershell -File packaging\windows\build_installer.ps1
```

Produces `dist\snipux-setup-<version>.exe`, unsigned, from the onedir
build in `dist\snipux\`. It runs `build.ps1` first; pass `-SkipExe` to reuse
a build you have just made. Installing deletes the previous version's
`_internal\` first, so files a newer build no longer ships don't linger,
and an older onefile install is upgraded in place: its single `snipux.exe`
is replaced at the same path. Inno Setup is the
only extra tool (`winget install --id JRSoftware.InnoSetup`), and the
script names that command if it is missing.

Three things about the installer are load-bearing and explained at length
in `packaging/windows/snipux.iss` itself:

- it installs into `%LOCALAPPDATA%\snipux`, which is
  `platform.windows._portable_exe_path()` — anywhere else and the exe
  duplicates itself there on first launch;
- it is per-user, so there is no UAC prompt;
- it creates no shortcuts, because snipux writes its own on first launch
  and a second set would be a second thing to keep in step.

It also silently removes SNX-97's old install if it finds one — a
different AppId and directory that nothing has replaced since SNX-104, so
without this it stays on the machine forever as an orphaned copy and a
stale Add/Remove Programs row.

### Why the installer is shipped unsigned, alongside the portable exe

SNX-97 built an installer; SNX-104 removed it because Smart App Control, on
by default on a meaningful share of clean Windows 11 installs, blocks an
unsigned installer outright — no "Run anyway" the way SmartScreen offers,
just a message that reads as if the file is corrupt. That is still true and
signing is still what fixes it.

What changed is the reasoning, not the fact. SNX-104 removed the installer
because it was the *only* thing some users could not run; the answer to that
is to ship both, which is what the Releases page does now. The portable exe
is not blocked by Smart App Control, so anyone the installer refuses still
has the route they have always had — and everyone else gets an Add/Remove
Programs entry and an uninstaller. (`winget install snipux` needs the
manifests below submitted first; they have not been yet.)

A certificate remains a few hundred a year plus a hardware token (see below)
for a tool with a handful of users, which is the trade that has not changed.

### Publishing to winget

The installer is the winget target, not the portable exe: winget's promise
is `winget install` and `winget uninstall` behaving like any other package,
which needs an Add/Remove Programs entry to remove and a silent switch to
install with. Inno provides both, and winget knows Inno's switches from
`InstallerType: inno`.

After the release exists and the installer is attached to it:

```sh
python packaging/winget/render_manifests.py --version 1.0.1     --installer dist/snipux-setup-1.0.1.exe
```

That writes the three manifests into `dist/winget/<version>/`, with the
installer's SHA256 and the URL it will be downloaded from. Submit them
either with `wingetcreate submit --token <pat> dist/winget/<version>` or as
a pull request to `microsoft/winget-pkgs` adding them under
`manifests/c/CydoEntis/Snipux/<version>/`. Microsoft's validation runs the
installer in a sandbox, so a manifest whose hash or URL is wrong fails there
rather than on a user's machine.

The manifests are generated rather than kept in this repository: each names
the version and one carries the installer's digest, so a checked-in copy is
not a stale document but a manifest pointing at the wrong binary.

### Why the exe isn't signed

`snipux.exe` is shipped unsigned, on purpose, and that decision is
recorded here so it isn't rediscovered — and re-debated — the next time
someone notices SmartScreen complaining about a release.

A certificate that Windows actually trusts (an EV or OV code-signing
certificate from a CA in Microsoft's trusted list) costs a few hundred
dollars a year, recurring, for as long as releases keep going out. Since
2023 the CA/Browser Forum has also required the private key to live on a
hardware token (a physical USB device, or an equivalent cloud HSM) rather
than as an importable file — so it isn't a one-time purchase that then
sits in CI; it's an ongoing subscription plus a physical dongle someone has
to hold and plug in to sign each release, or a paid cloud-HSM signing
service standing in for it. That is a real, continuing cost for a free,
unpaid tool at Snipux's scale, and it buys exactly one thing: SmartScreen
and Smart App Control treat the binary as recognized instead of warning
about or blocking it. Users still get the app either way, just with an
extra click (SmartScreen's More info → Run anyway) or, rarely, a need to
install via pipx instead (Smart App Control) — see the README's Windows
section for what that looks like from the user's side. If Snipux's user
base or distribution model changes enough that the warning itself becomes
the blocker, that's the trigger to revisit this, not a fixed schedule.

## Regenerating the app icon

`snipux/design/logo/` vendors the same `snipux-<size>.png` files onto both
platforms: `setup_desktop.install_icons()` copies them into the Linux
hicolor theme, and `setup_desktop.render_ico()` (via
`packaging/windows/build_icon.py`) packs them into the Windows `.ico`
`build.ps1` above embeds. Fixing a size here fixes both surfaces at once —
there is nothing else to update.

Every size, and the large `snipux.png`, is the Snipux mark -- four lime
corner brackets and the select-tool cursor -- drawn directly at its own
resolution by `snipux/design/logo/generate_icons.py`, not scaled from one
picture. (Until 1.2.5 only 16-32px were drawn this way, SNX-102, and 48px
and up were a downscale of an older, detailed master, so the Start menu
tile and the Linux app grid showed a different logo from the title bar.)

Regenerate them after changing the design (colours, proportions, the
cursor shape) with:

```sh
QT_QPA_PLATFORM=offscreen python snipux/design/logo/generate_icons.py
```

This overwrites every `snipux-<size>.png` and `snipux.png` in place and
nothing else; `build_icon.py` and `install_icons()` both already
pick up whatever sizes are sitting in `snipux/design/logo/`, so no other
step or code change is needed to ship a regenerated icon on either
platform.
