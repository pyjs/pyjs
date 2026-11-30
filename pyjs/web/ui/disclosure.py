from pyjs import js
from pyjs.web.dom import Element


@js
def set_disclosure(root: Element, trigger: Element, content: Element, open: bool):
    state = "open" if open else "closed"
    root.setAttribute("data-state", state)
    trigger.setAttribute("aria-expanded", "true" if open else "false")
    trigger.setAttribute("data-state", state)
    content.setAttribute("data-state", state)
    content.setAttribute("style", "display: block" if open else "display: none")
