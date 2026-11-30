from typing import cast

from pyjs import js
from pyjs.web.domx import tag, tw
from pyjs.web.html import HTMLSelectElement


@js
def NativeSelect(*children, name: str = "", label: str = "") -> HTMLSelectElement:
    """Return the native control for use in forms or as a retained reference."""
    return cast(HTMLSelectElement, tag(
        "select",
        tw("h-9 min-w-0 max-w-full rounded-md border border-slate-300 bg-white "
           "px-3 text-sm text-slate-950 shadow-sm outline-none focus:border-slate-500 "
           "focus:ring-2 focus:ring-slate-200 disabled:opacity-50"),
        {"aria-label": label, "data-slot": "native-select", "name": name},
        *children,
    ))


@js
def NativeSelectOption(
    value: str, *children, selected: bool = False, disabled: bool = False
):
    attributes = {"data-slot": "native-select-option", "value": value}
    if selected:
        attributes["selected"] = ""
    if disabled:
        attributes["disabled"] = ""
    return tag("option", attributes, *children)


@js
def NativeSelectOptGroup(label: str, *children):
    return tag(
        "optgroup",
        {"data-slot": "native-select-optgroup", "label": label},
        *children,
    )
