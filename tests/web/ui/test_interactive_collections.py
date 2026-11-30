import asyncio

import pytest

from pyjs import js
from pyjs.tooling.browser import Browser
from pyjs.web.domx import div
from pyjs.web.ui.accordion import AccordionGroup, AccordionItem
from pyjs.web.ui.collapsible import Collapsible, CollapsibleContent, CollapsibleTrigger
from pyjs.web.ui.menubar import Menubar, MenubarItem, MenubarMenu
from pyjs.web.ui.navigation_menu import (
    NavigationMenuContent,
    NavigationMenuItem,
    NavigationMenuLink,
    NavigationMenuTrigger,
)
from pyjs.web.ui.tabs import Tab, TabGroup
from pyjs.web.ui.toggle import Toggle, ToggleGroup
from tests.web.ui.serve import write_page


@pytest.mark.pyjs_python
def test_tabs_and_accordion_store_initial_state_in_the_dom():
    account = Tab("account", "Account", "Account settings")
    password = Tab("password", "Password", "Password settings")
    tabs = TabGroup(account, password, default_value="account")
    first = AccordionItem("first", "First question", "First answer", open=True)
    second = AccordionItem("second", "Second question", "Second answer")
    accordion = AccordionGroup(first, second)

    assert tabs.current_value() == "account"
    assert account.trigger.getAttribute("aria-selected") == "true"
    assert account.trigger.getAttribute("aria-controls") == account.content.getAttribute("id")
    assert account.content.getAttribute("aria-labelledby") == account.trigger.getAttribute("id")
    assert not account.content.hasAttribute("hidden")
    assert password.content.hasAttribute("hidden")
    assert accordion.getAttribute("multiple") == "false"
    assert accordion.children[0] is first
    assert accordion.get_items()[1] is second
    assert first.trigger.getAttribute("aria-expanded") == "true"
    assert first.trigger.getAttribute("aria-controls") == first.content.getAttribute("id")
    assert first.content.getAttribute("aria-labelledby") == first.trigger.getAttribute("id")
    assert first.content.getAttribute("role") == "region"
    assert second.content.hasAttribute("hidden")


@pytest.mark.pyjs_python
def test_multiple_accordion_preserves_independent_open_items():
    first = AccordionItem("first", "First", "First answer", open=True)
    second = AccordionItem("second", "Second", "Second answer", open=True)
    accordion = AccordionGroup(first, second, multiple=True)

    accordion.set_open("first", False)

    assert not first.is_open()
    assert second.is_open()


@pytest.mark.pyjs_python
def test_accordion_values_must_be_unique_within_the_group():
    first = AccordionItem("duplicate", "First", "First answer")
    second = AccordionItem("duplicate", "Second", "Second answer")

    with pytest.raises(ValueError, match="must be unique"):
        AccordionGroup(first, second)


@js
def collection_page():
    more = Tab("more", "More", Collapsible(CollapsibleTrigger("Details"),
               CollapsibleContent({"style": "display: grid; gap: 5px"}, "Detail text")))
    more.content.setAttribute("style", "display: flex")
    return div(
        TabGroup(Tab("main", "Main", AccordionGroup(
            AccordionItem("first", "First question", "Answer"),
            AccordionItem("next", "Next question", "Answer"))),
            more,
            default_value="main"),
        NavigationMenuItem(NavigationMenuTrigger("Docs"), NavigationMenuContent(
            NavigationMenuLink("#reference", "Reference"))),
        Menubar(MenubarMenu("File", MenubarItem("new", "New")),
                MenubarMenu("Edit", MenubarItem("undo", "Undo"))),
        Toggle("Preview"),
        ToggleGroup(Toggle("Left", value="left", pressed=True),
                    Toggle("Right", value="right")),
    )


def test_rendered_collections_hydrate_with_working_keyboard_and_disclosure(tmp_path):
    path = write_page(tmp_path / "collections.html", collection_page)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            first = '[data-value=first] [data-slot=accordion-trigger]'
            await page.pointer_click(first)
            assert await page.attribute(first, 'aria-expanded') == 'true'
            await page.press('ArrowDown')
            assert await page.evaluate("document.activeElement.textContent.includes('Next question')")
            assert await page.attribute('[role=tab][data-value=main]', 'aria-selected') == 'true'
            assert await page.evaluate("""getComputedStyle(document.querySelector(
                '[role=tabpanel][data-value=more]')).display === 'none'""")
            await page.pointer_click('[role=tab][data-value=more]')
            assert await page.evaluate("""getComputedStyle(document.querySelector(
                '[role=tabpanel][data-value=more]')).display === 'flex'""")
            await page.pointer_click('[data-slot=collapsible-trigger]')
            assert await page.attribute('[data-slot=collapsible-content]', 'data-state') == 'open'
            assert await page.evaluate("""getComputedStyle(document.querySelector(
                '[data-slot=collapsible-content]')).display === 'grid'""")
            nav = '[data-slot=navigation-menu-trigger]'
            await page.pointer_click(nav)
            assert await page.attribute(nav, 'aria-controls') == await page.attribute(
                '[data-slot=navigation-menu-content]', 'id')
            await page.press('Tab')
            assert await page.evaluate("document.activeElement.textContent === 'Reference'")
            await page.press('Escape')
            assert await page.attribute(nav, 'aria-expanded') == 'false'
            assert await page.evaluate("document.activeElement.matches('[data-slot=navigation-menu-trigger]')")
            await page.press('Tab')
            assert await page.evaluate("document.activeElement.textContent === 'File'")
            await page.press('ArrowRight')
            assert await page.evaluate("document.activeElement.textContent === 'Edit'")
            await page.press('ArrowDown')
            assert await page.evaluate("document.activeElement.textContent === 'Undo'")
            await page.press('ArrowLeft')
            assert await page.evaluate("document.activeElement.textContent === 'New'")
            await page.press('Escape')
            assert await page.evaluate("document.activeElement.textContent === 'File'")
            assert await page.attribute('[data-slot=menubar-trigger]', 'tabindex') == '0'
            standalone = 'pyjs-toggle > button:not([data-value])'
            await page.pointer_click(standalone)
            assert await page.attribute(standalone, 'aria-pressed') == 'true'
            right = 'button[data-value=right]'
            left = 'button[data-value=left]'
            await page.pointer_click(right)
            assert await page.attribute(right, 'aria-pressed') == 'true'
            assert await page.attribute(left, 'aria-pressed') == 'false'
            await page.press('ArrowLeft')
            assert await page.evaluate("document.activeElement.matches('button[data-value=left]')")
            assert await page.attribute(right, 'aria-pressed') == 'true'
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())
