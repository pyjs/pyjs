import asyncio
from typing import cast

import pytest
from pydantic import BaseModel

from pyjs import js
from pyjs.server import OperationError, OperationIssue
from pyjs.testing.choices import ChoiceOption, ChoiceView
from pyjs.testing.web import mount, wait_for_frames
from pyjs.tooling.browser import Browser
from pyjs.web.dom import document
from pyjs.web.domx import div, ref, tag
from pyjs.web.events import Event
from pyjs.web.html import HTMLElement, HTMLFormElement
from pyjs.web.network import FormData
from pyjs.web.ssr import render_html
from pyjs.web.ui import Widget
from pyjs.web.ui.choice import ChoiceField, ChoiceGroup, ChoiceItem
from pyjs.web.ui.combobox_field import ComboboxField
from pyjs.web.ui.model import ModelField, ModelForm, field_control, text_model_value
from pyjs.web.ui.select import Select
from tests.web.ui.serve import write_page


@js
class Deployment(BaseModel):
    region: str | None = None


@js
def regions():
    return ChoiceGroup("Europe", ChoiceItem("fra", "Frankfurt"),
                       ChoiceItem("ams", "Amsterdam", disabled=True))


@js
class RegionField(ModelField[Select]):
    def create_control(self, model: BaseModel) -> Select:
        return Select(regions(), label=self.label, name=self.name,
                      value=text_model_value(model, self.name))

    def read(self, picker: Select) -> str | None:
        return picker.value

    def update(self, picker: Select, model: BaseModel):
        value = text_model_value(model, self.name)
        picker.set_values([] if value is None else [value])

    def error_control(self, picker: Select) -> HTMLElement:
        return picker.control


@js
def region_options():
    return [regions()]


@js
class DeploymentForm(ModelForm[Deployment]):
    region = RegionField(label="Region")


@js
class SearchDeploymentForm(ModelForm[Deployment]):
    region = ComboboxField(options=region_options, label="Region")


@js
def labeled_choices():
    selection = DeploymentForm(Deployment(region="fra"))
    selection.element.setAttribute("data-test", "select-form")
    search = SearchDeploymentForm(Deployment(region="fra"))
    search.element.setAttribute("data-test", "search-form")
    return div(selection, search)


@js
def test_choice_model_fields_preserve_typed_drafts_and_error_descriptions():
    for form in [DeploymentForm(Deployment(region="fra")),
                 SearchDeploymentForm(Deployment(region="fra"))]:
        picker = cast(ChoiceField, field_control(form.get_field_element("region")))
        assert cast(Deployment, form.read_model()).region == "fra"
        form.set_model(Deployment())
        assert cast(Deployment, form.read_model()).region is None
        picker.select("fra")
        assert cast(Deployment, form.read_model()).region == "fra"
        picker.control.setAttribute("aria-describedby", "region-help")
        form.set_errors(OperationError([OperationIssue("Region is at capacity.", ["region"])]))
        assert picker.control.getAttribute("aria-invalid") == "true"
        description = picker.control.getAttribute("aria-describedby") or ""
        assert description.startswith("region-help model-error-")
        assert picker.value == "fra"
        form.clear_errors()
        assert picker.control.getAttribute("aria-describedby") == "region-help"
        assert picker.control.getAttribute("aria-invalid") is None


def test_choice_model_field_has_the_same_submission_key_before_hydration():
    form = DeploymentForm(Deployment(region="fra"))
    field = form.get_field_element("region")
    caption = field.children.item(0)
    picker = field_control(field)
    assert caption.tagName == "LABEL"
    assert caption.getAttribute("for") == picker.getAttribute("id")
    assert caption.children.length == 0
    assert field.children.item(1) is picker
    html = render_html(form.element)
    assert 'name="region" value="fra"' in html
    assert 'data-model-field="region"' in html
    assert 'aria-label="Region"' in html
    assert '>Region</label>' in html
    assert '<label ' in html


def test_empty_string_model_can_reset_an_unselected_combobox():
    class Settings(BaseModel):
        region: str = ""

    class SettingsForm(ModelForm[Settings]):
        region = ComboboxField(options=region_options)

    form = SettingsForm(Settings())
    assert form.read_model().region == ""
    form.set_model(Settings(region="fra"))
    assert form.read_model().region == "fra"
    form.set_model(Settings())
    assert form.read_model().region == ""
    assert 'data-values="[]"' in render_html(form.element)


