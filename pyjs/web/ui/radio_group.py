from typing import cast

from pyjs import js
from pyjs.web.dom import HTMLCollection
from pyjs.web.domx import input, ref, tag, tw
from pyjs.web.ui import Widget


@js
class RadioGroupItem(Widget):
    def __init__(self, value: str, *children, checked: bool = False,
                 disabled: bool = False):
        super().__init__()
        self.control = ref(
            input(
                tw(
                    "size-4 shrink-0 cursor-pointer accent-slate-950 focus-visible:outline-none "
                    "focus-visible:ring-2 focus-visible:ring-slate-400 disabled:opacity-50"
                ),
                {
                    "data-slot": "radio-group-control",
                    "type": "radio",
                    "value": value,
                },
            )
        )
        if disabled:
            self.control.setAttribute("disabled", "")
        self.add(
            tw("block"),
            {
                "data-slot": "radio-group-item",
                "data-value": value,
            },
            tag(
                "label",
                tw("flex cursor-pointer items-center gap-2 text-sm text-slate-950"),
                self.control,
                *children,
            ),
        )
        self._set_default(checked)

    def get_value(self) -> str:
        value = self.getAttribute("data-value")
        if value is None:
            return ""
        return value

    def is_checked(self) -> bool:
        return self.control.checked

    def _set_default(self, checked: bool):
        self.control.toggleAttribute("checked", checked)
        self.control.checked = checked

    @js
    def set_checked(self, checked: bool):
        # A selection made before SSR must survive HTML parsing.
        self._set_default(checked)

    @set_checked.client
    def set_checked(self, checked: bool):
        self.control.checked = checked

    def set_name(self, name: str):
        self.control.setAttribute("name", name)


@js
class RadioGroup(Widget):
    """Read selection from the native radios. Style a checked row with :has(:checked)."""

    def __init__(
        self,
        *items: RadioGroupItem,
        value: str = "",
        name: str = "",
        orientation: str = "vertical",
    ):
        super().__init__()
        values: set[str] = set()
        default_item: RadioGroupItem | None = None
        group_name = name or self.get_component_id()
        for item in items:
            item_value = item.get_value()
            if item_value in values:
                raise ValueError("RadioGroupItem values must be unique within a RadioGroup")
            values.add(item_value)
            item.set_name(group_name)
            if value != "":
                item._set_default(item_value == value)
            elif item.is_checked():
                # HTML resolves multiple checked defaults to the last radio.
                if default_item is not None:
                    default_item._set_default(False)
                default_item = item
        self.add(
            tw(
                "grid gap-3 data-[orientation=horizontal]:flex "
                "data-[orientation=horizontal]:items-center"
            ),
            {
                "aria-orientation": orientation,
                "data-orientation": orientation,
                "data-slot": "radio-group",
                "role": "radiogroup",
            },
            *items,
        )

    def get_items(self) -> HTMLCollection[RadioGroupItem]:
        return cast(HTMLCollection[RadioGroupItem], self.children)

    def checked_item(self) -> RadioGroupItem | None:
        for item in self.get_items():
            if item.is_checked():
                return item
        return None

    def current_value(self) -> str:
        item = self.checked_item()
        return "" if item is None else item.get_value()

    def select(self, value: str, focus: bool = False):
        for item in self.get_items():
            checked = item.get_value() == value
            item.set_checked(checked)
            if checked and focus:
                item.control.focus()
