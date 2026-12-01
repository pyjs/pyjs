import asyncio

import pytest

from examples.components.choice_composition import choice_page
from pyjs.testing.android_browser import AndroidBrowser
from pyjs.testing.choices import ChoiceOption, ChoiceView
from pyjs.tooling.browser import Browser
from tests.web.ui.serve import serve_directory, write_page

PROJECTS = [ChoiceOption("atlas", "Atlas"), ChoiceOption("willow", "Willow", True),
            ChoiceOption("cedar", "Cedar")]


@pytest.fixture(scope="module")
def choice_document(tmp_path_factory):
    root = tmp_path_factory.mktemp("choice-composition")
    return write_page(root / "index.html", choice_page)


async def open_example(browser, path, *, width=1280):
    page = await browser.new_page()
    await page.set_viewport(width, 900)
    await page.session.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
    await page.navigate(path.as_uri())
    await page.wait_for_selector("[data-ready]")
    picker = ChoiceView(page, "Project")
    await picker.activate("[data-slot=dialog-trigger]")
    await picker.open()
    return page, picker


def test_rich_picker_recovers_without_losing_search_or_focus(choice_document, tmp_path):
    async def scenario():
        async with Browser() as browser:
            page, picker = await open_example(browser, choice_document)
            await picker.expect_placement("bottom")
            await picker.choose("cedar", options=PROJECTS)
            assert await picker.selected_values() == ["cedar"]
            await picker.open()
            await page.press("a", ctrl=True)
            await page.insert_text("atl")
            assert await picker.options() == PROJECTS[:1]
            assert await picker.groups() == ["Production"]
            for state in ("loading", "failed"):
                # Simulate a request finishing while the user retains keyboard focus.
                await page.evaluate("document.querySelector('project-picker')."
                                    f"{state}(new Event('request'))")
                assert await picker.focused_query() == "atl"
                assert await picker.options() == PROJECTS[:1]
            await picker.activate('[aria-label="Retry loading projects"]')
            assert await picker.focused_query() == "atl"
            assert await picker.placement() == "bottom"
            await picker.choose("atlas", options=PROJECTS[:1])
            await picker.open()
            await page.screenshot(tmp_path / "project-picker-desktop.png")
            await page.set_viewport(360, 740)
            await page.wait_for_frames()
            await page.screenshot(tmp_path / "project-picker-mobile.png")
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


@pytest.mark.parametrize("fault", ["extra-option", "wrong-selection", "missed-activation", "placement"])
def test_choice_driver_detects_broken_behavior(choice_document, fault):
    async def scenario():
        async with Browser() as browser:
            page, picker = await open_example(browser, choice_document)
            picker.timeout = .5
            if fault == "extra-option":
                await page.evaluate("""(() => {
                    const row = document.createElement('div');
                    row.setAttribute('role', 'option');
                    row.setAttribute('data-value', 'unexpected');
                    row.textContent = 'Unexpected';
                    document.querySelector('[role=listbox]').append(row);
                })()""")
                match = "Project: options expected .*Unexpected"
            elif fault == "wrong-selection":
                await page.evaluate("""document.querySelector('[role=listbox]')
                    .addEventListener('click', () => {
                        document.querySelector('project-picker').set_values(['atlas']);
                    }, {once: true})""")
                match = "Project: selection expected .*cedar.*found .*atlas"
            elif fault == "missed-activation":
                await page.evaluate("""document.querySelector('[role=listbox]')
                    .addEventListener('click', event => event.stopImmediatePropagation(),
                                      {capture: true, once: true})""")
                match = r"Project: selection expected .*cedar.*found \[\]"
            else:
                await page.evaluate("""document.querySelector('[role=listbox]').parentElement
                    .style.transform = 'translateY(-500px)'""")
                with pytest.raises(AssertionError, match="Project: placement expected 'bottom'; found 'top'"):
                    await picker.expect_placement("bottom")
                assert not page.exceptions, page.exceptions
                return
            with pytest.raises(AssertionError, match=match):
                await picker.choose("cedar", options=PROJECTS)
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


