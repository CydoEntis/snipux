#!/usr/bin/env bash
# Installs or updates Snipux on Linux for the current user, from one line:
#
#   curl -fsSL https://raw.githubusercontent.com/CydoEntis/snipux/main/packaging/install.sh | bash
#
# Downloads the newest release's AppImage, puts it somewhere it will stay, and
# runs `--setup` for the app menu entry, autostart and the shortcut. No sudo,
# no Python, and the AppImage updates itself from then on.

# Platform check first: a failed step further down must not be what a
# non-Linux user sees.
if [ "$(uname -s)" != "Linux" ]; then
    echo "error: this installer is for Linux (found: $(uname -s))" >&2
    exit 1
fi

set -euo pipefail

releases="https://api.github.com/repos/CydoEntis/snipux/releases/latest"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/snipux"
appimage="$data_dir/Snipux.AppImage"
launcher="$HOME/.local/bin/snipux"

fail() {
    echo "error: $1" >&2
    exit 1
}

check_machine() {
    [ "$(uname -m)" = "x86_64" ] || fail "Snipux is only built for x86_64."
    command -v curl >/dev/null 2>&1 || fail "curl is not installed."
    # An AppImage mounts itself with FUSE 2, which newer systems leave out.
    # Named here because the AppImage's own error does not name the package.
    # Not `grep -q`: it stops reading at the first match, ldconfig dies writing
    # the rest, and pipefail reports that as no match.
    if ! { ldconfig -p 2>/dev/null || /sbin/ldconfig -p; } | grep 'libfuse\.so\.2' >/dev/null; then
        fail "FUSE 2 is not installed. Install it, then run this again:
  Ubuntu 24.04+:  sudo apt install libfuse2t64
  Ubuntu 22.04:   sudo apt install libfuse2
  Arch, Omarchy:  sudo pacman -S fuse2
  Fedora:         sudo dnf install fuse-libs"
    fi
}

download() {
    local url
    url="$(curl -fsSL "$releases" \
        | grep -o '"browser_download_url": *"[^"]*x86_64\.AppImage"' \
        | cut -d'"' -f4)" || fail "could not find the newest release on GitHub."
    echo "Downloading ${url##*/}..."
    mkdir -p "$data_dir"
    # Beside it, then moved over: writing into an AppImage that is running
    # would change the program under its own feet.
    curl -fL --progress-bar -o "$appimage.new" "$url"
    chmod +x "$appimage.new"
    mv -f "$appimage.new" "$appimage"
}

replace_older_install() {
    # What this script used to make: a Python environment and a launcher.
    rm -rf "$data_dir/venv"
    mkdir -p "$(dirname "$launcher")"
    # Removed first: writing through a link would overwrite what it points at.
    rm -f "$launcher"
    ln -s "$appimage" "$launcher"
}

start() {
    if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
        echo "No graphical session here: Snipux will start at your next login."
        return
    fi
    setsid -f "$appimage" >/dev/null 2>&1 </dev/null
}

check_machine
download
# Whatever is running is the old one, and would answer the shortcut.
"$appimage" --quit >/dev/null 2>&1 || true
replace_older_install
"$appimage" --setup
start

echo "Done. Press Ctrl+Alt+S to take a snip."
echo "Installed Snipux with pip, pipx or uv before? Uninstall that copy too."
