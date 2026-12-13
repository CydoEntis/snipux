# Builds a standalone snipux.exe (SNX-96) that runs on a machine with no
# Python installed. Run from a checkout with Python 3.10+ and pip on PATH:
#
#   powershell -File packaging\windows\build.ps1
#
# Produces two builds of the same app from snipux.spec:
#
#   dist\snipux.exe           the portable download, one self-unpacking file
#   dist\snipux\snipux.exe    onedir, its libraries in dist\snipux\_internal\
#
# build_installer.ps1 beside this wraps the onedir tree in
# snipux-setup-<version>.exe -- installed, nothing has to be unpacked into
# %TEMP% before every launch (snipux.spec says what that costs) -- and the
# release ships the portable exe beside it, because Smart App Control blocks an unsigned installer
# outright on a meaningful share of clean Windows 11 installs and the
# portable exe is what those machines can still run (docs/releasing.md).
# The exe installs itself --
# Start Menu/Startup shortcut, hotkey, a stable install location -- the
# first time it runs (SNX-95/103), which is what let the installer go
# without losing what it was for. That install is the onedir build too:
# the portable exe carries the onedir exe inside it and lays the same
# tree down itself (snipux/platform/windows_portable). Every path below is resolved relative to
# this script, not the caller's working directory, so it can be run from
# anywhere.

$ErrorActionPreference = "Stop"

# $ErrorActionPreference governs PowerShell's own errors; it does nothing
# about a *native* executable that exits non-zero. python and pyinstaller
# are both native here, so without this every step below could fail and
# the script would still run on to print "Built ...". It did exactly that:
# a PyInstaller run that died with "PermissionError: Access is denied" on
# dist\snipux.exe (the previous build was still running and holding the
# file) reported success and left the stale exe in place, which is a
# uniquely bad way to fail -- the next thing anyone does is run the binary
# they were just told was rebuilt.
function Invoke-Checked {
    param([string]$What, [scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$What failed with exit code $LASTEXITCODE"
    }
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    # The runtime dependencies (PySide6, jeepney) first, exactly what running
    # or testing snipux needs, then PyInstaller itself via pyproject.toml's
    # `build-windows` extra -- deliberately not in requirements.txt, so
    # `pip install -r requirements.txt` (what the test suite installs from)
    # never pulls in a build-only tool it has no use for.
    Invoke-Checked "pip install -r requirements.txt" {
        python -m pip install --quiet -r requirements.txt
    }
    Invoke-Checked "pip install .[build-windows]" {
        python -m pip install --quiet ".[build-windows]"
    }

    # The Start Menu/Startup-shortcut icon (setup_desktop.render_ico(),
    # SNX-92) built once here from the same vendored PNGs `install_icons()`
    # uses on Linux, so the .exe Explorer shows one instead of a generic
    # icon -- snipux.spec picks this up if present and falls back to none
    # if this step is skipped, fails, or finds nothing to build from.
    Invoke-Checked "build_icon.py" {
        python packaging/windows/build_icon.py
    }

    # The LGPL ffmpeg both exes carry (snipux.spec), pinned and checked
    # against its SHA-256 by the script. The 170 MB archive stays in build\
    # so a second build here does not download it again.
    Invoke-Checked "fetch_ffmpeg.py" {
        python packaging/fetch_ffmpeg.py win64 build/ffmpeg
    }

    # The exe cannot be overwritten while a previous build of it is
    # running -- a resident tray app holds its own image open -- and that
    # is the single most likely way this step fails, so say so rather than
    # leaving the caller with a raw PermissionError.
    $ExePath = Join-Path $RepoRoot 'dist\snipux.exe'
    $OnedirExePath = Join-Path $RepoRoot 'dist\snipux\snipux.exe'
    $Running = Get-Process -Name snipux -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $ExePath -or $_.Path -eq $OnedirExePath }
    if ($Running) {
        throw ("$($Running[0].Path) is running (pid $($Running.Id -join ', ')) and cannot " +
               "be overwritten. Close Snipux from its tray icon, or stop it " +
               "with: Stop-Process -Name snipux")
    }

    # `python -m PyInstaller`, never the `pyinstaller.exe` console-script
    # shim pip drops in Scripts\. That shim is a freshly written, unsigned
    # executable, which is precisely what Smart App Control refuses to run
    # -- "An Application Control policy has blocked this file", the same
    # wall SNX-104 hit with the Inno Setup installer. `python.exe` is
    # already trusted, so reaching PyInstaller through it as a module
    # sidesteps the block entirely: the identical reasoning the README
    # gives for preferring pipx over the standalone exe on a Smart App
    # Control machine, applied to the build step itself.
    # Separate work directories, so neither build reuses or clobbers the
    # other's cached intermediate files -- both name their exe snipux.exe.
    Invoke-Checked "pyinstaller (onefile)" {
        python -m PyInstaller packaging/windows/snipux.spec --noconfirm `
            --workpath build/pyinstaller-onefile
    }
    Invoke-Checked "pyinstaller (onedir)" {
        python -m PyInstaller packaging/windows/snipux.spec --noconfirm `
            --workpath build/pyinstaller-onedir -- --onedir
    }

    Write-Host "Built $ExePath"
    Write-Host "Built $OnedirExePath"
}
finally {
    Pop-Location
}
