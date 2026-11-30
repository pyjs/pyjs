from typing import cast

from pyjs import js
from pyjs.web.dom import Element, HTMLCollection
from pyjs.web.domx import tw
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.html import HTMLElement
from pyjs.web.ui import Widget
from pyjs.web.ui.collection import keyboard_destination
from pyjs.web.ui.dropdown_menu import (
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
)


@js
class Menubar(Widget):
    def __init__(self, *menus: DropdownMenu):
        super().__init__()
        for index, menu in enumerate(menus):
            menu.trigger.setAttribute("tabindex", "0" if index == 0 else "-1")
        self.add(tw("flex h-10 items-center gap-1 rounded-md border border-slate-200 bg-white p-1"),
                 {"aria-label": "Application menu", "data-slot": "menubar", "role": "menubar"},
                 *menus)

    def menus(self) -> HTMLCollection[DropdownMenu]:
        return cast(HTMLCollection[DropdownMenu], self.children)

    def initialize(self):
        self.addEventListener("focusin", self.focused)
        self.addEventListener("keydown", self.keydown)
        # The panel moves into a portal when opened, outside the bar's event path.
        for panel in self.querySelectorAll(":scope > * > [role=menu]"):
            panel.addEventListener("keydown", self.keydown)

    def focused(self, event: Event):
        target = cast(Element, event.target)
        for menu in self.menus():
            menu.trigger.setAttribute("tabindex", "0" if menu.trigger.element is target else "-1")

    def keydown(self, event: KeyboardEvent):
        if event.defaultPrevented or event.key not in ("ArrowLeft", "ArrowRight", "Home", "End"):
            return
        target = cast(Element, event.target)
        triggers = [cast(HTMLElement, menu.trigger.element) for menu in self.menus()]
        for menu in self.menus():
            trigger = menu.trigger.element
            if not trigger.contains(target):
                if (not menu.content.contains(target) or event.key in ("Home", "End")
                        or not menu.content.accepts_key(event)):
                    continue
            destination = keyboard_destination(event.key, trigger, triggers, horizontal=True)
            if destination is None:
                return
            event.preventDefault()
            was_open = menu.is_open
            menu.close()
            destination.focus()
            if was_open:
                for neighbor in self.menus():
                    if neighbor.trigger.element is destination:
                        neighbor.open()
                        items = neighbor.item_elements()
                        if items:
                            items[0].focus()
                        break
            return


@js
def MenubarMenu(label: str, *items: DropdownMenuItem):
    trigger = DropdownMenuTrigger(label)
    trigger.setAttribute("data-slot", "menubar-trigger")
    trigger.setAttribute("role", "menuitem")
    content = DropdownMenuContent(*items)
    content.setAttribute("data-slot", "menubar-content")
    return DropdownMenu(trigger, content)


@js
def MenubarItem(value: str, *children):
    item = DropdownMenuItem(value, *children)
    item.setAttribute("data-slot", "menubar-item")
    return item


@js
def MenubarLabel(*children):
    label = DropdownMenuLabel(*children)
    label.setAttribute("data-slot", "menubar-label")
    return label


@js
def MenubarSeparator():
    separator = DropdownMenuSeparator()
    separator.setAttribute("data-slot", "menubar-separator")
    return separator
