from typing import cast

from pyjs import js
from pyjs.web.dom import Document, Element, document
from pyjs.web.domx import button, div, input, ref, span, tw
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.html import HTMLInputElement
from pyjs.web.ui.choice import ChoiceField, ChoiceItem, filter_choice_groups
from pyjs.web.ui.collection import filter_items


@js
class Combobox(ChoiceField):
    _preserve_draft = False

    def __init__(self, *items: ChoiceItem | Element, label: str,
                 placeholder: str = "Search options...", name: str = "",
                 value: str | None = None, required: bool = False,
                 disabled: bool = False):
        control = input(
            tw("h-9 min-w-0 flex-1 border-0 bg-transparent px-3 text-sm outline-none"),
            {"aria-autocomplete": "list", "autocomplete": "off",
             "data-slot": "combobox-input", "placeholder": placeholder})
        super().__init__(control, *items, label=label, name=name,
                         values=[] if value is None else [value],
                         required=required, disabled=disabled)
        self.clear = ref(button(
            tw("size-7 rounded-sm text-slate-500 hover:bg-slate-100"),
            {"aria-label": "Clear selection", "type": "button"}, "×"))
        self.trigger = ref(button(
            tw("size-7 rounded-sm text-slate-500 hover:bg-slate-100"),
            {"aria-label": "Open options", "type": "button"}, "▾"))
        self.status = ref(div(tw("px-2 py-4 text-center text-sm text-slate-500"),
                             {"hidden": "", "role": "status"}, "No results found."))
        self.panel.add(self.status)
        self.add(tw("inline-flex min-w-48 flex-col rounded-md border border-slate-300 bg-white"),
                 {"data-slot": "combobox"})
        self.replaceChildren(div(tw("flex items-center"), self.control, self.clear, self.trigger),
                             self.panel, self.submission)
        self._editing = False
        self.input.value = "" if value is None else self.label_for(value)
        self.input.setAttribute("value", self.input.value)
        self._sync_clear()

    @property
    def input(self) -> HTMLInputElement:
        return cast(HTMLInputElement, self.control)

    def _input_is_active(self) -> bool:
        field = self.input
        # Document and ShadowRoot remember the active field even in a background tab.
        return field.isConnected and cast(Document, field.getRootNode()).activeElement is field

    def initialize(self):
        self._editing = False
        super().initialize()
        # Validation and restoration focus the input without requesting a popup.
        self.input.addEventListener("input", self.on_input)
        self.trigger.addEventListener("click", self.toggle)
        self.clear.addEventListener("click", self.clear_clicked)
        # Typing before upgrade never fired our input listener. Resume an active
        # search, or reconcile the label if the user already left the field.
        if not self.multiple and self.input.value != (self.input.getAttribute("value") or ""):
            if self._input_is_active():
                self._editing = True
                self.open()
            else:
                self.render_value()

    def render_value(self):
        label = self.label_for(self.selection.values[0]) if self.selection.values else ""
        if not self._preserve_draft:
            self._editing = False
            self.input.value = label
        self.input.setAttribute("value", label)
        self._sync_clear()

    def _sync_clear(self):
        self.clear.toggleAttribute("hidden", not self.selection.values)

    def control_clicked(self, event: Event):
        self.open()

    def open(self):
        super().open()
        self.filter_items()

    def close(self):
        if not self.multiple:
            # The input's default value is the displayed label of the committed key.
            self.input.value = self.input.getAttribute("value") or ""
        self._editing = False
        super().close()

    def toggle(self, event: Event):
        event.preventDefault()
        if self.is_open:
            self.close()
        else:
            self.input.focus()
            self.open()

    def filter_items(self, active_key: str | None = None):
        query = self.input.value
        value = None if self.multiple else self.value
        matches_selection = value is not None and query == self.input.getAttribute("value")
        if matches_selection and not self._editing:
            query = ""
        count = self._filter_options(query)
        self.status.toggleAttribute("hidden", count > 0 and not self.status.hasAttribute("data-message"))
        if self.is_open:
            if active_key is None and matches_selection and self._editing:
                active_key = value
            self._highlight_key(active_key)

    def _filter_options(self, query: str) -> int:
        count = filter_items(self.navigation.items, query, ["data-label", "data-value"])
        filter_choice_groups(self.list)
        return count

    def set_status(self, content: Element | None = None, *, busy: bool = False):
        """Show loading/error content beside the options without replacing the input."""
        active = document.activeElement
        if self._initialized and active is not None and self.status.contains(active):
            self.input.focus()
        self.control.setAttribute("aria-busy", "true" if busy else "false")
        self.status.toggleAttribute("data-message", content is not None)
        if content is None:
            self.status.textContent = "No results found."
        else:
            self.status.replaceChildren(content)
        self.status.toggleAttribute("hidden", content is None and any(
            not item.hasAttribute("hidden") for item in self.navigation.items))

    def on_input(self, event: Event):
        self._editing = True
        self.open()

    def keydown(self, event: KeyboardEvent):
        # Editable text keeps its native Home/End caret navigation.
        if event.key != "Home" and event.key != "End" and not event.isComposing:
            super().keydown(event)

    def _render_replacement(self, active_key: str | None):
        # Refresh custom renderers and committed labels without rewriting the
        # editable value. Writing it and restoring it loses the native selection.
        self._preserve_draft = self.is_open and (
            self._editing or self.multiple or self.input.value != (self.input.getAttribute("value") or ""))
        try:
            self.render_value()
        finally:
            self._preserve_draft = False
        if self.is_open:
            self.filter_items(active_key)

    def clear_clicked(self, event: Event):
        event.preventDefault()
        event.stopPropagation()
        changed = bool(self.selection.values)
        self.set_values([])
        self.input.focus()
        self.open()
        if changed:
            self.dispatchEvent(Event("input", bubbles=True))
            self.dispatchEvent(Event("change", bubbles=True))

    def formDisabledCallback(self, disabled: bool):
        super().formDisabledCallback(disabled)
        if self._initialized:
            self.trigger.toggleAttribute("disabled", disabled)
            self.clear.toggleAttribute("disabled", disabled)


