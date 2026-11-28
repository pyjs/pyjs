import asyncio

from examples.components.resource_composition import resource_page
from pyjs.tooling.browser import Browser
from tests.web.ui.serve import write_page


def test_resource_cards_keep_selection_when_dialog_becomes_a_sheet(tmp_path):
    path = write_page(tmp_path / 'resource.html', resource_page)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page()
            await page.session.send('Emulation.setFocusEmulationEnabled', {'enabled': True})
            await page.set_viewport(1280, 900)
            await page.navigate(path.as_uri())
            await page.wait_for_selector('[data-ready]')
            await page.pointer_click('[data-slot=dialog-trigger]')
            await page.wait_for_selector('dialog[open]')
            assert await page.evaluate("""Array.from(document.querySelectorAll('input[type=radio]'))
                .map(input => [input.value, input.checked, input.disabled])""") == [
                    ['primary', True, False], ['analytics', False, False], ['archive', False, True]]
            assert await page.evaluate("document.querySelectorAll('[role=img]').length") == 3
            desktop = await page._selector_bounds('dialog')
            assert abs(desktop['x'] + desktop['width'] / 2 - 640) < 1
            assert abs(desktop['y'] + desktop['height'] / 2 - 450) < 1
            await page.screenshot(tmp_path / 'resource-desktop.png')
            # Keep the actual focused node and native selection while resizing.
            await page.evaluate("window.originalResource = document.activeElement")
            await page.set_viewport(360, 740)
            await page.wait_for_frames()
            assert await page.evaluate('document.activeElement === window.originalResource')
            mobile = await page._selector_bounds('dialog')
            assert mobile['x'] == 0 and mobile['width'] == 360
            assert abs(mobile['y'] + mobile['height'] - 740) < 1
            await page.screenshot(tmp_path / 'resource-mobile.png')
            await page.pointer_click('input[value=archive]')
            assert await page.evaluate('document.querySelector("dialog").open')
            assert await page.evaluate('new FormData(document.querySelector("form")).get("resource")') == 'primary'
            await page.pointer_click('[role=img][aria-label="Analytics activity"]')
            await page.wait_for('!document.querySelector("dialog").open', 'resource chosen')
            assert await page.evaluate('new FormData(document.querySelector("form")).get("resource")') == 'analytics'
            assert await page.evaluate('document.activeElement.dataset.slot') == 'dialog-trigger'
            await page.pointer_click('[data-slot=dialog-trigger]')
            assert await page.evaluate('document.activeElement.value') == 'primary'
            await page.press("Space")
            await page.wait_for('!document.querySelector("dialog").open', 'keyboard resource choice')
            assert await page.evaluate('new FormData(document.querySelector("form")).get("resource")') == 'primary'
            assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())
