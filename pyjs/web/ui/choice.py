"""Selectable options and the form/navigation behavior shared by choice controls."""

from typing import cast

from pyjs import effect, js, state
from pyjs.javascript import JSON
from pyjs.ui.selection import Selection
from pyjs.web.dom import Element, document
from pyjs.web.domx import ProxyElement, div, input, ref, tw
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.html import ElementInternals, HTMLElement, ValidityStateFlags
from pyjs.web.network import FormData
from pyjs.web.ui import Widget
from pyjs.web.ui.collection import ListNavigation
from pyjs.web.ui.floating import FloatingPanel, event_within


@js
class ChoiceItem(ProxyElement):
    def __init__(self, value: str, label: str, *children, disabled: bool = False):
        self.element = div(
            tw("cursor-default rounded-sm px-2 py-1.5 text-sm outline-none "
               "data-[highlighted]:bg-slate-100 aria-selected:font-medium "
               "aria-disabled:opacity-50"),
            {"role": "option", "data-choice": "", "data-value": value,
             "data-label": label, "aria-disabled": "true" if disabled else "false"},
            *children,
        )
        if not children:
            self.element.textContent = label


@js
def ChoiceGroup(label: str, *items):
    return div({"role": "group", "aria-label": label},
               div(tw("px-2 py-1.5 text-xs font-semibold"), {"aria-hidden": "true"}, label),
               *items)


@js
def choice_items(*roots: Element) -> list[HTMLElement]:
    items: list[HTMLElement] = []
    for root in roots:
        if root.hasAttribute("data-choice"):
            items.append(cast(HTMLElement, root))
        else:
            items.extend(choice_items(*root.children))
    return items


@js
def filter_choice_groups(root: Element) -> int:
    if root.hasAttribute("data-choice"):
        return 0 if root.hasAttribute("hidden") else 1
    visible = 0
    for child in root.children:
        visible += filter_choice_groups(child)
    if root.getAttribute("role") == "group":
        root.toggleAttribute("hidden", visible == 0)
    return visible


