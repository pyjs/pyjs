import pytest

from pyjs import js
from pyjs.web.dom import window
from pyjs.web.domx import button, input, tag, tw
from pyjs.web.ui.alert import Alert, AlertDescription, AlertTitle
from pyjs.web.ui.badge import Badge
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.separator import Separator
from pyjs.web.ui.skeleton import Skeleton
from tests.web.ui.browser import mount

pytestmark = pytest.mark.pyjs_web


@js
def test_action_cursors_follow_semantics_and_allow_overrides():
    icon = tag("span", "Add")
    action = button(icon)
    option = ChoiceItem("green", "Green")
    unavailable = ChoiceItem("red", "Red", disabled=True)
    field = input({"role": "combobox", "type": "text"})
    fixed = button(tw("cursor-grab"), "Drag")
    mount(action, option.element, unavailable.element, field, fixed)
    assert window.getComputedStyle(icon).getPropertyValue("cursor") == "pointer"
    assert window.getComputedStyle(option.element).getPropertyValue("cursor") == "pointer"
    assert window.getComputedStyle(unavailable.element).getPropertyValue("cursor") != "pointer"
    assert window.getComputedStyle(field).getPropertyValue("cursor") != "pointer"
    assert window.getComputedStyle(fixed).getPropertyValue("cursor") == "grab"
    action.setAttribute("disabled", "")
    assert window.getComputedStyle(icon).getPropertyValue("cursor") != "pointer"


@js
def test_foundation_widgets_render_variants_and_visual_dimensions():
    alert = Alert(AlertTitle("Problem"), AlertDescription("Try again."), variant="destructive")
    badge = Badge("Preview", variant="outline")
    separator = Separator()
    skeleton = Skeleton("12rem", "1rem")
    mount(alert, badge, separator, skeleton)

    assert alert.getAttribute("role") == "alert"
    assert alert.getAttribute("data-variant") == "destructive"
    assert badge.getAttribute("data-variant") == "outline"
    assert separator.getAttribute("data-orientation") == "horizontal"
    assert separator.getAttribute("role") == "none"
    assert skeleton.getAttribute("aria-hidden") == "true"

    bounds = skeleton.getBoundingClientRect()
    assert round(bounds.height) == 16
    assert round(bounds.width) == 192
