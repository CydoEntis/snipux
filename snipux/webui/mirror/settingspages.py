"""Pages of Settings the web page lays out its own way: what is on them is
said by name, rather than as the rows and columns Qt has them in."""

from __future__ import annotations

from datetime import datetime

from ...i18n import ntr, tr
from .drawing import answers, draws

_KIT = "settings.kit"
_PAGES = "settings.pages"
_SAVING = f"{_KIT}.saving.SavingBlock"
_WATERMARK = f"{_PAGES}.markup.watermark._Columns"
_ENTRIES = f"{_PAGES}.privacy.entries.EntryBlock"
# In a saving card, before the rows a page puts under them: folder, filename.
_OWN_ROWS = 2


# -- where captures are saved --------------------------------------------------


@draws(_SAVING)
def saving(widget, mirror) -> dict:
    from ...design import tokens

    now, column = datetime.now(), widget.layout()
    under = [column.itemAt(index).widget() for index in range(_OWN_ROWS, column.count())]
    has_name = bool(widget.filename.text().strip())
    said = widget.preview.text()
    return {
        "kind": "saving",
        "folder": mirror.node(widget.folder), "choose": mirror.node(widget.choose),
        "filename": mirror.node(widget.filename), "ending": f".{widget.extension}",
        "parts": [
            {"token": token, "label": meaning, "sample": now.strftime(token)}
            for token, meaning in tokens.FILENAME_TOKENS
        ],
        "next": said if has_name else "", "problem": "" if has_name else said,
        "more": mirror.nodes([each for each in under if each is not None]),
    }


# -- the watermark -------------------------------------------------------------


@draws(_WATERMARK)
def watermark(widget, mirror) -> dict:
    from ...design import tokens

    group = widget.group
    text, image = group.text, group.image
    named = tokens.WATERMARK_SWATCHES
    return {
        "kind": "watermark", "name": group.kind.accessibleName(), "form": group.kind.value(),
        "forms": [button.text() for button in group.kind.buttons.values()],
        "text": text.field.text(), "placeholder": text.field.placeholderText(),
        "most": text.field.maxLength(), "field": mirror.known(text.field),
        "colour": text.colour.value(), "colourName": text.colour.accessibleName(),
        "swatches": [
            {"value": colour, "label": tokens.colour_name(name)} for name, colour in named
        ],
        "font": text.font_choice.value() or "", "fontName": text.font_choice.accessibleName(),
        "fonts": [
            {"value": text.font_choice.itemData(at) or "", "label": text.font_choice.itemText(at)}
            for at in range(text.font_choice.count())
        ],
        "boxed": text.backing.value(), "boxedName": text.backing.label.text(),
        "image": {
            "picture": mirror.pictures.add(image.thumb.pixmap())
            if not image.thumb.pixmap().isNull() else None,
            "note": image.note.text(), "problem": image.problem.text(), "name": image.name,
        },
        "choose": mirror.node(image.choose_button), "remove": mirror.known(image.remove_button),
        "note": group.preview.note.text(),
        "grounds": [tile.accessibleName() for tile in group.preview.tiles],
    }


@answers("form", _WATERMARK)
def set_form(widget, form: str) -> None:
    widget.group.kind.buttons[form].click()


@answers("colour", _WATERMARK)
def set_colour(widget, colour: str) -> None:
    widget.group.text.colour.choose(colour)


@answers("font", _WATERMARK)
def set_font(widget, font: str) -> None:
    dropdown = widget.group.text.font_choice
    index = next(at for at in range(dropdown.count()) if (dropdown.itemData(at) or "") == font)
    dropdown.setCurrentIndex(index)
    dropdown.activated.emit(index)


@answers("boxed", _WATERMARK)
def set_boxed(widget, _on) -> None:
    widget.group.text.backing.control.click()


# -- how each tool starts ------------------------------------------------------


@draws(f"{_PAGES}.markup.tooldefaults.ToolHead")
def tool_head(widget, mirror) -> dict:
    return {"kind": "toolHead", "names": list(widget.names)}


@draws(f"{_PAGES}.markup.toolrow.ToolRow")
def tool_row(widget, mirror) -> dict:
    from ...design import tokens

    controls = widget.controls
    amount = controls.get("size") or controls.get("strength")
    return {
        "kind": "toolRow", "tool": tokens.TOOL_NAMES[widget.tool], "icon": widget.tool,
        "colour": mirror.node(controls.get("color")), "amount": mirror.node(amount),
        "styles": mirror.nodes(
            [controls[name] for name in ("fill", "dash", "snap") if name in controls]
        ),
    }


# -- the hide list -------------------------------------------------------------


