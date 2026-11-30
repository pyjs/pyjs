from typing import cast

from pyjs import js
from pyjs.web.dom import Element, HTMLCollection
from pyjs.web.domx import button, ref, tw
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.ui import Widget
from pyjs.web.ui.collection import keyboard_destination


@js
class Toggle(Widget):
    def __init__(
        self,
        *children: object,
        value: str | None = None,
        pressed: bool = False,
        variant: str = "default",
        size: str = "default",
    ):
        super().__init__()
        self.control = ref(button(
            tw(
                "inline-flex h-9 items-center justify-center rounded-md px-3 text-sm font-medium "
                "text-slate-700 outline-none transition-colors hover:bg-slate-100 "
                "focus-visible:ring-2 focus-visible:ring-slate-400 disabled:opacity-50 "
                "data-[state=on]:bg-slate-200 data-[state=on]:text-slate-950 "
                "data-[variant=outline]:border data-[variant=outline]:border-slate-300 "
                "data-[variant=outline]:bg-white data-[size=sm]:h-8 data-[size=sm]:px-2.5 "
                "data-[size=lg]:h-10 data-[size=lg]:px-4"
            ),
            {
                "data-size": size,
                "data-slot": "toggle",
                "data-variant": variant,
                "type": "button",
            },
            *children,
        ))
        self.add(self.control)
        if value is not None:
            self.control.setAttribute("data-value", value)
        self.set_pressed(pressed)
        self.control.addEventListener("click", self.clicked)

    def is_pressed(self) -> bool:
        return self.control.getAttribute("aria-pressed") == "true"

    def set_pressed(self, pressed: bool):
        self.control.setAttribute("aria-pressed", "true" if pressed else "false")
        self.control.setAttribute("data-state", "on" if pressed else "off")

    def clicked(self, event: Event):
        self.set_pressed(not self.is_pressed())


@js
class ToggleGroup(Widget):
    def __init__(
        self,
        *items: Toggle,
        multiple: bool = False,
        orientation: str = "horizontal",
    ):
        super().__init__()
        current_value = ""
        for item in items:
            value = item.control.getAttribute("data-value")
            if value is None:
                raise ValueError("ToggleGroup items must define a value")
            if item.is_pressed():
                current_value = value
        self.add(
            tw(
                "flex w-fit items-center gap-1 data-[orientation=vertical]:flex-col "
                "data-[orientation=vertical]:items-stretch"
            ),
            {
                "data-multiple": "true" if multiple else "false",
                "data-orientation": orientation,
                "data-slot": "toggle-group",
                "data-value": current_value,
                "role": "group",
            },
            *items,
        )
        self.addEventListener("click", self.clicked)
        self.addEventListener("keydown", self.keydown)

    def allows_multiple(self) -> bool:
        return self.getAttribute("data-multiple") == "true"

    def current_value(self) -> str:
        value = self.getAttribute("data-value")
        if value is None:
            return ""
        return value

    def clicked(self, event: Event):
        target = cast(Element, event.target)
        selected = target.closest("[data-slot=toggle]")
        if (selected is None or self.allows_multiple()
                or selected.closest("[data-slot=toggle-group]") is not self):
            return
        if selected.getAttribute("aria-pressed") != "true":
            self.setAttribute("data-value", "")
            return
        value = selected.getAttribute("data-value")
        if value is not None:
            self.setAttribute("data-value", value)
        for item in self.items():
            if item.control is not selected:
                item.set_pressed(False)

    def items(self) -> HTMLCollection[Toggle]:
        return cast(HTMLCollection[Toggle], self.children)

    def keydown(self, event: KeyboardEvent):
        controls = [item.control for item in self.items() if not item.control.disabled]
        control = keyboard_destination(event.key, cast(Element, event.target), controls,
                                       horizontal=self.getAttribute("data-orientation") == "horizontal")
        if control is not None:
            event.preventDefault()
            control.focus()