@pytest.mark.pyjs_web
@js
async def test_choice_model_errors_focus_the_visible_control_without_losing_selection():
    test_choice_model_fields_preserve_typed_drafts_and_error_descriptions()
    select_form = DeploymentForm(Deployment(region="fra"))
    search_form = SearchDeploymentForm(Deployment(region="fra"))
    assert select_form.read_model().region == "fra"
    assert search_form.read_model().region == "fra"
    for form in [select_form, search_form]:
        mount(form.element)
        await wait_for_frames()
        picker = cast(ChoiceField, field_control(form.get_field_element("region")))
        assert FormData(form.element).get("region") == "fra"
        form.set_errors(OperationError([OperationIssue("Region is at capacity.", ["region"])]))
        assert document.activeElement is picker.control
        assert picker.control.getAttribute("aria-invalid") == "true"
        assert not picker.is_open
        form.set_model(Deployment())
        assert not FormData(form.element).has("region")
        form.clear_errors()
        assert picker.control.getAttribute("aria-describedby") is None
        picker.setAttribute("required", "")
        picker.control.blur()
        assert document.activeElement is not picker.control
        cast(HTMLFormElement, form.element).requestSubmit()
        assert document.activeElement is picker.control
        assert not picker.is_open


async def wait_for_both_choices(page):
    await page.wait_for("""(() => {
        const fields = document.querySelectorAll('[data-values]');
        return fields.length === 2 && Array.from(fields).every(field => field._initialized);
    })()""", "both choice controls hydrated")


def test_hydrated_choice_labels_and_validation_focus_visible_controls(tmp_path):
    async def scenario():
        path = write_page(tmp_path / "labels.html", labeled_choices)
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await wait_for_both_choices(page)
            for kind in ("select", "search"):
                scope = '[data-test="' + kind + '-form"]'
                assert await page.evaluate('document.querySelector(\'' + scope + ' label\').control === '
                    'document.querySelector(\'' + scope + ' [data-model-control]\')')
                await page.pointer_click(scope + " label")
                assert await page.evaluate('document.activeElement === '
                    'document.querySelector(\'' + scope + ' [role=combobox]\')')
                picker = ChoiceView(page, "Region", within=scope)
                await picker.choose("fra", options=[ChoiceOption("fra", "Frankfurt"),
                                                    ChoiceOption("ams", "Amsterdam", True)])
                assert await picker.selected_values() == ["fra"]
                await page.evaluate('''(() => {
                    const form = document.querySelector(''' + repr(scope) + ''');
                    const picker = form.querySelector('[data-model-control]');
                    form.onsubmit = event => event.preventDefault();
                    picker.set_values([]);
                    picker.setAttribute('required', '');
                    picker.control.blur();
                    form.requestSubmit();
                })()''')
                assert await page.evaluate('document.activeElement === '
                    'document.querySelector(\'' + scope + ' [role=combobox]\')')
                assert await page.evaluate('document.querySelector(\'' + scope +
                    ' [role=combobox]\').getAttribute("aria-expanded") === "false"')
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


@js
class RegionEditor(Widget):
    def __init__(self, name: str):
        super().__init__()
        self.form = ref(SearchDeploymentForm(Deployment()))
        self.form.element.append(tag("button", {"type": "submit"}, "Save"),
                                 tag("button", {"type": "reset"}, "Reset"))
        self.form.element.addEventListener("submit", self.save)
        self.form.element.addEventListener("reset", self.restore)
        self.add({"id": name}, self.form)

    def save(self, event: Event):
        event.preventDefault()
        draft = self.form.read_model()
        self.setAttribute("data-saved", draft.region or "")
        self.form.set_errors(OperationError([OperationIssue("Region unavailable", ["region"])]))

    def restore(self, event: Event):
        event.preventDefault()
        self.form.set_model(Deployment())
        self.form.clear_errors()


@js
def editor_pair():
    return div(RegionEditor("first"), RegionEditor("second"))


def test_same_form_hydrates_independent_controls(tmp_path):
    async def scenario():
        path = write_page(tmp_path / "pair.html", editor_pair)
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await wait_for_both_choices(page)
            for name in ("first", "second"):
                scope = "#" + name
                picker = ChoiceView(page, "Region", within=scope)
                await picker.choose("fra", options=[ChoiceOption("fra", "Frankfurt"),
                                                    ChoiceOption("ams", "Amsterdam", True)])
                await page.pointer_click(scope + " [type=submit]")
                assert await page.attribute(scope, "data-saved") == "fra"
                await page.wait_for_selector(scope + " [role=combobox]:focus[aria-invalid=true]")
            await page.pointer_click("#first [type=reset]")
            assert await ChoiceView(page, "Region", within="#first").selected_values() == []
            assert await page.attribute("#first [role=combobox]", "aria-invalid") is None
            assert await ChoiceView(page, "Region", within="#second").selected_values() == ["fra"]
            assert await page.attribute("#second [role=combobox]", "aria-invalid") == "true"
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())
