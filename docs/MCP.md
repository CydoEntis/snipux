# Snipux for AI tools (MCP)

`snipux mcp` is a [Model Context Protocol](https://modelcontextprotocol.io)
server. Add it to an AI tool that speaks MCP -- Claude Code, Claude Desktop,
Cursor and many others -- and that tool can take screenshots of your screen,
record it, read the text on it, and annotate and beautify pictures, the same
way Snipux does when you use it yourself.

Nothing is switched on by installing Snipux. An AI tool can do this only after
you add `snipux mcp` to its settings, and only while that tool is running it.

## Adding it

The command is `snipux mcp`, with the full path to Snipux where the AI tool
does not look in your `PATH`:

| Installed with              | Command                                   |
| --------------------------- | ----------------------------------------- |
| Windows installer or exe    | `%LOCALAPPDATA%\snipux\snipux.exe mcp`    |
| `install.sh` (AppImage)     | `~/.local/bin/snipux mcp`                 |
| `.deb`                      | `/usr/bin/snipux mcp`                     |
| An AppImage you downloaded  | `/path/to/Snipux-<version>-x86_64.AppImage mcp` |
| A source checkout           | `python -m snipux mcp`, run in the checkout |

Write the path out in full: an AI tool does not expand `~` or `%LOCALAPPDATA%`.
On Windows that is `C:\Users\<you>\AppData\Local\snipux\snipux.exe`.

### Claude Code

```sh
claude mcp add snipux -- snipux mcp
```

or, with the full path:

```sh
claude mcp add snipux -- /home/you/.local/bin/snipux mcp
```

### Claude Desktop, Cursor, and others

Most tools read a JSON file with an `mcpServers` section. Claude Desktop's is
*Settings → Developer → Edit Config*; Cursor's is `~/.cursor/mcp.json`.

```json
{
  "mcpServers": {
    "snipux": {
      "command": "/home/you/.local/bin/snipux",
      "args": ["mcp"]
    }
  }
}
```

On Windows:

```json
{
  "mcpServers": {
    "snipux": {
      "command": "C:\\Users\\you\\AppData\\Local\\snipux\\snipux.exe",
      "args": ["mcp"]
    }
  }
}
```

Restart the AI tool after changing its settings, and Snipux's tools appear in
its list.

## What it can do

Every position on the screen is in **logical pixels, in virtual-desktop
coordinates**: the space `list_screens` describes, where a 4K screen at 200%
is 1920 wide. Every position in a picture is in **that picture's own pixels**,
counted from its top-left corner. A screenshot of a screen at 200% is twice as
wide in pixels as it is on the desktop, and its reply says both.

| Tool | What it does |
| ---- | ------------ |
| `list_screens` | Each screen's index, name, place on the desktop and scale |
| `list_windows` | The windows on screen, by title and place. Windows, X11 and Hyprland; most Wayland desktops do not allow it, and it says so |
| `take_screenshot` | The whole desktop, or one `screen`, `region` or `window` (by part of its title). Optional `beautify`, `save_path` and `max_width`. Saved where Snipux saves snips unless told where, and shown to the AI |
| `beautify_image` | A picture on a background: `background`, `padding`, `corner_radius`, `shadow`. Anything left out is as you last set it in the editor |
| `annotate_image` | Marks drawn on a picture by the editor's own renderer: arrow, line, rectangle, ellipse, text, callout, highlight, blur, pixelate, redact, spotlight and numbered steps |
| `read_text` | The text in a picture or on the screen, through the same text recognition as Hide sensitive. Optionally where each line is |
| `start_recording` / `stop_recording` | Record the desktop, a screen, a region or a window, with or without sound (`off`, `mic`, `system`, `both`, as this computer allows). One at a time; stop replies with the file |
| `record_screen` | Record for a number of seconds, up to 300, then reply with the file |
| `open_in_editor` | Show you a picture or recording in Snipux's editor: sent to the Snipux in your tray, or, when it is not running, Snipux is started with the file, as `snipux FILE` would |

Every file these tools write -- screenshots, beautified and annotated pictures,
recordings -- goes on Snipux's Recent list, as one you save does, so it is in
the editor's file list and the recents next time you look.

A screenshot is taken the way Snipux always takes one: the whole desktop in
one grab, then cut to what was asked for. On Wayland that grab goes through
the same route the app uses, so a desktop that asks you before every
screenshot asks here too. Recordings use the recorder and the frame rate,
cursor and microphone set in Snipux's Settings, and go where your recordings
go.

Each tool replies with a sentence the AI can act on when something cannot be
done -- no text recognition installed, a window that is not there, sound this
computer cannot record -- rather than an error code.

## Privacy

- The AI sees what is on your screen when it asks for a screenshot. Add
  `snipux mcp` only to a tool you trust with that.
- Every screenshot, recording and text reading is noted on the server's
  standard error, which AI tools keep in their logs (Claude Code shows it
  with `claude --debug`). There is no pop-up: one would be in the next
  screenshot, or in the recording it announced.
- Files are written where Snipux writes them, or where the AI was told to
  write them. Nothing is sent anywhere by Snipux; what the AI tool does with a
  reply is up to it.
- The server is a process of its own. It is not the Snipux in your tray and
  does not need it to be running. It talks to it for one thing only:
  `open_in_editor` hands it a file to show you, the way `snipux FILE` does, and
  starts it with the file when it is not running. The server itself never
  opens a window.

## How it works

`snipux mcp` speaks JSON-RPC 2.0 on standard input and output, one message per
line (MCP's stdio transport), protocol version `2025-06-18` (and the two
before it). Standard output carries nothing else: anything Snipux or a program
it starts would print goes to standard error instead. It answers `initialize`,
`ping`, `tools/list` and `tools/call`, one tool call at a time, and stops when
the AI tool closes its input -- finishing a recording that is still going
first. The code is in `snipux/mcp/`.

### Windows

The installed `snipux.exe` is a windowed program, so that the tray app never
opens a console. When an AI tool starts it with pipes for its input and
output, Python may still start with no `sys.stdin` and `sys.stdout`; Snipux
then opens them from the handles the tool passed
(`snipux/platform/windows/stdio.py`). It never joins a console the way other
commands do, which would send its replies to a terminal instead of the AI
tool.

**Not yet tried on a real Windows machine.** The tests run this against fakes;
whether a windowed build handed pipes by Claude Desktop or Claude Code comes up
with working streams is the thing to watch the first time it is used there.
