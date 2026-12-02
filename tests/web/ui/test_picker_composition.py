import asyncio

from pyjs import js
from pyjs.javascript.source import compile_source
from pyjs.javascript.transpiler import bundle
from pyjs.testing.choices import ChoiceOption, ChoiceView
from pyjs.tooling.browser import Browser
from pyjs.web.domx import a, button, form, input, ref
from pyjs.web.events import Event
from pyjs.web.ssr import render_html
from pyjs.web.ui import Widget
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox, MultiCombobox
from pyjs.web.ui.dialog import DialogContent, DialogHeader, DialogTitle
from pyjs.web.ui.select import Select
from tests.web.ui.serve import serve_directory, write_page
from tests.web.ui.test_collection import RichChoice


@js
class PickerFixture(Widget):
    def __init__(self):
        super().__init__()
        self.picker = ref(Combobox(RichChoice("one", "One"), RichChoice("two", "Two"), label="Environment"))
        self.dialog = ref(DialogContent("Choose an environment",
            DialogHeader(DialogTitle("Choose an environment")), self.picker))
        self.trigger = ref(button({"data-open-picker": ""}, "Choose"))
        self.add(self.trigger, self.dialog)

    def initialize(self):
        self.trigger.addEventListener("click", self.open)
        self.setAttribute("data-ready", "")

    def open(self, event: Event):
        self.dialog.show_modal()


@js
def picker_page():
    return PickerFixture()


@js
def form_page():
    return form(
        Select(ChoiceItem("key,one", "One"), label="Single", name="single", value="key,one"),
        Combobox(ChoiceItem("key,two", "Two"), ChoiceItem("other", "Other"),
                 label="Search", name="search", value="key,two"),
        MultiCombobox(ChoiceItem("a", "A"), ChoiceItem("b,c", "B"), label="Many",
                      name="many", values=["a", "b,c"]),
        button({"type": "submit"}, "Save"),
    )


@js
def draft_page():
    return form(
        Combobox(ChoiceItem("a", "Alice"), ChoiceItem("b1", "Bob"), ChoiceItem("b2", "Bob"),
                 label="Reviewer", name="reviewer", value="b2"),
        button({"type": "button"}, "Next"),
    )


def test_single_search_displays_the_key_that_will_be_submitted(tmp_path):
    async def scenario():
        path = write_page(tmp_path / "draft.html", draft_page)
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for("document.querySelector('[name=reviewer]')?._initialized", "picker hydration")
            field = '[role="combobox"]'
            submission = 'new FormData(document.querySelector("form")).get("reviewer")'
            for action in ("Escape", "Tab", "outside focus", "outside click"):
                await page.pointer_click(field)
                await page.press("a", ctrl=True)
                await page.insert_text("Alice")
                if action == "outside focus":
                    await page.evaluate("document.querySelector('form > button').focus()")
                elif action == "outside click":
                    await page.pointer_click("form > button")
                else:
                    await page.press(action)
                assert await page.attribute(field, "aria-expanded") == "false", action
                assert await page.evaluate("document.querySelector('[role=combobox]').value") == "Bob", action
                assert await page.evaluate(submission) == "b2", action
            await page.pointer_click(field)
            await page.press("a", ctrl=True)
            await page.insert_text("Bob")
            assert await page.evaluate("document.querySelectorAll('[role=option]:not([hidden])').length") == 2
            await page.press("Enter")
            assert await page.evaluate(submission) == "b2"
            await page.pointer_click(field)
            await page.press("a", ctrl=True)
            await page.insert_text("Ali")
            await page.press("Enter")
            assert await page.evaluate(submission) == "a"
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())


