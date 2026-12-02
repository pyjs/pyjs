from collections.abc import Callable

from pyjs import JS, js
from pyjs.ui.floating import FloatingPosition, FloatingRect, place_floating
from pyjs.web.dom import DOMRect, Element, ResizeObserver, document, window
from pyjs.web.domx import tw
from pyjs.web.events import Event
from pyjs.web.html import HTMLDialogElement
from pyjs.web.ui import Widget
from pyjs.web.ui.styles import Stylesheet


@js
def ensure_floating_styles():
    if document.head.querySelector("style[data-floating-panel-reset]") is not None:
        return
    stylesheet = Stylesheet('''
@layer base {
  :where([data-floating-panel]) {
    color: inherit;
    background-color: transparent;
    overflow: visible;
    width: auto;
    height: auto;
    border: 0;
    padding: 0;
  }
  :where([data-floating-panel][data-constrained]) { overflow: auto; }
}
''')
    stylesheet.setAttribute("data-floating-panel-reset", "")
    document.head.append(stylesheet)


@js
def floating_rect(rect: DOMRect) -> FloatingRect:
    return FloatingRect(rect.left, rect.top, rect.width, rect.height)


@js
def event_within(event: Event, *elements: Element) -> bool:
    # A handler may remove its target before the event reaches document.
    # The dispatch path preserves whether that interaction began inside.
    path = event.composedPath()
    # DOM ownership uses identity even if a subclass defines value equality.
    for target in path:
        for element in elements:
            if target is element:
                return True
        # Portalled children still belong to the popup containing their anchor,
        # including when that child closed during this dispatch.
        if isinstance(target, FloatingPanel):
            anchor: Element | None = target.anchor
            while anchor is not None:
                for element in elements:
                    if anchor is element:
                        return True
                anchor = anchor.anchor if isinstance(anchor, FloatingPanel) else anchor.parentElement
    return False


