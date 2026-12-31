# Snipux drawn with Entis

Snipux is a Python and Qt app. Entis is a React library. This is how the two meet.

## The idea

Every window keeps its Qt widgets. They hold the window's state, and they decide what a click does. They are no longer looked at. A web view (`Skin`) lies over the whole window and draws the same thing with Entis.

```
widgets ──describe──▶ nodes (JSON) ──▶ React draws them with Entis
   ▲                                          │
   └────── click(), setText(), … ◀── act(node, name, value)
```

What this buys:

- Every feature keeps the code, and the tests, it already had.
- A window can move to Entis on its own, on its own day.
- Where the web view cannot run, the Qt window under it is still a working window. `SNIPUX_UI=qt` asks for it.

## The Python side, `snipux/webui/`

| File | What it does |
| --- | --- |
| `dressing.py` | `dress(window, scene)`: lay the page over a window. Called by whoever opens it, never by the window itself |
| `skin.py` | The web view: sends the window when it changed, does what the page asks, cuts holes |
| `pages.py` | The page itself. Chromium starts in Snipux with the first window, never before. Nothing in it can reach the network |
| `remembered.py` | What the bars looked like last time |
| `mirror/walking.py` | Widgets into nodes, and finding the widget a node came from |
| `mirror/drawing.py` | `@draws("package.module.Class")` describes a widget, `@answers("press", …)` does what was asked of it |
| `mirror/<slice>.py` | The describers of one part of the app |

A widget nobody described is told by its layout. With no layout, it is sent as a picture of itself. So a window works from the first day, and gets better as its parts are described.

**What the page cannot draw.** The picture being edited, a playing video, the frozen screen. Those stay Qt widgets and are seen through a hole: `mirror.hole(widget)`. The page tells which of its own layers lie over a hole, such as an open menu, and those are kept.

**When the page draws all of it.** `mirror.cover()` in the describer of a window says so: every widget in it is masked away, from before the window is first shown. The recents need it, because their window is see-through. If the page never starts, the widgets come back.

**When it is sent.** The window repaints or lays itself out again whenever anything in it changes. That is the signal. It is read at most every 40 ms and only sent if it differs.

**What changes many times a second.** A playhead and the time beside it are told apart from the scene: `mirror.live(widget, position=…)` in the describer, `useLive(node.id, "position")` in the component. While a video plays the scene is not sent again at all.

## The React side, `ui/`

Its source is kept in a private repository, because Entis is not open source. The public one has the page built from it, which is all Snipux needs to run.

| Folder | What is in it |
| --- | --- |
| `src/components/entis` | Entis, installed with its own command. Not edited by hand |
| `src/bridge` | The link to Python, the node types |
| `src/draw` | One component per `kind` of node every window uses |
| `src/windows/<window>` | What only one window has |
| `src/theme` | Snipux's colours on Entis' names, and the accent as it changes |

`npm run build` writes one file, `snipux/webui/page/index.html`. It is committed, so nobody needs Node to run Snipux.

## Adding a widget

1. Describe it in the `mirror/` file of its slice: `@draws("editor.sidebar.Thumbs")`, returning `kind` and what is needed to draw it.
2. Say what the page may ask of it with `@answers`. Call the widget as a user would: `click()`, not the controller.
3. Draw the kind in `ui/src/windows/<window>` with Entis components, and add it to `draws({…})`.
4. If Entis has no such component, it is built in Entis first and installed here.

## A window with a picture in it

The editor is the example: `mirror/editor.py`, `mirror/review.py`, `mirror/tools.py` and `ui/src/windows/editor/`.

- `mirror.canvas(widget, over)` lets `widget` paint itself and have its own mouse. Whatever lies `over` it is drawn by the page, in the place Qt gave it. The Qt widgets stay there, unhidden, with nothing of them painted.
- The page reports what of it lies over the picture (`useFloating`): everything marked `data-floats`, an open menu, an open dialog. The mouse is the page's there and the picture's everywhere else.
- `dress(…, window_has_the_keys=True)` keeps the keyboard with the window, so a letter picks a tool. A text field of the page borrows it while it is written in, and a menu of the page while it is open (`useTyping`).
- A press on the picture never reaches the page, so the skin tells it (`pressed`), and an open menu closes.
- `mirror.known(thing)` names a part that is told inside another node, or a menu's action, so the page can press it.
- The title bar and the footer take their heights from Qt (`barHeight`, `footerHeight`), so the picture lines up.

The video editor is the second one: `mirror/player.py`, `mirror/timeline.py`, `mirror/drawingbar.py` and `ui/src/windows/player/`. Its timeline is Entis' `trim-timeline`. The page says what was taken and to which second it was dragged, once per frame at most. The Qt rail under it snaps, clamps and saves, and what comes back is where the clip is.

## A question

`winchrome/asking.py` has `question`, `warning` and `information`, called like QMessageBox's own and answered with the same buttons. They wait for the answer the same way. The box is a small window dressed as the scene `ask`; the page measures itself and asks for its height (`fit`). Without Entis it is Qt's box. A test patches QMessageBox as ever: `tests/conftest.py` keeps the page out of it.

## Before a long wait

The page is another process. If this thread is about to be busy for seconds, `webui.let_it_draw(window)` gives it a turn first, or the window stays as it was.

## What floats over the desktop