def test_form_hydration_preserves_submission_and_uncommitted_search(tmp_path):
    source, css = bundle(form_page, include_main=True, call_main=False)
    path = tmp_path / "form.html"
    path.write_text('<!doctype html><style>' + css + '</style>' + render_html(form_page()))

    async def scenario():
        async with Browser() as browser:
            field = '[name=search] input'
            save = 'button[type=submit]'
            values = 'Array.from(new FormData(document.querySelector("form")).entries())'
            expected = [["single", "key,one"], ["search", "key,two"],
                        ["many", "a"], ["many", "b,c"]]
            page = await browser.new_page()
            for action in ("save", "enter", "tab", "leave-before-hydration"):
                await page.navigate(path.as_uri() + "?" + action)
                assert await page.evaluate(values) == expected
                await page.pointer_click(field)
                await page.press("a", ctrl=True)
                await page.insert_text("Other")
                if action == "leave-before-hydration":
                    await page.evaluate('document.querySelector("button[type=submit]").focus()')
                await page.evaluate(source)
                await page.wait_for('document.querySelector("multi-combobox")?._initialized',
                                    "form hydration")
                assert await page.evaluate(values) == expected
                assert await page.evaluate('document.querySelectorAll("input[type=hidden]:enabled").length') == 0
                label = 'document.querySelector("[name=search] input").value'
                if action == "leave-before-hydration":
                    assert await page.evaluate(label) == "Two"
                else:
                    assert await page.evaluate(label) == "Other"
                await page.evaluate('''document.querySelector("form").onsubmit = event => {
                    event.preventDefault();
                    window.saved = [document.querySelector("[name=search] input").value,
                                    new FormData(event.target).get("search")];
                }''')
                if action == "enter":
                    await page.press("Enter")
                    assert await page.evaluate("window.saved === undefined")
                    assert await page.evaluate(values) == [expected[0], ["search", "other"], *expected[2:]]
                elif action == "tab":
                    await page.press("Tab")
                    assert await page.evaluate(label) == "Two"
                await page.pointer_click(save)
                assert await page.evaluate("window.saved") == (
                    ["Other", "other"] if action == "enter" else ["Two", "key,two"]), action
                await page.evaluate('document.querySelector("form").reset()')
                assert await page.evaluate(label) == "Two"
                assert await page.evaluate(values) == expected
                assert not page.exceptions, page.exceptions

    asyncio.run(scenario())


def test_removed_choices_release_global_listeners_and_detached_trees(tmp_path):
    path = write_page(tmp_path / 'retention.html', form_page)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for('document.querySelector("multi-combobox")?._initialized',
                                'form hydration')
            await page.evaluate('document.querySelector("form").remove(); window.fields = []')
            for _ in range(3):
                await page.evaluate('''(() => {
                    const fixture = importModule('tests.web.ui.test_picker_composition').form_page;
                    for (let i = 0; i < 10; i++) {
                        const owner = fixture(); document.body.append(owner);
                        for (const field of owner.querySelectorAll('[data-values]')) {
                            fields.push(new WeakRef(field));
                            field.control.click();
                        }
                        owner.remove();
                    }
                })()''')
                await page.wait_for_frames()
                await page.session.send('HeapProfiler.collectGarbage')
                assert await page.evaluate('fields.filter(ref => ref.deref()).length') == 0

            # Verify the probe detects a reachable detached field, then releases
            # it after the explicit owner is removed in a separate browser task.
            await page.evaluate('''(() => {
                const owner = importModule('tests.web.ui.test_picker_composition').form_page();
                document.body.append(owner);
                window.pinned = owner.firstElementChild;
                fields.push(new WeakRef(pinned)); owner.remove();
            })()''')
            await page.wait_for_frames()
            await page.session.send('HeapProfiler.collectGarbage')
            assert await page.evaluate('fields.filter(ref => ref.deref()).length') == 1
            await page.evaluate('delete window.pinned')
            await page.session.send('HeapProfiler.collectGarbage')
            assert await page.evaluate('fields.filter(ref => ref.deref()).length') == 0
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())


@js
class RestoredChoice(Combobox):
    def formStateRestoreCallback(self, state: str, mode: str):
        super().formStateRestoreCallback(state, mode)
        self.setAttribute('data-restored', mode)


