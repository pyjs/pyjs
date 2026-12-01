import pytest

from pyjs import js
from pyjs.testing.web import mount, wait_for_frames
from pyjs.web.domx import CustomElement, button, form, ref, tag
from pyjs.web.html import HTMLFormElement, ValidityStateFlags
from pyjs.web.network import FormData

pytestmark = pytest.mark.pyjs_web


@js
class FormValueBase(CustomElement):
    formAssociated = True


@js
class FormChoiceFixture(FormValueBase):
    def __init__(self):
        super().__init__()
        self.setAttribute("name", "choice")
        self.control = ref(button({"type": "button"}, "Choose"))
        self.append(self.control)

    def initialize(self):
        self.internals = self.attachInternals()
        self.choose()

    def choose(self):
        values = FormData()
        values.append("choice", "a")
        values.append("choice", "b,comma")
        self.internals.setFormValue(values)

    def formAssociatedCallback(self, owner: HTMLFormElement | None):
        self.setAttribute("data-associated", "true" if owner is not None else "false")

    def formDisabledCallback(self, disabled: bool):
        self.setAttribute("data-disabled", "true" if disabled else "false")

    def formResetCallback(self):
        self.internals.setFormValue("reset")

    def formStateRestoreCallback(self, state: str, mode: str):
        self.internals.setFormValue(state)


@js
async def test_native_form_values_reset_disabling_and_validation():
    field = FormChoiceFixture()
    group = tag("fieldset", field)
    owner = form(group)
    mount(owner)
    await wait_for_frames()
    assert field.getAttribute("data-associated") == "true"
    assert FormData(owner).getAll("choice") == ["a", "b,comma"]

    group.setAttribute("disabled", "")
    assert field.getAttribute("data-disabled") == "true"
    assert not FormData(owner).has("choice")
    group.removeAttribute("disabled")
    assert field.getAttribute("data-disabled") == "false"
    assert FormData(owner).getAll("choice") == ["a", "b,comma"]

    field.internals.setValidity(ValidityStateFlags(valueMissing=True),
                                "Choose an option", field.control)
    assert not owner.checkValidity()
    field.internals.setValidity(ValidityStateFlags())
    assert owner.checkValidity()
    owner.reset()
    assert FormData(owner).get("choice") == "reset"
    field.formStateRestoreCallback("restored", "restore")
    assert FormData(owner).get("choice") == "restored"
    field.remove()
    assert field.getAttribute("data-associated") == "false"
