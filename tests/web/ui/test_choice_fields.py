import pytest

from pyjs import js
from pyjs.testing.web import bubbling_click, mount, press_key, wait_for_frames
from pyjs.web.domx import form, span, tag
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.network import FormData
from pyjs.web.ssr import render_html
from pyjs.web.ui.choice import ChoiceGroup, ChoiceItem
from pyjs.web.ui.combobox import Combobox, MultiCombobox
from pyjs.web.ui.select import Select
from tests.web.ui.test_browser_remaining_components import EventCounter


def test_choices_render_form_values_and_rich_groups_before_hydration():
    for kind in (Select, Combobox):
        field = kind(ChoiceGroup("Primary", ChoiceItem("a,b", "Alpha", span("Rich label")),
                                 ChoiceItem("", "Empty")),
                     label="Environment", name="environment", value="a,b", required=True)
        html = render_html(field)
        assert 'type="hidden" name="environment" value="a,b"' in html
        assert 'aria-label="Environment"' in html
        assert 'role="listbox"' in html and 'role="option"' in html
        assert "Rich label" in html
        field.select("")
        assert field.value == ""
        assert 'type="hidden" name="environment" value=""' in render_html(field)
        field.set_values([])
        assert field.value is None
        assert 'type="hidden"' not in render_html(field)
        with pytest.raises(ValueError, match="Unknown choice"):
            field.select("unknown")
        assert field.values == []
    with pytest.raises(ValueError, match="Duplicate choice"):
        Select(ChoiceItem("a", "First"), ChoiceItem("a", "Second"), label="Duplicate")
    with pytest.raises(ValueError, match="accessible label"):
        Select(label="")


@pytest.mark.pyjs_web
@js
def test_rejected_option_refresh_preserves_selection_and_rendered_options():
    field = Combobox(ChoiceItem("one", "One"), ChoiceItem("two", "Two"),
                     label="Choice", value="one")
    original = field.list.innerHTML
    try:
        field.replace_items(ChoiceItem("duplicate", "First"),
                            ChoiceGroup("Nested", ChoiceItem("duplicate", "Second")))
        raise AssertionError("Expected duplicate option rejection")
    except ValueError:
        pass
    assert field.list.innerHTML == original
    assert field.values == ["one"]
    field.select("two")
    assert field.input.value == "Two"


@pytest.mark.pyjs_web
@js
def test_nested_groups_hide_only_when_all_descendant_choices_are_filtered():
    blocked = ChoiceItem("offline", "Offline", disabled=True)
    nested = ChoiceGroup("Nested", blocked)
    outer = ChoiceGroup("Outer", nested, ChoiceItem("online", "Online"))
    field = Combobox(outer, label="Choice")
    field.input.value = "off"
    field.filter_items()
    assert not nested.hasAttribute("hidden")
    assert not outer.hasAttribute("hidden")
    assert not field.navigation.available()
    field.input.value = "on"
    field.filter_items()
    assert nested.hasAttribute("hidden")
    assert not outer.hasAttribute("hidden")
    field.input.value = "missing"
    field.filter_items()
    assert outer.hasAttribute("hidden")
    assert not field.status.hasAttribute("hidden")


@pytest.mark.pyjs_web
@js
async def test_form_fields_reset_disable_and_submit_selected_keys():
    select = Select(ChoiceItem("", "Empty"), ChoiceItem("key,comma", "Display label"),
                    label="Single", name="single", required=True)
    combo = Combobox(ChoiceItem("key", "Display label"), label="Search", name="search")
    multi = MultiCombobox(ChoiceItem("one", "One"), ChoiceItem("two,comma", "Two"),
                          label="Many", name="many", values=["two,comma"])
    group = tag("fieldset", select, combo, multi)
    owner = form(group)
    mount(owner)
    await wait_for_frames()
    assert not owner.checkValidity()
    assert len(owner.querySelectorAll("input[type=hidden]:enabled")) == 0
    select.select("")
    combo.select("key")
    combo.input.value = "Uncommitted search"
    assert owner.checkValidity()
    assert FormData(owner).get("single") == ""
    assert FormData(owner).get("search") == "key"
    assert FormData(owner).getAll("many") == ["two,comma"]
    multi.open()
    bubbling_click(multi.navigation.items[0])
    assert FormData(owner).getAll("many") == ["two,comma", "one"]
    group.setAttribute("disabled", "")
    assert not multi.is_open
    assert select.control.hasAttribute("disabled")
    assert combo.trigger.hasAttribute("disabled")
    assert not FormData(owner).has("single")
    assert not FormData(owner).has("search")
    assert not FormData(owner).has("many")
    group.removeAttribute("disabled")
    assert FormData(owner).get("search") == "key"
    owner.reset()
    assert select.value is None
    assert combo.value is None
    assert combo.input.value == ""
    assert multi.values == ["two,comma"]
    assert not owner.checkValidity()
    multi.formStateRestoreCallback('["one"]', "restore")
    assert multi.values == ["one"]
    assert FormData(owner).getAll("many") == ["one"]