@js
def history_page():
    return form(input({'name': 'native', 'value': 'initial'}),
        Select(ChoiceItem('one', 'One'), ChoiceItem('two,comma', 'Two'),
               label='Single', name='single', value='one'),
        RestoredChoice(ChoiceItem('one', 'One'), ChoiceItem('two,comma', 'Two'),
                       label='Project', name='project', value='one'),
        MultiCombobox(ChoiceItem('one', 'One'), ChoiceItem('two,comma', 'Two'),
                       label='Many', name='many', values=['one']),
        a({'href': '/away.html'}, 'Next'))


def test_browser_history_restores_custom_and_ordinary_fields_after_hydration(tmp_path):
    source, css = bundle(history_page, include_main=True, call_main=False)
    # Chromium may reuse the original response on history traversal. Vary the
    # available options before upgrade to model a catalog change on return.
    prepare = """window.documentToken = Math.random();
        if (sessionStorage.removed) {
            document.querySelectorAll('[data-value="two,comma"]').forEach(row => row.remove());
        }"""
    (tmp_path / 'index.html').write_text('<!doctype html><style>' + css + '</style>' +
        render_html(history_page()) + '<script>' + prepare + '</script><script>' + source + '</script>')
    (tmp_path / 'away.html').write_text('<!doctype html><p>Away</p>')

    async def scenario(origin):
        # A retained BFCache document would bypass the browser's form-state
        # restoration entirely and conceal SSR/hydration identity mistakes.
        async with Browser(extra_arguments=['--disable-features=BackForwardCache']) as browser:
            page = await browser.new_page(origin)
            await page.wait_for('document.querySelector("restored-choice")?._initialized', 'hydration')
            token = await page.evaluate('documentToken')
            options = [ChoiceOption('one', 'One'), ChoiceOption('two,comma', 'Two')]
            await ChoiceView(page, 'Single').choose('two,comma', options=options)
            await ChoiceView(page, 'Project').choose('two,comma', options=options)
            await ChoiceView(page, 'Many').choose('two,comma', options=options,
                                                 selected=['one', 'two,comma'])
            await page.fill('[name=native]', 'Edited ordinary input')
            values = 'Array.from(new FormData(document.querySelector("form")).entries())'
            expected = [['native', 'Edited ordinary input'], ['single', 'two,comma'],
                        ['project', 'two,comma'],
                        ['many', 'one'], ['many', 'two,comma']]
            assert await page.evaluate(values) == expected
            loaded = asyncio.Event()
            page.session.listen("Page.loadEventFired", lambda event: loaded.set())
            for removed in (False, True):
                loaded.clear()
                await page.pointer_click('a')
                await asyncio.wait_for(loaded.wait(), 10)
                assert await page.evaluate('location.pathname') == '/away.html'
                if removed:
                    await page.evaluate('sessionStorage.removed = "yes"')
                loaded.clear()
                await page.evaluate('history.back()')
                await asyncio.wait_for(loaded.wait(), 10)
                await page.wait_for('document.querySelector("restored-choice")?._initialized', 'restored page')
                await page.wait_for_frames()
                assert await page.evaluate('documentToken') != token
                assert await page.attribute('restored-choice', 'data-restored') == 'restore'
                assert await page.evaluate('document.querySelector(\'[data-value="two,comma"]\') === null') == removed
                assert await page.evaluate(values) == (
                    [['native', 'Edited ordinary input'], ['many', 'one']] if removed else expected)
                assert await page.evaluate(
                    'document.querySelector("restored-choice").input.value') == ('' if removed else 'Two')
                assert await page.evaluate('''Array.from(document.querySelectorAll(
                    'multi-combobox [data-slot=combobox-chip]')).map(
                        chip => chip.firstChild.textContent)''') == (['One'] if removed else ['One', 'Two'])
                assert await page.evaluate('document.querySelector("pyjs-select").display.textContent') == (
                    'Select an option' if removed else 'Two')
                token = await page.evaluate('documentToken')
            assert not page.exceptions, page.exceptions
    with serve_directory(tmp_path) as origin:
        asyncio.run(scenario(origin))