@draws(_ENTRIES)
def entries(widget, mirror) -> dict:
    kind = widget.kind
    return {
        "kind": "entries", "title": kind.title, "note": kind.note, "mono": kind.mono,
        "placeholder": kind.placeholder, "entries": widget.entries or [],
        "field": mirror.known(widget.field), "section": kind.section,
        "refusal": widget.error.text(), "problems": widget.problems.text(),
        "words": _said_of_entries(),
    }


def _said_of_entries() -> dict:
    """Those that count come for one and for more: `#` is where the page puts how many."""
    return {
        "add": tr("Add"), "how": tr("Press Enter or Add. Paste a list to add many at once."),
        "search": tr("Search"), "none": tr("Nothing matches"), "newest": tr("Newest first"),
        "byName": tr("A to Z"), "more": tr("More"), "remove": tr("Remove"),
        "removeAll": tr("Remove all"), "cancel": tr("Cancel"), "undo": tr("Undo"),
        "bringIn": tr("Add from a file…"), "saveOut": tr("Save to a file…"),
        "chosen": [ntr("{n} selected", "{n} selected", n).replace("2", "#") for n in (1, 2)],
        "added": [ntr("Added {n}", "Added {n}", n).replace("2", "#") for n in (1, 2)],
        "leftOut": [ntr("{n} left out", "{n} left out", n).replace("2", "#") for n in (1, 2)],
        "removed": [ntr("Removed {n}", "Removed {n}", n).replace("2", "#") for n in (1, 2)],
    }


@answers("add", _ENTRIES)
def add_entries(widget, entries: list[str]) -> None:
    widget.many_added.emit(entries)


@answers("remove", _ENTRIES)
def remove_entries(widget, entries: list[str]) -> None:
    widget.many_removed.emit(entries)


@answers("bringIn", _ENTRIES)
def bring_in(widget, _value) -> None:
    widget.file_wanted.emit()


@answers("saveOut", _ENTRIES)
def save_out(widget, _value) -> None:
    widget.file_asked.emit()


@draws(f"{_PAGES}.privacy.filerow.FileRow")
def file_row(widget, mirror) -> dict:
    return {
        "kind": "fileRow", "path": widget.path.text(), "note": widget.note.text(),
        "open": mirror.node(widget.open_button),
    }


@draws(f"{_PAGES}.privacy.page.AlwaysHidden")
def always_hidden(widget, mirror) -> dict:
    return {"kind": "alwaysHidden", "things": [
        {"icon": icon, "text": text} for icon, text in widget.things
    ]}


# -- AI apps -------------------------------------------------------------------


@draws(f"{_PAGES}.ai.page.AiToolsPage")
def ai_tools(widget, mirror) -> dict:
    from ...settings.pages.ai.features import features
    from ...settings.pages.ai.page import privacy

    prompts = widget.prompts
    return {
        "kind": "aiTools", "title": widget.name, "summary": widget.summary, "names": widget.names,
        "lead": widget.lead,
        "apps": [_app(panel, mirror) for panel in widget.panels.values()],
        "prompts": [{"id": mirror.known(chip), "text": chip.text()} for chip in prompts.chips],
        "said": prompts.note.text(),
        "features": [
            {"icon": icon, "name": name, "note": note} for icon, name, note in features()
        ],
        "privacy": privacy(), "guide": mirror.node(widget.guide_button),
    }


def _app(panel, mirror) -> dict:
    line = panel.top
    return {
        "id": mirror.known(panel), "app": panel.app.identifier, "name": panel.app.name,
        "status": line.words.text(), "state": line.state, "busy": panel.busy,
        "said": line.message.text(), "failed": line.failed,
        "connect": mirror.node(line.connect_button),
        "disconnect": mirror.node(line.disconnect_button),
        "steps": [
            {"text": step.text, "code": step.code, "caption": step.caption}
            for step in panel.app.steps
        ],
    }


# -- shortcuts -----------------------------------------------------------------


@draws(f"{_PAGES}.shortcuts.row.ShortcutRow")
def shortcut(widget, mirror) -> dict:
    return {
        "kind": "shortcut", "label": widget.label.text(), "note": widget.description.text(),
        "badge": widget.badge.text() if widget.badge is not None else "",
        "keys": mirror.node(widget.keys), "unset": widget.unset,
        "change": mirror.node(widget.change), "clear": mirror.node(widget.clear),
        "listening": mirror.node(widget.box) if widget.listening else None,
        "cancel": mirror.node(widget.cancel) if widget.listening else None,
        "status": {"text": widget.status.status.text, "state": widget.status.status.kind},
    }
