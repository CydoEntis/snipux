# Snipux for AI tools (MCP)

`snipux mcp` is a [Model Context Protocol](https://modelcontextprotocol.io)
server. Add it to an AI tool that speaks MCP -- Claude Code, Claude Desktop,
Cursor and many others -- and that tool can take screenshots of your screen,
ask you to snip something to show it, record the screen and trim what it
recorded, read the text on it, annotate and beautify pictures, and copy them
for you, the same way Snipux does when you use it yourself.

Nothing is switched on by installing Snipux. An AI tool can do this only after
you add `snipux mcp` to its settings, and only while that tool is running it.

The quickest way is Settings → AI tools: its Connect button adds Snipux to
Claude Code (through `claude mcp add --scope user`), Claude Desktop or Cursor
(their JSON file, keeping the old one as `.bak` and never touching one that is
not valid JSON), with the command for the copy of Snipux you are running.
The rest of this section is the same by hand.

## Adding it

The command is `snipux mcp`, with the full path to Snipux where the AI tool
does not look in your `PATH`:

| Installed with              | Command                                   |
| --------------------------- | ----------------------------------------- |
| Windows installer or exe    | `%LOCALAPPDATA%\snipux\snipux.exe mcp`    |
| `install.sh` (AppImage)     | `~/.local/bin/snipux mcp`                 |
| `.deb`                      | `/usr/bin/snipux mcp`                     |
| An AppImage you downloaded  | `/path/to/Snipux-<version>-x86_64.AppImage mcp` |
| A source checkout           | `python -m snipux mcp`, with the checkout on `PYTHONPATH` |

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
| `ask_user_to_snip` | "Show me": Snipux's snipping overlay comes up on your screen, with the AI's short `prompt` ("Show me the error") across the top. What you snip is shown to the AI and saved where your snips go; closing the overlay tells it you cancelled. It waits up to 3 minutes |
| `beautify_image` | A picture on a background: `background`, `padding`, `corner_radius`, `shadow`. Anything left out is as you last set it in the editor |
| `annotate_image` | Marks drawn on a picture by the editor's own renderer: arrow, line, rectangle, ellipse, text, callout, highlight, blur, pixelate, redact, spotlight and numbered steps |
| `read_text` | The text in a picture or on the screen, through the same text recognition as Hide sensitive. Optionally where each line is |
| `start_recording` / `stop_recording` | Record the desktop, a screen, a region or a window, with or without sound (`off`, `mic`, `system`, `both`, as this computer allows). One at a time; stop replies with the file |
| `record_screen` | Record for a number of seconds, up to 300, then reply with the file |
| `trim_recording` | Keep a recording from `start` to `end`, in seconds |
| `cut_silence` | The recording editor's Cut silence: every pause over 1.5 seconds cut, a quarter of a second kept either side. Needs a recording with sound |
| `export_recording` | A recording as `mp4`, `webm`, `gif` or `m4a` (the sound alone), optionally from `start` to `end` |
| `copy_to_clipboard` | A picture or recording on your clipboard, as Snipux's own Copy puts it: a picture as the picture, a recording as the file |
| `open_in_editor` | Show you a picture or recording in Snipux's editor: sent to the Snipux in your tray, or, when it is not running, Snipux is started with the file, as `snipux FILE` would |

Every file these tools write -- screenshots, snips you took for the AI,
beautified and annotated pictures, recordings and what was cut from them -- goes
on Snipux's Recent list, as one you save does, so it is in the editor's file
list and the recents next time you look.

The three recording tools are the recording editor's own trim, Cut silence and
Export, run without a window. Each writes a new file beside the recording
("take (trimmed).mp4") and never changes the recording itself, then replies
with its path, length and size. Where snipux has ffmpeg (its Windows
downloads and the AppImage carry one) they use it, as the
editor does; without it an MP4 and a GIF are still written, with what Qt can
encode, while an M4A, or a WebM that has to be encoded, says it needs ffmpeg.
A trimmed WebM is written as an MP4 then, and the reply says so.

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
- The server is a process of its own. It is not the Snipux in your tray, and
  most tools do not need it to be running. Three talk to it, over the socket
  `snipux FILE` uses: `open_in_editor` hands it a file to show you,
  `ask_user_to_snip` asks it for a snip, and `copy_to_clipboard` asks it to
  copy a file. When it is not running, Snipux is started for them, and stays
  running as yours. The server itself never opens a window.
- `ask_user_to_snip` shows you a snip like any other, and the AI's words
  across the top say who is asking. Nothing reaches the AI unless you take the
  snip: Esc, or the close button, tells it you cancelled.

## How it works

`snipux mcp` speaks JSON-RPC 2.0 on standard input and output, one message per
line (MCP's stdio transport), protocol version `2025-06-18` (and the two
before it). Standard output carries nothing else: anything Snipux or a program
it starts would print goes to standard error instead. It answers `initialize`,
`ping`, `tools/list` and `tools/call`, one tool call at a time, and stops when
the AI tool closes its input -- finishing a recording that is still going
first. The code is in `snipux/mcp/`.

### Show me

`ask_user_to_snip` is the one tool that waits on you. The server cannot put the
overlay up itself -- it has no window, and the overlay is the Snipux in your
tray's -- so it asks that one, over its socket, and keeps the line open:

1. The server sends the ask request (`A`, then the prompt in UTF-8).
2. The resident acks it at once (`K`), and opens the overlay as a snip
   shortcut would: one grab of the desktop, selection on that frozen frame.
   The prompt has the hints' place along the top.
3. When the snip is over the resident answers on the same line: `F` and the
   path of the picture, `N` if you closed it without one, or `E` and why it
   could not be taken (a recording is running, the screen could not be
   grabbed), each ended by a NUL. A snip you only copied is saved for the
   purpose, where your snips go. Then the server hangs up.

A Snipux from before the ask hangs up without the ack, and the reply says to
update it. With no Snipux running, the server starts one and asks again once
it answers, up to 20 seconds later. After 3 minutes without an answer the
server gives up; the overlay stays up for you to finish or close.

### The clipboard

`copy_to_clipboard` is done by the Snipux in your tray, never by the server.
On Linux the clipboard is served by the program that put something there: on
X11 a copy the server made would be gone as soon as the AI tool stopped it, and
on Wayland a program with no window may not set the clipboard at all. The
resident stays running, copies a file the way its recents do, and lists it with
its other copies. On Wayland it also hands the copy to `wl-copy` where that is
installed, as every copy it makes is: without `wl-copy`, a desktop may refuse a
copy made while no Snipux window has the keyboard. On Windows the clipboard
keeps what was copied after its program ends, so this is only for the list.

### With no screen

An AI app run over SSH, or anywhere else with no desktop, starts `snipux mcp`
where Qt finds no screen to open, and Qt ends the whole process before it can
answer. On Linux that is a session with neither `DISPLAY` nor
`WAYLAND_DISPLAY`. There Snipux starts Qt offscreen instead, still lists every
tool, and the ones that look at the screen -- screenshots, recording, listing
screens and windows, and reading text off the screen -- reply that there is no
screen here. Annotating, beautifying, reading a file's text, trimming and
exporting go on working. A `QT_QPA_PLATFORM` set by hand is taken at its word.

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
The ask and copy requests over a named pipe, and the recording tools' exports
there, have not been tried either.