@js
class FloatingPanel(Widget):
    """Anchored top-layer content; owns viewport constraints and open-time listeners."""

    anchor: Element
    observer: ResizeObserver
    container: Element
    on_close: Callable[[], None] | None
    side: str
    align: str
    side_offset: int
    align_offset: int

    def __init__(self, *children):
        super().__init__()
        self.add(
            tw("fixed z-50"),
            {
                "data-floating-panel": "",
                "data-state": "closed",
                "popover": "manual",
                "style": (
                    "position: fixed; inset: auto; margin: 0; left: 0px; top: 0px; "
                    "z-index: 50; display: none; visibility: hidden"
                ),
            },
            *children,
        )

    def open_from(self, owner: Element, anchor: Element,
                  on_close: Callable[[], None] | None = None) -> FloatingPosition:
        return self.open(
            anchor,
            side=owner.getAttribute("data-side") or "bottom",
            align=owner.getAttribute("data-align") or "start",
            side_offset=int(owner.getAttribute("data-side-offset") or "4"),
            align_offset=int(owner.getAttribute("data-align-offset") or "0"),
            on_close=on_close,
        )

    def open(
        self,
        anchor: Element,
        side: str = "bottom",
        align: str = "start",
        side_offset: int = 4,
        align_offset: int = 0,
        *,
        on_close: Callable[[], None] | None = None,
    ) -> FloatingPosition:
        if self.getAttribute("data-state") == "open":
            self.close()
        self.anchor = anchor
        self.side = side
        self.align = align
        self.side_offset = side_offset
        self.align_offset = align_offset
        self.on_close = on_close
        # A body portal outside a modal's DOM remains inert even at a high z-index.
        ensure_floating_styles()
        container = anchor.closest("dialog:modal")
        if container is None:
            # A body's portal would bypass the layout's delegated link handler.
            container = anchor.closest("[data-popup-container]") or document.body
        self.container = container
        container.append(self)
        self.style.display = "block"
        self.style.visibility = "hidden"
        self.observer = ResizeObserver(self.reposition)
        self.setAttribute("data-state", "open")
        _open_panels.append(self)
        try:
            self.showPopover()
            position = self.reposition()
        except Exception:
            self.close()
            raise
        self.observer.observe(anchor)
        self.observer.observe(self)
        if isinstance(container, HTMLDialogElement):
            container.addEventListener("close", self)
        self.addEventListener("toggle", self)
        document.addEventListener("scroll", self, capture=True, passive=True)
        window.addEventListener("resize", self)
        visual = window.visualViewport
        if visual is not None:
            visual.addEventListener("resize", self)
            visual.addEventListener("scroll", self)
        return position

    def accepts_key(self, event: Event) -> bool:
        # Document listeners run in registration order. Only the newest panel
        # handles a key; defaultPrevented keeps its close from exposing another
        # handler to the same event after this panel has left the stack.
        return not event.defaultPrevented and bool(_open_panels) and _open_panels[-1] is self

    def reposition(self) -> FloatingPosition:
        # Measure intrinsic size, not the previous viewport's size constraint.
        # That temporary expansion can clamp a scrolled list back to zero.
        scroll_top = self.scrollTop
        scroll_left = self.scrollLeft
        self.style.removeProperty("max-width")
        self.style.removeProperty("max-height")
        visual = window.visualViewport
        viewport = FloatingRect(0, 0, window.innerWidth, window.innerHeight)
        if visual is not None:
            viewport = FloatingRect(visual.offsetLeft, visual.offsetTop,
                                    visual.width, visual.height)
        anchor = floating_rect(self.anchor.getBoundingClientRect())
        self.style.setProperty("--floating-anchor-width", str(anchor.width) + "px")
        position = place_floating(
            anchor,
            floating_rect(self.getBoundingClientRect()), viewport,
            self.side, self.align, self.side_offset, self.align_offset,
            rtl=window.getComputedStyle(self.anchor).getPropertyValue("direction") == "rtl",
        )
        self.style.left = str(position.left) + "px"
        self.style.top = str(position.top) + "px"
        self.style.setProperty("--floating-available-width", str(position.available_width) + "px")
        self.style.setProperty("--floating-available-height", str(position.available_height) + "px")
        self.style.setProperty("max-width", "var(--floating-available-width)")
        self.style.setProperty("max-height", "var(--floating-available-height)")
        self.style.visibility = ("visible" if position.available_height > 0
                                 and position.available_width > 0 else "hidden")
        self.toggleAttribute("data-constrained", self.scrollHeight > self.clientHeight
                             or self.scrollWidth > self.clientWidth)
        self.scrollTop = scroll_top
        self.scrollLeft = scroll_left
        self.setAttribute("data-side", position.side)
        self.setAttribute("data-align", self.align)
        return position

    def handleEvent(self, event: Event):
        if event.type == "close":
            if isinstance(self.container, HTMLDialogElement) and self.container.open:
                # showModal() can reopen the dialog above its popup before
                # the queued close event is dispatched.
                self.hidePopover()
                self.showPopover()
            else:
                self.close()
        elif event.type == "toggle":
            if not self.matches(":popover-open"):
                self.close()
        else:
            self.reposition()

    def disconnected(self):
        if self.getAttribute("data-state") != "open":
            return
        self.setAttribute("data-state", "closed")
        # list.remove would invoke application-defined __eq__ methods.
        for index, panel in enumerate(_open_panels):
            if panel is self:
                del _open_panels[index]
                break
        self.observer.disconnect()
        self.container.removeEventListener("close", self)
        self.removeEventListener("toggle", self)
        document.removeEventListener("scroll", self, capture=True)
        window.removeEventListener("resize", self)
        visual = window.visualViewport
        if visual is not None:
            visual.removeEventListener("resize", self)
            visual.removeEventListener("scroll", self)
        if self.on_close is not None:
            self.on_close()

    def close(self):
        if self.getAttribute("data-state") == "open":
            self.hidePopover()
        self.style.display = "none"
        # Removing the portal notifies its owner, which may reattach it at home.
        self.remove()
        if not self.isConnected and self.getAttribute("data-state") == "open":
            # A failed open in a detached tree has no disconnect callback.
            self.disconnected()


_open_panels: JS[list[FloatingPanel]] = []
