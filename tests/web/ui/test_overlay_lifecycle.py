import asyncio

import pytest

from pyjs import js
from pyjs.testing.choices import ChoiceOption, ChoiceView
from pyjs.tooling.browser import Browser
from pyjs.web.domx import div
from pyjs.web.ui.calendar import Calendar
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox
from pyjs.web.ui.date_picker import DatePicker
from pyjs.web.ui.dropdown_menu import (
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
)
from pyjs.web.ui.hover_card import HoverCard, HoverCardContent, HoverCardTrigger
from pyjs.web.ui.popover import Popover, PopoverClose, PopoverContent, PopoverTrigger
from pyjs.web.ui.tooltip import Tooltip, TooltipContent, TooltipTrigger
from tests.web.ui.serve import write_page


@js
def overlay_page():
    return div(
        {"data-overlays": ""},
        DropdownMenu(DropdownMenuTrigger("Actions"),
                     DropdownMenuContent(DropdownMenuItem("edit", "Edit"))),
        Popover(PopoverTrigger("Settings"), PopoverContent("Settings")),
        Tooltip(TooltipTrigger("Help"), TooltipContent("Help")),
        HoverCard(HoverCardTrigger("Profile"), HoverCardContent("Profile")),
    )


@js
def nested_overlay_page():
    child = Popover(PopoverTrigger("More settings"),
                    PopoverContent(PopoverClose("Done"), label="More settings"), side="right")
    child.setAttribute("data-test", "child")
    hint = Tooltip(TooltipTrigger("Help"), TooltipContent("Details"))
    hint.setAttribute("data-test", "hint")
    picker = Combobox(ChoiceItem("a", "Alpha"), ChoiceItem("b", "Beta"), label="Project")
    picker_hint = Tooltip(TooltipTrigger("Why these projects?"), TooltipContent("Project details"))
    picker_hint.setAttribute("data-test", "picker-hint")
    picker.set_status(picker_hint)
    parent = Popover(PopoverTrigger("Settings"), PopoverContent(
        picker, child, hint, DatePicker(Calendar("August", 2026, selected_day=21)),
        label="Settings"))
    parent.setAttribute("data-test", "parent")
    return div(parent)


@pytest.fixture(scope="module")
def nested_document(tmp_path_factory):
    root = tmp_path_factory.mktemp("nested-overlays")
    return write_page(root / "index.html", nested_overlay_page)


@pytest.mark.parametrize("case", ["selection", "child-close", "child-escape", "picker-escape", "hint-escape",
                                 "picker-hint-escape", "calendar-selection"])
