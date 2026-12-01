import pytest

from pyjs import js
from pyjs.testing.web import mount, wait_for_frames
from pyjs.web.domx import form, tag
from pyjs.web.events import Event
from pyjs.web.network import FormData
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox

pytestmark = pytest.mark.pyjs_web


@js
class CancelReset:
    def handleEvent(self, event: Event):
        event.preventDefault()


@js
async def test_cancelled_reset_and_reparented_form_keep_selection():
    picker = Combobox(ChoiceItem("a", "A"), ChoiceItem("b", "B"),
                      label="Choice", name="choice", value="a")
    first = form(picker)
    second = form()
    mount(first, second)
    picker.select("b")
    # A listener registered after the control still has the right to cancel.
    first.addEventListener("reset", CancelReset(), once=True)
    first.reset()
    await wait_for_frames()
    assert picker.value == "b"
    assert FormData(first).get("choice") == "b"
    second.append(picker)
    first.reset()
    await wait_for_frames()
    assert picker.value == "b"
    assert not FormData(first).has("choice")
    assert FormData(second).get("choice") == "b"
    second.reset()
    await wait_for_frames()
    assert picker.value == "a"
    assert picker.input.value == "A"


@js
async def test_disabled_fieldset_legend_exception_and_remount():
    picker = Combobox(ChoiceItem("a", "A"), label="Choice", name="choice", value="a")
    legend = tag("legend", picker)
    group = tag("fieldset", {"disabled": ""}, legend)
    owner = form(group)
    mount(owner)
    await wait_for_frames()
    assert FormData(owner).get("choice") == "a"
    assert not picker.control.hasAttribute("disabled")
    group.append(picker)
    await wait_for_frames()
    assert not FormData(owner).has("choice")
    assert picker.control.hasAttribute("disabled")
    legend.append(picker)
    await wait_for_frames()
    assert FormData(owner).get("choice") == "a"
    assert not picker.control.hasAttribute("disabled")
    picker.open()
    picker.remove()
    assert not picker.is_open
    owner.append(picker)
    await wait_for_frames()
    assert FormData(owner).get("choice") == "a"
