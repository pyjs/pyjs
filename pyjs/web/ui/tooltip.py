from pyjs import js
from pyjs.ui.floating import FloatingPosition
from pyjs.web.dom import Element, document
from pyjs.web.domx import ProxyElement, button, ref, require_element, tw
from pyjs.web.events import Event, KeyboardEvent
from pyjs.web.ui import Widget
from pyjs.web.ui.floating import FloatingPanel


@js
class TooltipTrigger(ProxyElement):
    def __init__(self, *children):
        self.element = button(
            tw(
                "inline-flex size-9 items-center justify-center rounded-md border "
                "border-slate-300 bg-white text-sm font-medium text-slate-950 shadow-sm "
                "hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 "
                "focus-visible:ring-slate-400"
            ),
            {"data-slot": "tooltip-trigger", "type": "button"},
            *children,
        )


@js
class TooltipContent(FloatingPanel):
    def __init__(self, *children):
        super().__init__(
            tw(
                "pointer-events-none max-w-64 rounded-md bg-slate-950 px-3 py-1.5 "
                "text-xs text-white shadow-md"
            ),
            {"data-slot": "tooltip-content", "role": "tooltip"},
            *children,
        )


@js
class Tooltip(Widget):
    """Describe a control, optionally using a focusable anchor inside it."""

    def __init__(
        self,
        trigger: Element | ProxyElement,
        content: TooltipContent,
        *,
        anchor: Element | None = None,
        side: str = "top",
        align: str = "center",
        side_offset: int = 4,
    ):
        super().__init__()
        self.content = ref(content)
        self.setAttribute("data-side", side)
        self.setAttribute("data-align", align)
        self.setAttribute("data-side-offset", str(side_offset))

        root = trigger.element if isinstance(trigger, ProxyElement) else trigger
        target = root if anchor is None else anchor
        if not root.contains(target):
            raise ValueError("The tooltip anchor must belong to its control")
        self.add(tw("inline-block"), {"data-slot": "tooltip", "data-state": "closed"},
                 trigger, self.content)
        content_id = self.content.getAttribute("id")
        if content_id is None:
            content_id = self.content.get_component_id() + "-content"
            self.content.setAttribute("id", content_id)
        ids: list[str] = []
        for existing_id in (target.getAttribute("aria-describedby") or "").split():
            if existing_id != content_id and existing_id not in ids:
                ids.append(existing_id)
        ids.append(content_id)
        target.setAttribute("aria-describedby", " ".join(ids))
        owners = (target.getAttribute("data-tooltip-for") or "").split()
        owners.append(self.get_component_id())
        target.setAttribute("data-tooltip-for", " ".join(owners))

    def initialize(self):
        # Other controls can share the description, and a composite can own
        # the button's hydration ID. Recover the exact constructor argument.
        self.anchor = require_element(self, '[data-tooltip-for~="' + self.get_component_id() + '"]')
        self.is_open = False
        self.is_hovered = False
        self.has_focus = False
        anchor = self.anchor
        anchor.addEventListener("mouseenter", self.mouse_entered)
        anchor.addEventListener("mouseleave", self.mouse_left)
        anchor.addEventListener("focus", self.focused)
        anchor.addEventListener("blur", self.blurred)
        anchor.addEventListener("click", self.clicked)

    def handleEvent(self, event: KeyboardEvent):
        if event.key == "Escape" and self.content.accepts_key(event):
            event.preventDefault()
            self.close()

    def open(self) -> FloatingPosition:
        position = self.content.open_from(self, self.anchor, on_close=self.close)
        self.is_open = True
        self.setAttribute("data-state", "open")
        document.addEventListener("keydown", self)
        return position

    def close(self):
        if not self.is_open:
            return
        document.removeEventListener("keydown", self)
        self.is_open = False
        self.content.close()
        # A hidden description still has to be in the tree for aria-describedby.
        self.append(self.content)
        self.setAttribute("data-state", "closed")

    def mouse_entered(self, event: Event):
        self.is_hovered = True
        if not self.is_open:
            self.open()

    def mouse_left(self, event: Event):
        self.is_hovered = False
        if not self.has_focus:
            self.close()

    def focused(self, event: Event):
        self.has_focus = True
        if not self.is_open:
            self.open()

    def blurred(self, event: Event):
        self.has_focus = False
        if not self.is_hovered:
            self.close()

    def clicked(self, event: Event):
        self.close()

    def disconnected(self):
        self.close()