@pytest.mark.pyjs_web
@js
async def test_keyboard_search_and_replacement_preserve_distinct_selection():
    first = ChoiceItem("first", "First")
    disabled = ChoiceItem("blocked", "Blocked", disabled=True)
    last = ChoiceItem("last", "Last")
    select = Select(ChoiceGroup("Available", first, disabled, last), label="Choice")
    changes = EventCounter()
    select.addEventListener("change", changes)
    combo = Combobox(ChoiceItem("first", "First"), ChoiceItem("last", "Last"),
                     label="Search", value="first")
    mount(select, combo)
    select.control.focus()
    press_key(select.control, "ArrowDown")
    assert select.navigation.current() is first.element
    assert select.value is None
    press_key(select.control, "ArrowDown")
    assert select.navigation.current() is last.element
    press_key(select.control, "Enter")
    assert select.value == "last"
    assert changes.count == 1
    assert not select.is_open
    assert select.control.getAttribute("aria-activedescendant") is None
    select.open()
    select.choose(last.element)
    assert changes.count == 1
    select.replace_items(ChoiceItem("last", "Renamed"))
    assert select.display.textContent == "Renamed"
    select.replace_items(ChoiceItem("new", "New"))
    assert select.value is None
    combo.input.focus()
    combo.input.value = "Las"
    combo.input.dispatchEvent(Event("input"))
    highlighted = combo.navigation.current()
    if highlighted is None:
        raise AssertionError("Expected a matching option")
    assert highlighted.getAttribute("data-value") == "last"
    assert combo.value == "first"
    combo.input.dispatchEvent(KeyboardEvent("keydown", key="Enter", isComposing=True))
    assert combo.value == "first"
    combo.replace_items(ChoiceItem("first", "First"), ChoiceItem("last", "Last updated"))
    assert combo.input.value == "Las"
    highlighted = combo.navigation.current()
    if highlighted is None:
        raise AssertionError("Expected a matching option")
    assert highlighted.getAttribute("data-value") == "last"
    press_key(combo.input, "Enter")
    assert combo.value == "last"
    assert combo.input.value == "Last updated"
    assert not combo.is_open
    combo.input.click()
    assert combo.is_open
    press_key(combo.input, "Tab")
    assert not combo.is_open
    await wait_for_frames()


@pytest.mark.pyjs_web
@js
async def test_refresh_keeps_keyboard_choice_by_key_after_reorder():
    for field in [
        Select(ChoiceItem("", "All"), ChoiceItem("y", "Yellow"), label="Color", value="y"),
        Combobox(ChoiceItem("", "All"), ChoiceItem("y", "Yellow"), label="Color", value="y"),
    ]:
        mount(field)
        await wait_for_frames()
        field.control.focus()
        press_key(field.control, "ArrowDown")
        press_key(field.control, "ArrowDown")
        updated = ChoiceItem("y", "Renamed")
        field.replace_items(ChoiceItem("", "All"), ChoiceItem("r", "Renamed"), updated)
        if isinstance(field, Combobox):
            field.set_status(span("Updating"), busy=True)
            field.set_status()
        assert field.control.getAttribute("aria-activedescendant") == updated.getAttribute("id")
        press_key(field.control, "Enter")
        assert field.value == "y"
        assert not field.is_open

        field.open()
        field.replace_items(ChoiceItem("y", "Yellow"), ChoiceItem("", "All"))
        press_key(field.control, "Enter")
        assert field.value == ""

        field.open()
        press_key(field.control, "ArrowDown")
        field.replace_items(ChoiceItem("", "All", disabled=True), ChoiceItem("r", "Red"))
        press_key(field.control, "Enter")
        assert field.value == "r"


@pytest.mark.pyjs_web
@js
async def test_refresh_distinguishes_display_labels_from_search_drafts():
    combo = Combobox(ChoiceItem("one", "One"), ChoiceItem("two", "Two"),
                     label="Search", value="one")
    multi = MultiCombobox(ChoiceItem("one", "One"), ChoiceItem("two", "Two"),
                          label="Many", values=["one", "two"])
    mount(combo, multi)
    await wait_for_frames()
    combo.open()
    combo.replace_items(ChoiceItem("one", "One renamed"), ChoiceItem("two", "Two"))
    assert combo.input.value == "One renamed"
    for field in [combo, multi]:
        field.input.value = "Tw"
        field.input.dispatchEvent(Event("input"))
        field.input.setSelectionRange(0, 1, "backward")
        field.replace_items(ChoiceItem("two", "Two updated"), ChoiceItem("new", "New"))
        assert field.is_open
        assert field.input.value == "Tw"
        assert field.input.selectionStart == 0 and field.input.selectionEnd == 1
        assert field.input.selectionDirection == "backward"
        assert field.values == (["two"] if field.multiple else [])
        assert len(field.navigation.available()) == 1
        highlighted = field.navigation.current()
        if highlighted is None:
            raise AssertionError("Expected a matching option after refresh")
        assert highlighted.getAttribute("data-value") == "two"
        field.close()
    assert "Two updated" in multi.chips.textContent


@pytest.mark.pyjs_web
@js
async def test_chip_removal_can_clear_a_choice_disabled_by_refresh():
    multi = MultiCombobox(ChoiceItem("one", "One"), ChoiceItem("two", "Two"),
                          label="Many", name="many", values=["one", "two"])
    owner = form(multi)
    mount(owner)
    await wait_for_frames()
    changes = EventCounter()
    inputs = EventCounter()
    multi.addEventListener("change", changes)
    multi.addEventListener("input", inputs)
    multi.replace_items(ChoiceItem("one", "One"), ChoiceItem("two", "Two", disabled=True))
    multi.open()
    bubbling_click(multi.navigation.items[1])
    assert multi.values == ["one", "two"]
    assert changes.count == 0
    remove = multi.chips.querySelector('[data-chip-remove="two"]')
    if remove is None:
        raise AssertionError("Expected a chip removal button")
    bubbling_click(remove)
    assert multi.values == ["one"]
    assert FormData(owner).getAll("many") == ["one"]
    assert changes.count == 1 and inputs.count == 1
    multi.setAttribute("disabled", "")
    remove = multi.chips.querySelector('[data-chip-remove="one"]')
    if remove is None:
        raise AssertionError("Expected the remaining chip")
    bubbling_click(remove)
    assert multi.values == ["one"]
    assert changes.count == 1 and inputs.count == 1