def test_nested_popups_keep_the_parent_open_after_child_interaction(nested_document, case):
    async def escape(page):
        await page.press("Escape")
        await page.wait_for_frames()

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(nested_document.as_uri())
            await page.wait_for('document.querySelector("[data-test=parent]")?._initialized', "hydration")
            await page.pointer_click('[data-test=parent] > [data-slot=popover-trigger]')
            if case == "calendar-selection":
                trigger = 'date-picker > [data-slot=popover-trigger]'
                assert await page.text(trigger) == "21"
                await page.pointer_click(trigger)
                await page.pointer_click('[data-slot=calendar-caption]')
                assert await page.attribute(trigger, 'aria-expanded') == 'true'
                await page.pointer_click('[data-day="24"]')
                assert await page.text(trigger) == "24"
                assert await page.attribute(trigger, 'aria-expanded') == 'false'
                assert await page.evaluate("document.activeElement.closest('date-picker') !== null")
            elif case.startswith("child"):
                await page.pointer_click('[data-test=child] > [data-slot=popover-trigger]')
                if case == "child-close":
                    await page.pointer_click('[data-slot=popover-close]')
                else:
                    await escape(page)
                assert await page.evaluate('!document.querySelector("[data-test=child]").is_open')
                assert await page.evaluate('document.activeElement.closest("[data-test=child]") !== null')
            elif case == "hint-escape":
                point = await page.pointer_position('[data-test=hint] > button')
                await page.session.send("Input.dispatchMouseEvent", {"type": "mouseMoved", **point})
                await page.wait_for_frames()
                assert await page.evaluate('document.querySelector("[data-test=hint]").is_open')
                await escape(page)
                assert await page.evaluate('!document.querySelector("[data-test=hint]").is_open')
            else:
                picker = ChoiceView(page, "Project")
                await picker.open()
                if case == "selection":
                    await picker.choose("b", options=[ChoiceOption("a", "Alpha"), ChoiceOption("b", "Beta")])
                else:
                    if case == "picker-hint-escape":
                        point = await page.pointer_position('[data-test=picker-hint] > button')
                        await page.session.send("Input.dispatchMouseEvent", {"type": "mouseMoved", **point})
                        await page.wait_for_frames()
                        assert await page.evaluate('document.querySelector("[data-test=picker-hint]").is_open')
                        await escape(page)
                        assert await picker.placement() != "closed"
                        assert await page.evaluate('!document.querySelector("[data-test=picker-hint]").is_open')
                    await escape(page)
                assert await picker.placement() == "closed"
            assert await page.evaluate('document.querySelector("[data-test=parent]").is_open'), case
            await escape(page)
            assert await page.evaluate('!document.querySelector("[data-test=parent]").is_open')
            assert await page.evaluate('document.activeElement.closest("[data-test=parent]") !== null')
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_overlay_removal_releases_listeners_and_detached_widgets(tmp_path):
    async def listeners(page):
        counts = {}
        for target in ("document", "window", "visualViewport"):
            value = await page.session.send("Runtime.evaluate", {"expression": target})
            identifier = value["result"]["objectId"]
            objects = {identifier}
            try:
                result = await page.session.send("DOMDebugger.getEventListeners", {
                    "objectId": identifier})
                counts[target] = sorted((item["type"], item["useCapture"])
                                        for item in result["listeners"])
                # Inspector handles must not themselves retain the listeners.
                for item in result["listeners"]:
                    for key in ("handler", "originalHandler"):
                        if "objectId" in item.get(key, {}):
                            objects.add(item[key]["objectId"])
            finally:
                for object_id in objects:
                    await page.session.send("Runtime.releaseObject", {"objectId": object_id})
        return counts

    async def collect(page):
        await page.wait_for_frames()
        await page.session.send("HeapProfiler.collectGarbage")
        return await page.evaluate("retained.filter(ref => ref.deref()).length")

    async def scenario():
        path = write_page(tmp_path / "overlays.html", overlay_page)
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for('Array.from(document.querySelector("[data-overlays]").children)'
                                '.every(node => node._initialized)', "overlay hydration")
            await page.evaluate('document.querySelector("[data-overlays]").remove(); '
                                'window.retained = [];')
            before = await listeners(page)
            for _ in range(3):
                await page.evaluate('''(() => {
                    const fixture = importModule('tests.web.ui.test_overlay_lifecycle').overlay_page;
                    for (let i = 0; i < 10; i++) {
                        const root = fixture(); document.body.append(root);
                        for (const overlay of root.children) {
                            retained.push(new WeakRef(overlay));
                            overlay.open(); overlay.close(); overlay.open();
                        }
                        root.remove();
                    }
                })()''')
                live = await collect(page)
                assert live == 0, f"Retained {live} detached overlays after removal"
                assert await listeners(page) == before
                assert await page.evaluate('document.querySelectorAll(":popover-open").length') == 0
            await page.evaluate('''(() => {
                const root = importModule('tests.web.ui.test_overlay_lifecycle').overlay_page();
                document.body.append(root);
                window.positiveControl = root.firstElementChild;
                retained.push(new WeakRef(positiveControl)); root.remove();
            })()''')
            assert await collect(page) == 1
            await page.evaluate("delete window.positiveControl")
            assert await collect(page) == 0
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())
