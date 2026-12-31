"""Design-system loader: icons, fonts and token-backed colour resolution.

`design/tokens.py` and `design/icons/*.svg` are vendored data; nothing in
the app actually loads them until this module. Three entry points, per
docs/design/overlay-redesign.md:

- `icon(name, color)` — recolours one of the 24x24 `currentColor` SVGs and
  returns a QIcon.
- `color(token_name)` — resolves a `tokens.Color` attribute to a QColor with
  its alpha applied, so callers never juggle a hex string and a separate
  alpha constant themselves.
- `font_families()` — registers the bundled IBM Plex fonts if present,
  degrading to a system sans/mono family otherwise. The font files are not
  part of this handoff and must never be fetched at build time (see the
  ticket), so a missing `design/fonts/` directory is a normal, silent case,
  not an error.

Widget code should import from here rather than re-typing any hex, metric or
font name from the design — `tokens.py` is the single source of truth, and
this module is the only thing that resolves it into Qt objects.

`PACKAGE_DIR` (SNX-96) is the other thing this module owns: the `snipux/`
package directory every runtime asset — this module's own icons/fonts,
app's tray/window logo, setup_desktop's `.desktop` template and
Start-Menu icon — hangs off of. `Path(__file__).resolve().parent` (this
file lives at `snipux/design/__init__.py`, so `.parent.parent` is
`snipux/`) is correct for a source checkout and for a plain `pip install`,
where those assets sit on disk beside the code that reads them, exactly
where `pyproject.toml`'s package-data declaration puts them. It is *not*
correct inside a PyInstaller bundle: PyInstaller freezes pure-Python
modules into an archive rather than extracting them as files, so `__file__`
there names a path nothing can actually open — `sys._MEIPASS` is
PyInstaller's own answer to "where did you put the data files", and
`packaging/windows/snipux.spec` adds `snipux/design` and
`snipux/snipux.desktop` there at the same `snipux/...`-relative layout the
source tree already uses, so both cases resolve to the same relative paths.
Computing this once, here, rather than separately in each of the three
modules that need it, is what keeps the bundle-vs-checkout distinction in
one place instead of three that could drift.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, QRectF, Qt
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import tokens


def _resolve_package_dir() -> Path:
    """The on-disk `snipux/` package directory, or its PyInstaller-bundle
    equivalent -- see the module docstring for why these two cases differ
    and why this is the one place that difference is resolved.
    """
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root is not None:
        return Path(bundle_root) / "snipux"
    return Path(__file__).resolve().parent.parent


PACKAGE_DIR = _resolve_package_dir()
_DESIGN_DIR = PACKAGE_DIR / "design"
_ICON_DIR = _DESIGN_DIR / "icons"
_FONT_DIR = _DESIGN_DIR / "fonts"


# An overlay builds one chrome per screen and each asks for the same few
# dozen icons in the same few colours: 114 renders (SVG parse, pixmap,
# paint) per snip on a three-monitor desktop, ~10ms. A QIcon is a value, so
# the result is shared. Pixmaps must not outlive the application, so the
# cache empties itself on the way out.
_ICON_CACHE: dict[tuple[str, int], QIcon] = {}
_ICON_NAMES: dict[int, str] = {}
_icon_cache_cleanup_connected = False


def clear_caches() -> None:
    """Forget cached icons and the resolved fonts. For shutdown, and for
    tests that change what a lookup would find."""
    _ICON_CACHE.clear()
    _ICON_NAMES.clear()
    _FONT_CACHE.clear()


def icon(name: str, color: QColor | str) -> QIcon:
    """Return a QIcon for design icon `name`, recoloured to `color`.

    The vendored SVGs use `stroke="currentColor"` (overlay-redesign.md:
    "recolour by parsing and substituting currentColor at load time")
    because a single glyph is reused at several different colours (idle,
    hover, active, danger...) depending on button state. Substitution
    happens on the raw SVG text before rendering — `currentColor` has no
    meaning to `QSvgRenderer` on its own, so rasterising first and
    recolouring the pixmap after would need a colour-replace pass anyway,
    and would lose antialiasing at the glyph's edges in the process.
    """
    qcolor = color if isinstance(color, QColor) else QColor(color)
    key = (name, qcolor.rgba())
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    renderer = _renderer(name, qcolor)
    pixmap = QPixmap(renderer.defaultSize())
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    renderer.render(painter)
    # Closed before the QIcon reads the pixmap below — never leave a
    # QPainter open across a read of the pixmap it is painting, per
    # CLAUDE.md.
    painter.end()

    result = QIcon(pixmap)
    _ICON_NAMES[result.cacheKey()] = name
    global _icon_cache_cleanup_connected
    application = QCoreApplication.instance()
    if application is not None and not _icon_cache_cleanup_connected:
        application.aboutToQuit.connect(clear_caches)
        _icon_cache_cleanup_connected = True
    _ICON_CACHE[key] = result
    return result


def icon_name(made: QIcon) -> str:
    """Which design icon `made` is, for something that draws them itself, or
    "" when it did not come from `icon()`."""
    return _ICON_NAMES.get(made.cacheKey(), "")


def paint_icon(painter: QPainter, name: str, color: QColor | str, rect: QRectF) -> None:
    """Draw design icon `name` into `rect`, at whatever size that is.

    For a glyph drawn big: `icon()`'s pixmap is the SVG's own 24px, and
    scaled up it blurs. Rendered straight from the SVG it stays sharp at
    any size and any device pixel ratio.
    """
    qcolor = color if isinstance(color, QColor) else QColor(color)
    _renderer(name, qcolor).render(painter, rect)


def _renderer(name: str, qcolor: QColor) -> QSvgRenderer:
    path = _ICON_DIR / f"{name}.svg"
    if not path.is_file():
        # A missing icon is a programming error (a typo'd name, or a glyph
        # never vendored), not a runtime condition a caller should have to
        # handle — raising here is what keeps a typo from silently painting
        # a blank button instead of failing the build/test that exercises it.
        raise ValueError(f"no such design icon: {name!r}")
    svg_text = path.read_text(encoding="utf-8").replace("currentColor", qcolor.name())
    return QSvgRenderer(QByteArray(svg_text.encode("utf-8")))


def win_color(token_name: str) -> QColor:
    """`tokens.Win.<token_name>` -> QColor, alpha included.

    The same pairing rule `color()` applies to the overlay's palette, for
    the Settings/review chrome: `OK_BG` + `OK_BG_ALPHA` is one colour, and
    resolving it in one place is what stops a caller re-typing the
    percentage into an rgba() string that then drifts from the token.
    """
    if not hasattr(tokens.Win, token_name):
        raise ValueError(f"no such window colour: {token_name!r}")
    qcolor = QColor(getattr(tokens.Win, token_name))
    qcolor.setAlphaF(getattr(tokens.Win, f"{token_name}_ALPHA", 1.0))
    return qcolor


def flow_color(token_name: str) -> QColor:
    """`tokens.FlowColor.<token_name>` -> QColor, alpha included.

    The capture flow's bars, on the same pairing rule as `color()`,
    `win_color()` and `bar_color()`: the `<TOKEN>_ALPHA` sibling is
    resolved here so a colour and its alpha are never applied separately.
    """
    if not hasattr(tokens.FlowColor, token_name):
        raise ValueError(f"no such flow colour: {token_name!r}")
    qcolour = QColor(getattr(tokens.FlowColor, token_name))
    qcolour.setAlphaF(getattr(tokens.FlowColor, f"{token_name}_ALPHA", 1.0))
    return qcolour


def bar_color(token_name: str) -> QColor:
    """`tokens.BarColor.<token_name>` -> QColor, alpha included.

    The stills bar's palette, on the same pairing rule as `color()` and
    `flow_color()`: the `<TOKEN>_ALPHA` sibling is resolved here so a colour
    and its alpha are never applied separately.
    """
    if not hasattr(tokens.BarColor, token_name):
        raise ValueError(f"no such bar colour: {token_name!r}")
    qcolour = QColor(getattr(tokens.BarColor, token_name))
    qcolour.setAlphaF(getattr(tokens.BarColor, f"{token_name}_ALPHA", 1.0))
    return qcolour


def watermark_color(token_name: str) -> QColor:
    """`tokens.WatermarkColor.<token_name>` -> QColor, alpha included.

    The watermark slot, its menu and the mark itself, on the same pairing
    rule as `bar_color()`.
    """
    if not hasattr(tokens.WatermarkColor, token_name):
        raise ValueError(f"no such watermark colour: {token_name!r}")
    qcolour = QColor(getattr(tokens.WatermarkColor, token_name))
    qcolour.setAlphaF(getattr(tokens.WatermarkColor, f"{token_name}_ALPHA", 1.0))
    return qcolour


def color(token_name: str) -> QColor:
    """Resolve `tokens.Color.<token_name>` to a QColor, alpha included.

    Several `Color` entries are a hex/alpha pair — `BAR_BG` +
    `BAR_BG_ALPHA` — because the design paints them as a translucent fill.
    Looking up the sibling `<token_name>_ALPHA` constant here, rather than
    leaving it to callers, is what the acceptance criterion means by "a
    colour and its alpha are never applied separately": there is exactly
    one call that produces a fully-specified QColor. Tokens with no such
    sibling (most of them — plain, opaque colours) resolve at alpha 1.0.
    """
    if not hasattr(tokens.Color, token_name):
        raise ValueError(f"no such design colour: {token_name!r}")

    qcolor = QColor(getattr(tokens.Color, token_name))
    alpha = getattr(tokens.Color, f"{token_name}_ALPHA", 1.0)
    qcolor.setAlphaF(alpha)
    return qcolor


@dataclass(frozen=True)
class FontFamilies:
    """The resolved UI (sans) and mono family names to build QFonts from."""

    ui: str
    mono: str


def _load_bundled_fonts() -> None:
    """Register any font files under `design/fonts/` with Qt's font database.

    The IBM Plex weights specified in overlay-redesign.md are not in this
    handoff and must not be downloaded during a build (per the ticket), so
    this is a deliberate no-op — not an error — whenever that directory is
    absent or empty. It exists purely so a future ticket can drop the actual
    files in without any loader change: `font_families()` below already
    checks the font database rather than the filesystem, so registering them
    here is the only wiring needed.
    """
    if not _FONT_DIR.is_dir():
        return
    for font_path in list(_FONT_DIR.glob("*.ttf")) + list(_FONT_DIR.glob("*.otf")):
        QFontDatabase.addApplicationFont(str(font_path))


def _first_installed(names, installed, system_font) -> str:
    """The first of `names` this machine actually has, or Qt's own choice.

    Qt's choice is the last resort rather than the first, because it is a
    *category* ("monospace") and not a face: on Windows it resolves to
    Courier New, which is why every path and filename in Settings read like
    a 1980s printout.
    """
    for name in names:
        if name in installed:
            return name
    return QFontDatabase.systemFont(system_font).family()


# Resolved once per application: every widget that sets a font asked again,
# 258 times in one snip (~17ms), and each ask copied the whole font database
# into a set. Fonts do not appear mid-run -- the bundled ones are registered
# by the first call -- so the answer cannot change under the cache.
_FONT_CACHE: dict[int, "FontFamilies"] = {}


def font_families() -> FontFamilies:
    """Resolve the UI and mono font families to use.

    `tokens.Font.UI`/`MONO` (IBM Plex) first, then the per-platform faces in
    `UI_FALLBACKS`/`MONO_FALLBACKS`, then whatever Qt nominates. The font
    database is what is checked, not the filesystem, so a corrupt bundled
    font degrades the same way a missing one does rather than raising.
    """
    application_key = id(QCoreApplication.instance())
    cached = _FONT_CACHE.get(application_key)
    if cached is not None:
        return cached

    _load_bundled_fonts()
    installed = set(QFontDatabase.families())

    resolved = FontFamilies(
        ui=_first_installed(
            (tokens.Font.UI, *tokens.Font.UI_FALLBACKS),
            installed,
            QFontDatabase.SystemFont.GeneralFont,
        ),
        mono=_first_installed(
            (tokens.Font.MONO, *tokens.Font.MONO_FALLBACKS),
            installed,
            QFontDatabase.SystemFont.FixedFont,
        ),
    )
    _FONT_CACHE[application_key] = resolved
    return resolved