@js
class MultiCombobox(Combobox):
    """Searchable multiple selection; chip rendering is absent from single pickers."""

    @property
    def multiple(self) -> bool:
        return True

    def __init__(self, *items: ChoiceItem | Element, label: str,
                 placeholder: str = "Search options...", name: str = "",
                 values: list[str] | None = None, required: bool = False,
                 disabled: bool = False):
        super().__init__(*items, label=label, placeholder=placeholder, name=name,
                         required=required, disabled=disabled)
        self.chips = ref(div(tw("flex flex-wrap gap-1 px-2 pt-1"),
                             {"data-slot": "combobox-chips"}))
        self.insertBefore(self.chips, self.childNodes.item(0))
        self.set_values([] if values is None else values)
        self.setAttribute("data-default-values", self.getAttribute("data-values") or "[]")

    def initialize(self):
        super().initialize()
        self.chips.addEventListener("click", self.chip_clicked)

    def render_value(self):
        if not self._preserve_draft:
            self.input.value = ""
        self._sync_clear()
        self.chips.toggleAttribute("hidden", not self.selection.values)
        self.chips.replaceChildren(*[
            span(tw("inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 "
                    "text-xs text-slate-700"), {"data-slot": "combobox-chip"},
                 self.label_for(value),
                 button({"type": "button", "aria-label": "Remove " + self.label_for(value),
                         "data-chip-remove": value}, "×"))
            for value in self.selection.values])
        if self.is_open and not self._preserve_draft:
            self.filter_items()

    def chip_clicked(self, event: Event):
        if self.control.hasAttribute("disabled"):
            return
        remove = cast(Element, event.target).closest("[data-chip-remove]")
        if remove is not None:
            value = remove.getAttribute("data-chip-remove") or ""
            # A disabled option prevents selection, not removal of an existing
            # chip after a refresh makes that option unavailable.
            if value in self.selection.values:
                self._choose_value(value)