async def assert_search_visible(page):
    await page.wait_for("""(() => {
        const field = document.querySelector('[role=combobox]');
        const box = field.getBoundingClientRect(), view = visualViewport;
        const hit = document.elementFromPoint(box.left + box.width / 2,
                                              box.top + box.height / 2);
        return document.activeElement === field && box.height >= 30 &&
            box.top >= view.offsetTop && box.bottom <= view.offsetTop + view.height &&
            field.contains(hit);
    })()""", 'focused search remains inside the visible viewport')


def test_picker_retains_focused_search_when_keyboard_leaves_a_short_viewport(choice_document):
    async def scenario():
        async with Browser() as browser:
            page, picker = await open_example(browser, choice_document, width=360)
            await page.insert_text('ced')
            await page.set_viewport(640, 41)
            await assert_search_visible(page)
            assert await picker.focused_query() == 'ced'
            # Dismissing a landscape IME restores enough space for rich results.
            await page.set_viewport(640, 300)
            await picker.choose('cedar', options=PROJECTS[2:])
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_detached_picker_dialog_releases_global_listeners(choice_document):
    async def listeners(page, target):
        result = await page.session.send('Runtime.evaluate', {'expression': target})
        identifier = result['result']['objectId']
        try:
            entries = await page.session.send('DOMDebugger.getEventListeners', {'objectId': identifier})
            return sorted((entry['type'], entry['useCapture']) for entry in entries['listeners'])
        finally:
            await page.session.send('Runtime.releaseObject', {'objectId': identifier})

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(choice_document.as_uri())
            await page.wait_for_selector('[data-ready]')
            targets = ('window', 'visualViewport', 'document')
            before = [await listeners(page, target) for target in targets]
            for _ in range(10):
                await page.pointer_click('[data-slot=dialog-trigger]')
                await ChoiceView(page, 'Project').open()
                await page.evaluate('''(() => {
                    const dialog = document.querySelector('dialog-content');
                    const parent = dialog.parentElement;
                    dialog.remove();
                    parent.append(dialog);
                })()''')
                await page.wait_for_frames()
                assert not await page.evaluate('document.querySelector("dialog").open')
            assert [await listeners(page, target) for target in targets] == before
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_project_picker_with_android_keyboard(choice_document, pyjs_android_browser_avd, tmp_path):
    async def scenario(origin):
        async with AndroidBrowser(pyjs_android_browser_avd, artifacts=tmp_path) as browser:
            local = await browser.reverse(int(origin.rsplit(':', 1)[1]))
            page = await browser.new_page(local)
            await page.wait_for_selector('[data-ready]')
            picker = ChoiceView(page, 'Project', activate=lambda selector: browser.tap(page, selector))
            await picker.activate('[data-slot=dialog-trigger]')
            await page.wait_for_selector('dialog[open]')
            await picker.open()
            await browser.wait_for_keyboard(page=page)
            await page.insert_text('ced')
            assert await picker.options() == PROJECTS[2:]
            await assert_search_visible(page)
            await browser.screenshot(tmp_path / 'picker-portrait-keyboard.png')
            await picker.choose('cedar', options=PROJECTS[2:])
            await browser.dismiss_keyboard(page)
            await browser.rotate(page, landscape=True)
            await picker.open()
            await browser.wait_for_keyboard(page=page)
            await assert_search_visible(page)
            await browser.screenshot(tmp_path / 'picker-landscape-keyboard.png')
            await browser.dismiss_keyboard(page)
            await page.wait_for('visualViewport.height > 150', 'keyboard dismissal restores result space')
            await browser.screenshot(tmp_path / 'picker-landscape-results.png')
            await picker.choose('atlas', options=PROJECTS)
            assert await picker.selected_values() == ['atlas']
            assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not page.exceptions, page.exceptions
    with serve_directory(choice_document.parent) as origin:
        asyncio.run(scenario(origin))
