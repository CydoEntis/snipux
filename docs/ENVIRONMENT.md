# Environment

snipux needs **no secrets and no API keys**. Its only network requests are
the daily update check (which Settings can switch off) and, if the user
chooses to update, the download of that release -- both unauthenticated, to a public API.
The second is the daily count (`snipux/usage/`, which Settings can switch
off too): one unauthenticated GET a day to snipux.com naming the version, the
OS, the update channel and how snipux was installed.
The third, once Snipux Pro is switched on (`snipux/pro/switch.py`, off
today) and only for someone who enters a key, is Lemon Squeezy's License
API, which needs no API key either: activating sends the key and the
computer's name, and the key is checked again at most once every 30 days.
There is no `.env`
file and there should not be one. User preferences belong in `config.json`
(see `docs/STORAGE.md`), not in environment variables.

`SNIPUX_PRO_ENFORCE=1` turns Snipux Pro's locks on for trying them before
launch; anything else, or unset, leaves them as the build has them
(docs/design/pro-licensing.md). The test suite unsets it.

## Setting up

```sh
python -m venv .venv
source .venv/bin/activate          # .venv\Scripts\activate on Windows
python -m pip install -r requirements.txt
python -m snipux                   # run it
```

Or, with no venv at all (this is what Tugboat does):

```sh
uv run --no-project --with-requirements requirements.txt python -m pytest -q
```

From a checkout, snipux records and exports with an `ffmpeg` on `PATH` if
there is one, and without one if not. The Windows downloads and the
AppImage carry their own (`packaging/fetch_ffmpeg.py`, found by
`snipux.ffmpeg.find_binary()` ahead of `PATH`); building them downloads that
pinned build, which is the one network fetch a build makes besides pip and
appimagetool.

Linux CI also needs Qt's system libraries: `libegl1 libgl1
libxkbcommon-x11-0 libdbus-1-3 libpulse0 libgstreamer1.0-0
libgstreamer-plugins-base1.0-0 libva2 libva-drm2` (see `.github/workflows/ci.yml`).

## Variables snipux reads

Read at the edges only -- `capture`, `setup_desktop`, `platform/` --
never scattered through views.

| Variable            | Read by              | Used for                                   |
| ------------------- | -------------------- | ------------------------------------------ |
| `XDG_SESSION_TYPE`  | capture, setup, linux | Wayland vs X11 (never assumed)            |
| `WAYLAND_DISPLAY`, `DISPLAY` | setup_desktop | backing up the session guess            |
| `XDG_CONFIG_HOME`   | setup_desktop        | config folder, autostart entry             |
| `XDG_DATA_HOME`     | setup_desktop        | desktop entry, icons                       |
| `APPDATA`           | platform/windows     | Start Menu and Startup shortcuts           |
| `LOCALAPPDATA`      | platform/windows     | where the exe relocates itself, the `.ico` |

A missing variable falls back to the platform's documented default; it is
never an error.

## Variables for development and tests

| Variable                  | Why                                                        |
| ------------------------- | ---------------------------------------------------------- |
| `QT_QPA_PLATFORM=offscreen` | run with no display. `tests/conftest.py` sets it by default. |
| `QT_SCALE_FACTOR=1.5`     | the second required test run -- catches coordinate-space bugs |
| `SNIPUX_REDUCED_MOTION=1` | no animation: menus, the tool drawer, the gliding highlights and every fade appear and go at once. Read once at start in `rail/motion.py` |
| `SNIPUX_UI=qt`            | Qt's own look instead of Entis, to compare the two or where something looks wrong |
| `SNIPUX_TRIAL=1`          | run a checkout beside an installed Snipux and leave that alone: settings in a folder of its own, a socket of its own, no Start Menu or startup entries, no daily update check and no count (`snipux/trial.py`). `tools\try.cmd` sets it. On Linux it does not keep a shortcut changed in Settings from being written to the desktop |
| `SNIPUX_DEMO=1`           | demo mode for marketing shots: Settings' footer shows no version number. `tools/marketing/shoot.py` sets it |
| `SNIPUX_INSTALL_DIR`      | where the portable Windows exe installs itself, instead of `%LOCALAPPDATA%\snipux`. For trying a build's first run without touching the install the machine really has; read in `platform/windows/`'s `_portable_exe_path()` and nowhere else |
| `QT_QPA_FONTDIR`          | `conftest.py` points it at `C:\Windows\Fonts` on Windows, where the offscreen plugin otherwise finds no fonts at all |

## Tests and the real machine

- Tests pass explicit, deterministic configuration: `config_dir=tmp_path`,
  a faked `platform.current`, faked backends.
- A test never reads the developer's real config, captures their real
  screen, uses the real clipboard, or runs real OCR, a real recorder or a
  real `ffmpeg`.
- The suite must pass headless on Ubuntu and on Windows. A local green run
  proves one platform only.

## Secrets

The only credential this project ever touches is a PyPI token, and only
when publishing (`docs/releasing.md`). It lives in the shell that runs
`twine`, as `TWINE_PASSWORD`, and never in a file in this repository. The
same goes for any GitHub token Tugboat or `gh` uses.

Screenshots and screen recordings can contain anything that was on screen.
Treat ones made while testing like secrets: don't commit them, don't attach
them to public issues without looking first.
