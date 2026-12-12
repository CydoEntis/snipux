"""What the drawer shows for each tool, as data: no widget is made."""

import pytest

from snipux.annotaterail import Context, groups_for
from snipux.marks import ToolStyles
from snipux.tooldrawer.model import Button, Colour, Icons, Note, Segments, Slider, Stepper, Width


def _groups(tool, context=Context(), **style):
    styles = ToolStyles()
    if style:
        styles.update(tool, **style)
    return groups_for(tool, styles.of(tool), context)


def _keyed(groups, key):
    return next(group for group in groups if getattr(group, "key", None) == key)


def _values(group):
    return [choice.value for choice in group.choices]


@pytest.mark.parametrize("tool", ["rect", "ellipse", "arrow", "line", "callout"])
def test_a_shape_starts_with_its_family_colour_width_and_line(tool):
    groups = _groups(tool)

    assert _values(groups[0]) == ["rect", "ellipse", "arrow", "line", "callout"]
    assert groups[0].current == tool
    assert [type(group) for group in groups[1:4]] == [Colour, Width, Icons]
    assert _values(_keyed(groups, "dash")) == ["solid", "dashed", "dotted"]


@pytest.mark.parametrize("tool,last", [
    ("rect", ["outline", "filled"]),
    ("ellipse", ["outline", "filled"]),
    ("arrow", ["one", "both"]),
])
def test_after_the_line_a_box_has_its_fill_and_an_arrow_its_heads(tool, last):
    assert _values(_groups(tool)[-1]) == last


def test_a_line_has_nothing_after_its_line_style():
    assert _groups("line")[-1].key == "dash"


def test_the_width_is_one_to_twenty_four_with_the_colour_previewed():
    width = _keyed(_groups("rect", colour="#123456", size=7), "size")

    assert (width.low, width.high, width.value, width.colour) == (1, 24, 7, "#123456")


def test_the_pen_has_its_kinds_and_an_opacity_and_no_dashes():
    groups = _groups("pen", pen="marker", opacity=60)

    assert _values(groups[0]) == ["pen", "pencil", "marker"]
    assert groups[0].current == "marker"
    opacity = _keyed(groups, "opacity")
    assert isinstance(opacity, Slider) and opacity.value == 60
    assert not any(getattr(group, "key", "") == "dash" for group in groups)


def test_the_highlighter_reads_out_the_width_it_paints_and_has_snap():
    groups = _groups("highlighter", size=4)

    width = _keyed(groups, "size")
    assert width.shown > width.value
    assert isinstance(_keyed(groups, "snap"), Segments)


def test_the_step_has_its_stamps_a_size_and_a_start():
    groups = _groups("step", step_start=4)

    assert _values(groups[0]) == ["step", "check", "cross", "star", "stamps"]
    assert (_keyed(groups, "step_size").low, _keyed(groups, "step_size").high) == (16, 56)
    start = _keyed(groups, "step_start")
    assert isinstance(start, Stepper) and start.value == 4


def test_a_stamp_has_no_size_or_start():
    groups = _groups("stamp")

    assert [type(group) for group in groups] == [Icons, Colour]


def test_text_has_its_font_size_bold_and_label():
    groups = _groups("text", bold=True, box=False)

    assert _values(_keyed(groups, "font")) == ["sans", "serif", "mono", "hand"]
    assert isinstance(_keyed(groups, "text_size"), Stepper)
    assert groups[-1].on == ("bold",)


@pytest.mark.parametrize("tool,setting", [
    ("blur", "strength"), ("pixelate", "strength"), ("spotlight", "dim"),
])
def test_a_redaction_has_its_family_a_setting_and_hide_sensitive(tool, setting):
    groups = _groups(tool)

    assert _values(groups[0]) == ["blur", "pixelate", "blackout", "spotlight"]
    assert groups[1].key == setting
    assert isinstance(groups[2], Button) and groups[2].key == "sensitive"


def test_blackout_says_there_is_nothing_to_recover():
    assert isinstance(_groups("blackout")[1], Note)


def test_hide_sensitive_is_off_where_it_cannot_work():
    groups = _groups("blur", Context(sensitive_unavailable="No text recogniser"))

    assert not groups[2].choice.enabled
    assert groups[2].choice.label == "No text recogniser"


def test_move_with_nothing_selected_says_what_to_do():
    assert [type(group) for group in _groups("select")] == [Note]


def test_move_offers_what_a_selected_marks_tool_has():
    shape = _groups("select", Context(mark_tool="rect"))
    step = _groups("select", Context(mark_tool="step"))

    assert _values(shape[0]) == ["duplicate", "front", "back", "delete"]
    assert [type(group) for group in shape[1:]] == [Colour, Width]
    assert [type(group) for group in step[1:]] == [Colour]


def test_erase_all_is_there_only_with_marks_to_erase():
    assert not _groups("eraser")[1].choice.enabled
    assert _groups("eraser", Context(has_marks=True))[1].choice.enabled


@pytest.mark.parametrize("tool", ["eyedropper", "crop", None])
def test_a_tool_with_nothing_to_set_has_no_drawer(tool):
    assert _groups(tool) == ()