Bars, menus, cards and the capture overlay's tools are not dressed. Whoever puts one up calls `paint_with_entis(widget)`.

One page that is never on a screen, the studio, draws all of them, in a process of its own: the helper. Each widget has a child over it that paints its part of the page's picture and hands the mouse to the page. The widget keeps its window, size, flags, keys and state, so what kept a bar out of a recording still does.

| File | What it does |
| --- | --- |
| `studio/studio.py` | Snipux's side: sends every part that is on show, hands out what was drawn, decides how long the helper stays |
| `studio/starting.py` | Starts the helper and talks to it |
| `studio/helper.py`, `studio/view.py` | The helper's side: the page, and the picture taken of it |
| `studio/wire.py`, `studio/mouse.py` | What goes between the two: JSON, and pictures as they are in memory |
| `remembered.py` | The picture a bar had last time, kept on disk |
| `atlas.py` | Where on the page each part is |
| `painted.py` | The child over a widget, which paints its part |
| `pointing.py` | The mouse, from the widget to the page |
| `tips.py` | The widgets' own tooltips |
| `mirror/floating.py`, `mirror/controls.py` | The describers |

A menu comes in by `rail/motion.py`, which moves the widget's picture and not the page. The page needs a moment for its first picture of a menu, so `painted.py` starts the movement again when that picture arrives (`comes_in`): until then there was nothing to see.

- The page colours a corner of itself with the number of the scene it shows, once it is as large as that scene: one that has just grown is drawn once with only its old size filled in. A picture is only cut up by the places of that scene.
- `mirror.keep(widget)` leaves a widget as Qt paints it, such as the shade square of the colour picker.
- A press on a part's bare ground goes to the widget itself where its node has a `grip`, so a rail is still dragged by Qt.
- After the helper died, or 2.5 s without a picture (600 ms where it is running), the widgets look as Qt has them.

**Nothing of Chromium runs until it is wanted, and it goes again.** Qt cannot unload it from a process it was started in, so what draws the bars is another process.

1. A shortcut freezes the screen as it always did. Nothing on that path waits for the helper, and it is started only after the first frame.
2. The bars are there one frame later, as the pictures they had last time (`remembered.py`, in `bar-pictures/` beside the settings). They are found by what the bar says, its size, the colours, the language and the version of the page.
3. Until the helper has drawn a bar, a press on its picture goes to the Qt control under it. Nobody has to wait to use it.
4. Five minutes after the last bar went, the helper is let go of, with all its memory. It also ends by itself when Snipux does.

After an install or an update there are no pictures yet, so that one time the helper is started after Snipux is. `paint_with_entis(…, looks_the_same=True)` is for a bar that says the same from one use to the next. Never for one with something of the user's in it, because the picture is kept.

A window has its page in Snipux itself, because the page is part of the window. It is closed with the window (`undress`), but Chromium stays loaded after the first one: see [feasibility.md](feasibility.md).

**One page is kept ready.** Once a window has drawn, an empty page is loaded for the next one (`webui/pages.py`), and let go of after 15 minutes without use. Before the first window there is none, so a Snipux that only waits holds nothing of Chromium.

**A window is seen once its page has drawn.** `app.windows.present` shows it with no opacity until then (`Skin.drawn`), because a page draws nothing for a window that is not up. The editor's own settings are no window at all: `editor/settings.py` holds the Editor page of Settings, never shown, and the page slides it in as a drawer.

**What takes long runs beside the window.** An export without ffmpeg is a process of its own (`player/export/apart/`) that says how far it is in lines of JSON. The film strip and the waveform are read by ffmpeg in processes of their own (`player/ffmpegfilm.py`, `player/tracks/waveforms.py`), started and listened to on a thread (`player/reading.py`): starting a program alone holds a window up for up to a tenth of a second on Windows. Only once the first picture is up (`Probes`), and all of the strip arrives at once. Whatever works at full power is started with `platform.current.give_way`.

**Why the overlay is not a page.** A web view in a window has Qt send the whole window through the graphics card at every change. Measured on X11, in milliseconds:

| Overlay | First frame | Mouse move, median | Mouse move, 95th percentile |
| --- | --- | --- | --- |
| 1600×1000, Qt | 32 to 73 | 1.7 to 2.1 | 2.5 to 3.9 |
| 1600×1000, page over it | 77 to 156 | 6.3 | 7.5 |
| 1600×1000, painted parts | 33 to 75 | 1.7 to 2.2 | 2.8 to 3.4 |
| 2560×1440, Qt | 38 to 94 | 1.6 to 3.3 | 2.5 to 11 |
| 2560×1440, page over it | 124 to 178 | 11.7 | 17.3 |
| 2560×1440, painted parts | 38 to 121 | 1.7 to 2.5 | 2.5 to 5.9 |

## A window of many pictures

The recents are the example: `mirror/recents.py`, `mirror/recentscards.py`, `mirror/recentslooking.py` and `ui/src/windows/recents/`.

- `mirror.pictures.add_for(key, read)` sends a picture once for its key, and only asks for it when it is wanted. The describer names those near what is in view.
- The page scrolls by itself and tells where it came to, a few times a second. What Qt then repeats is not followed: it is a moment behind.
- Only Qt can drag a file to another program. The page asks for it with `drag` once a card is pulled.
