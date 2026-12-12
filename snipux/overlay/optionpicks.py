"""What a pick in the options panel does: the selected mark's style, or the
tool in hand's, changes; blur and pixelate swap tools."""

from __future__ import annotations

from snipux.overlay.part import OverlayPart

# The `ToolStyle` field each kind of slider moves.
_SLIDER_FIELDS = {"stroke": "size", "highlight": "size", "text": "text_size",
                  "strength": "strength"}


class OptionPicks(OverlayPart):
    def __init__(self, window, panel):
        super().__init__(window)
        self._panel = panel
        # Counted, so each drag of the slider is one step to undo.
        self._drags = 0
        panel.size_row.slider.sliderPressed.connect(self._on_slider_pressed)
        panel.colourPicked.connect(self._on_colour)
        panel.customRequested.connect(window.tools.pick_custom_colour)
        panel.eyedropRequested.connect(window.eyedropper.toggle)
        panel.valueChanged.connect(self._on_value)
        panel.fillPicked.connect(self._on_fill)
        panel.dashPicked.connect(self._on_dash)
        panel.modePicked.connect(self._on_mode)
        panel.fontPicked.connect(self._on_font)

    def _set(self, merging: str = "", **changes) -> None:
        self.window.markpick.set_style(merging=merging, **changes)

    def _on_colour(self, colour: str) -> None:
        self.window.tools.set_colour(colour)

    def _on_slider_pressed(self) -> None:
        self._drags += 1

    def _on_value(self, value: int) -> None:
        size = self._panel.state.size
        if size is None:
            return
        field = _SLIDER_FIELDS[size.kind]
        dragging = self._panel.size_row.slider.isSliderDown()
        self._set(merging=f"{field}:{self._drags}" if dragging else "", **{field: value})

    def _on_fill(self, fill: str) -> None:
        self._set(fill=fill)

    def _on_dash(self, dash: str) -> None:
        self._set(dash=dash)

    def _on_mode(self, value: str) -> None:
        mode = self._panel.state.mode
        if mode == "obscure":
            self.window.bar.select_tool(value)
        elif mode == "snap":
            self._set(snap=value)
        elif mode == "text":
            self._set(box=value == "label")

    def _on_font(self, font: str) -> None:
        self._set(font=font)