def test_form_attributes_and_external_label_follow_the_live_control(tmp_path):
    path = write_page(tmp_path / 'form.html', form_page)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for('document.querySelector("multi-combobox")?._initialized',
                                'form hydration')
            await page.evaluate('''(() => {
                const field = document.querySelector('pyjs-select');
                field.id = 'project';
                field.setAttribute('name', 'renamed');
                const label = document.createElement('label');
                label.htmlFor = field.id;
                label.textContent = 'Choose a project';
                document.body.append(label);
            })()''')
            values = 'Array.from(new FormData(document.querySelector("form")).entries())'
            assert await page.evaluate(values) == [
                ['renamed', 'key,one'], ['search', 'key,two'], ['many', 'a'], ['many', 'b,c']]
            await page.pointer_click('label[for=project]')
            assert await page.evaluate('document.activeElement === document.querySelector("#project button")')
            await page.evaluate('''(() => {
                const field = document.getElementById('project');
                field.set_values([]);
                field.setAttribute('required', '');
            })()''')
            assert not await page.evaluate('document.querySelector("form").checkValidity()')
            assert await page.evaluate('document.querySelector("#project button").getAttribute("aria-required")') == 'true'
            await page.evaluate('document.getElementById("project").removeAttribute("required")')
            assert await page.evaluate('document.querySelector("form").checkValidity()')
            assert await page.evaluate('document.querySelector("#project button").getAttribute("aria-required")') == 'false'
            await page.evaluate('''(() => {
                const owner = document.createElement('form');
                owner.id = 'other';
                document.body.append(owner);
                const field = document.getElementById('project');
                field.setAttribute('form', owner.id);
            })()''')
            await ChoiceView(page, 'Single').choose('key,one',
                options=[ChoiceOption('key,one', 'One')])
            assert await page.evaluate(values) == [['search', 'key,two'], ['many', 'a'], ['many', 'b,c']]
            assert await page.evaluate('Array.from(new FormData(document.getElementById("other")).entries())') == [['renamed', 'key,one']]
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_hydrated_modal_picker_accepts_real_pointer_selection(tmp_path):
    path = write_page(tmp_path / "picker.html", picker_page)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page()
            # Headless windows have no OS activation; emulate it for focus events.
            await page.session.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
            for width in (1280, 360):
                await page.set_viewport(width, 800)
                await page.navigate(path.as_uri())
                await page.wait_for_selector("[data-ready]")
                await page.pointer_click("[data-open-picker]")
                picker = ChoiceView(page, "Environment")
                await picker.choose("two", options=[ChoiceOption("one", "One"),
                                                     ChoiceOption("two", "Two")])
                assert await page.evaluate('document.querySelector("dialog").open')
                assert not await page.evaluate('Boolean(document.querySelector(":popover-open"))')
                assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_geometry_and_collection_helpers_exclude_unused_behavior():
    with compile_source('''
        from pyjs.ui.floating import FloatingRect, place_floating

        def main() -> int:
            return place_floating(FloatingRect(0, 0, 10, 10),
                                  FloatingRect(0, 0, 20, 20)).left
    ''') as built:
        assert "pyjs.ui.floating" in built.module_names
        assert not any(name.startswith("pyjs.web.") for name in built.module_names)
        assert "ResizeObserver" not in built.javascript

    with compile_source('''
        from pyjs.web.domx import div
        from pyjs.web.ui.collection import ListNavigation, filter_items

        def main() -> int:
            return len(ListNavigation([div("Choice")]).available())
    ''') as built:
        collection = built.sources["pyjs.web.ui.collection"]
        assert "available()" in collection
        assert "highlight(" not in collection
        assert "current(" not in collection
        assert "filter_items(" not in collection
        assert "pyjs.web.ui.floating" not in built.module_names
        assert "pyjs.web.ui.dialog" not in built.module_names

    with compile_source('''
        from pyjs.web.dom import document
        from pyjs.web.ui.command import Command, CommandItem

        def main():
            document.body.append(Command(CommandItem("open", "Open")))
    ''') as built:
        assert "pyjs.web.ui.collection" in built.module_names
        assert "pyjs.web.ui.dialog" not in built.module_names
        assert "pyjs.web.ui.floating" not in built.module_names