@js
class ChoiceField(Widget):
    """Own choice state and browser behavior; subclasses render the selected value."""

    formAssociated = True
    name = state("")
    required = state(False)

    def __init__(self, control: HTMLElement, *items: ChoiceItem | Element,
                 label: str, name: str = "", values: list[str] | None = None,
                 required: bool = False, disabled: bool = False):
        super().__init__()
        if not label:
            raise ValueError("Choice controls need an accessible label")
        self.internals: ElementInternals | None = None
        self.selection = Selection(values, multiple=self.multiple)
        self.navigation = ListNavigation([])
        self.is_open = False
        self.control = ref(control)
        self.list = ref(div({"role": "listbox", "aria-label": label}, *items))
        self.panel = ref(FloatingPanel(
            tw("w-[var(--floating-anchor-width)] rounded-md border border-slate-200 "
               "bg-white p-1 shadow-md"), self.list))
        self.submission = ref(div({"hidden": "", "data-choice-submission": ""}))
        self.add(tw("inline-flex min-w-0"), {"name": name,
                 "data-default-values": JSON.stringify(self.selection.values)},
                 self.control, self.panel, self.submission)
        self.control.setAttribute("role", "combobox")
        self.control.setAttribute("aria-label", label)
        self.control.setAttribute("aria-haspopup", "listbox")
        self.control.setAttribute("aria-expanded", "false")
        if required:
            self.setAttribute("required", "")
            self.control.setAttribute("aria-required", "true")
        if disabled:
            self.setAttribute("disabled", "")
            self.control.setAttribute("disabled", "")
        if self.multiple:
            self.list.setAttribute("aria-multiselectable", "true")
        self._read_items()
        self._validate_values(self.selection.values)
        self._sync_selection()

    @property
    def multiple(self) -> bool:
        return False

    @property
    def value(self) -> str | None:
        return self.selection.value

    @property
    def values(self) -> list[str]:
        return list(self.selection.values)

    def initialize(self):
        values: list[str] = JSON.parse(self.getAttribute("data-values") or "[]")
        self.selection = Selection(values, multiple=self.multiple)
        self.is_open = False
        self._read_items()
        self.internals = self.attachInternals()
        # Chromium keys history restoration by the form's original named
        # controls. Removing SSR fallbacks invalidates even unrelated inputs.
        # Retain them inert; ElementInternals owns the live submitted values.
        for child in self.submission.children:
            child.setAttribute("disabled", "")
        self.control.addEventListener("click", self.control_clicked)
        self.control.addEventListener("keydown", self.keydown)
        self.addEventListener("click", self.label_clicked)
        self.list.addEventListener("click", self.item_clicked)
        self.formDisabledCallback(self.matches(":disabled"))
        # History can restore the form before hydration has bound the options.
        restored = self.getAttribute("data-restore-pending")
        if restored is None:
            self._sync_selection()
        else:
            self.removeAttribute("data-restore-pending")
            self._restore_values(restored)

    def _read_items(self, rows: list[HTMLElement] | None = None):
        if rows is None:
            rows = choice_items(self.list)
        keys: set[str] = set()
        for item in rows:
            key = item.getAttribute("data-value") or ""
            if key in keys:
                raise ValueError("Duplicate choice value: " + key)
            keys.add(key)
        for index, item in enumerate(rows):
            item.setAttribute("id", self.get_component_id() + "-choice-" + str(index + 1))
        self.navigation = ListNavigation(rows)
        if not self.list.getAttribute("id"):
            self.list.setAttribute("id", self.get_component_id() + "-list")
        self.control.setAttribute("aria-controls", self.list.getAttribute("id") or "")

    def _validate_values(self, values: list[str]):
        keys = [item.getAttribute("data-value") for item in self.navigation.items]
        for value in values:
            if value not in keys:
                raise ValueError("Unknown choice value: " + value)

    def label_for(self, value: str) -> str:
        for item in self.navigation.items:
            if item.getAttribute("data-value") == value:
                return item.getAttribute("data-label") or value
        return value

    def render_value(self):
        """Render committed keys after changes, including restored browser state.

        Overrides also run before hydration and should use constructor-created
        DOM references without depending on registered browser listeners.
        """
        pass

    def set_values(self, values: list[str]):
        self._validate_values(values)
        self.selection.set(values)
        self._sync_selection()
        self.render_value()

    def select(self, value: str):
        self.set_values([value])

    def _sync_selection(self):
        serialized = JSON.stringify(self.selection.values)
        self.setAttribute("data-values", serialized)
        for item in self.navigation.items:
            selected = item.getAttribute("data-value") in self.selection.values
            item.setAttribute("aria-selected", "true" if selected else "false")
        self._sync_form()

    @effect(name, required)
    def _sync_form(self):
        name = self.getAttribute("name") or ""
        self.control.setAttribute("aria-required", "true" if self.required else "false")
        if self.internals is None:
            self.submission.replaceChildren(*[
                input({"type": "hidden", "name": name, "value": value})
                for value in self.selection.values
                if name and not self.hasAttribute("disabled")
            ])
        else:
            data = FormData()
            if name:
                for value in self.selection.values:
                    data.append(name, value)
            self.internals.setFormValue(data, JSON.stringify(self.selection.values))
            missing = self.hasAttribute("required") and not self.selection.values
            self.internals.setValidity(ValidityStateFlags(valueMissing=missing),
                "Choose an option" if missing else "", self.control)

    def replace_items(self, *items: ChoiceItem | Element):
        """Refresh options, keeping the active key if it is still navigable."""
        active = self.list.querySelector("[data-choice][data-highlighted]") if self.is_open else None
        key = active.getAttribute("data-value") if active is not None else None
        nodes = [
            item.element if isinstance(item, ChoiceItem) else item for item in items
        ]
        self._replace_options(nodes, key)

    def _replace_options(self, nodes: list[Element], active_key: str | None):
        # Validate before replacing the live options so failed refreshes leave
        # the current selection, navigation and rendered list intact.
        self._read_items(choice_items(*nodes))
        self.list.replaceChildren(*nodes)
        self.selection.retain([item.getAttribute("data-value") or ""
                               for item in self.navigation.items])
        self._sync_selection()
        self._render_replacement(active_key)

    def _render_replacement(self, active_key: str | None):
        self.render_value()
        if self.is_open:
            self._highlight_key(active_key)

    def _highlight_key(self, key: str | None):
        if key is not None:
            for index, item in enumerate(self.navigation.available()):
                if item.getAttribute("data-value") == key:
                    self.highlight(index)
                    return
        self.highlight(0)

    def formResetCallback(self):
        self.close()
        self._restore_values(self.getAttribute("data-default-values") or "[]")

    def _restore_values(self, state: str):
        values: list[str] = JSON.parse(state)
        self.selection.set(values)
        self.selection.retain([item.getAttribute("data-value") or ""
                               for item in self.navigation.items])
        self._sync_selection()
        self.render_value()

    def formDisabledCallback(self, disabled: bool):
        if not self._initialized:
            return
        if disabled:
            self.close()
            self.control.setAttribute("disabled", "")
        else:
            self.control.removeAttribute("disabled")

    def formStateRestoreCallback(self, state: str, mode: str):
        if self._initialized:
            self._restore_values(state)
        else:
            self.setAttribute("data-restore-pending", state)

    def open(self):
        if self.is_open or self.control.hasAttribute("disabled"):
            return
        self.is_open = True
        self.control.setAttribute("aria-expanded", "true")
        self.panel.open(self, on_close=self.close)
        document.addEventListener("click", self)
        document.addEventListener("focusin", self)
        self.highlight(0)

    def close(self):
        self.is_open = False
        self.control.setAttribute("aria-expanded", "false")
        self.control.removeAttribute("aria-activedescendant")
        document.removeEventListener("click", self)
        document.removeEventListener("focusin", self)
        self.panel.close()

    def disconnected(self):
        self.close()

    def handleEvent(self, event: Event):
        # Pressing a non-focusable portalled option moves focus to its modal
        # dialog before the click. Let the click decide which item was chosen.
        if event.type == "focusin" and event.target is self.panel.container:
            return
        if not event_within(event, self, self.panel):
            self.close()

    def control_clicked(self, event: Event):
        if self.is_open:
            self.close()
        else:
            self.open()

    def label_clicked(self, event: Event):
        # Native labels activate the custom host, whose visible input/button
        # owns keyboard focus. Descendant clicks already have their own target.
        if event.target is self:
            self.control.focus()

    def highlight(self, index: int):
        item = self.navigation.highlight(index)
        if item is None:
            self.control.removeAttribute("aria-activedescendant")
        else:
            self.control.setAttribute("aria-activedescendant", item.getAttribute("id") or "")
            if self.is_open:
                item.scrollIntoView(block="nearest")

    def item_clicked(self, event: Event):
        target = cast(Element, event.target)
        item = target.closest("[data-choice]")
        if item is not None and self.list.contains(item):
            self.choose(item)

    def choose(self, item: Element):
        if item.getAttribute("aria-disabled") == "true":
            return
        self._choose_value(item.getAttribute("data-value") or "")

    def _choose_value(self, value: str):
        before = self.values
        self.selection.choose(value)
        self._sync_selection()
        self.render_value()
        self.control.focus()
        if not self.multiple:
            self.close()
        if before != self.values:
            self.dispatchEvent(Event("input", bubbles=True))
            self.dispatchEvent(Event("change", bubbles=True))

    def keydown(self, event: KeyboardEvent):
        key = event.key
        if key == "ArrowDown" or key == "ArrowUp":
            event.preventDefault()
            if self.is_open:
                self.highlight(self.navigation.index + (1 if key == "ArrowDown" else -1))
            else:
                self.open()
                if key == "ArrowUp":
                    self.highlight(-1)
        elif key == "Escape":
            # A nested tooltip's document listener runs after this input handler.
            if self.is_open and self.panel.accepts_key(event):
                event.preventDefault()
                self.close()
        elif key == "Tab":
            self.close()
        elif self.is_open and (key == "Home" or key == "End"):
            event.preventDefault()
            self.highlight(0 if key == "Home" else -1)
        elif key == "Enter" and self.is_open:
            event.preventDefault()
            item = self.navigation.current()
            if item is not None:
                self.choose(item)
