"""A searchable string field for ModelForm."""

from collections.abc import Callable

from pydantic import BaseModel

from pyjs import js, nojs
from pyjs.web.dom import Element
from pyjs.web.html import HTMLElement
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox
from pyjs.web.ui.model import ModelField, text_model_value


@js
class ComboboxField(ModelField[Combobox]):
    """Call options for each form so rich option elements have a single owner."""

    def __init__(self, *, options: Callable[[], list[ChoiceItem | Element]],
                 label: str = "", name: str = "", required: bool = False,
                 nullable: bool = False):
        super().__init__(label, name=name, required=required, nullable=nullable)
        self.options = options

    @nojs
    def javascript_options(self):
        return {**super().javascript_options(), "options": self.options}

    def selection(self, model: BaseModel) -> str | None:
        value = text_model_value(model, self.name)
        return value if self.nullable else value or None

    def create_control(self, model: BaseModel) -> Combobox:
        return Combobox(*self.options(), name=self.name, label=self.label,
                        required=self.required, value=self.selection(model))

    def read(self, control: Combobox) -> str | None:
        return control.value if self.nullable else control.value or ""

    def update(self, control: Combobox, model: BaseModel):
        value = self.selection(model)
        control.set_values([] if value is None else [value])

    def error_control(self, control: Combobox) -> HTMLElement:
        return control.input
