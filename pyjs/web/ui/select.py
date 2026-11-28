from pyjs import js
from pyjs.web.dom import Element
from pyjs.web.domx import button, ref, span, tw
from pyjs.web.events import KeyboardEvent
from pyjs.web.ui.choice import ChoiceField, ChoiceItem


@js
class Select(ChoiceField):
    def __init__(self, *items: ChoiceItem | Element, label: str,
                 placeholder: str = "Select an option", name: str = "",
                 value: str | None = None, required: bool = False,
                 disabled: bool = False):
        display = span(placeholder)
        control = button(
            tw("inline-flex min-h-9 items-center justify-between gap-2 rounded-md "
               "border border-slate-300 bg-white px-3 py-2 text-sm text-slate-950 "
               "disabled:opacity-50"), {"type": "button"}, display,
            span({"aria-hidden": "true"}, "▾"))
        super().__init__(control, *items, label=label, name=name,
                         values=[] if value is None else [value],
                         required=required, disabled=disabled)
        self.display = ref(display)
        self.setAttribute("data-slot", "select")
        self.setAttribute("data-placeholder", placeholder)
        self.render_value()

    def render_value(self):
        value = self.value
        self.display.textContent = (self.getAttribute("data-placeholder") or ""
                                    if value is None else self.label_for(value))

    def keydown(self, event: KeyboardEvent):
        if event.key == " " or (event.key == "Enter" and not self.is_open):
            event.preventDefault()
            if self.is_open:
                item = self.navigation.current()
                if item is not None:
                    self.choose(item)
            else:
                self.open()
        else:
            super().keydown(event)
