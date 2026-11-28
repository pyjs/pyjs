import asyncio

import pytest

from pyjs.tooling.browser import Browser


def test_pointer_target_uses_visible_fragment_and_respects_top_layer(tmp_path):
    path = tmp_path / "pointer.html"
    path.write_text('''<!doctype html><style>
        #clip { height: 20px; width: 200px; overflow: clip; }
        button { height: 100px; width: 100px; }
        #cover { position: fixed; inset: 0; z-index: 100; }
        #parent { height: 0; overflow: hidden; }
    </style>
    <div id="clip"><button id="target">Tall target</button></div>
    <div id="parent"><div id="popup" popover="manual">
        <button id="popup-target">Top layer</button>
    </div></div>
    <script>document.querySelector('#target').onclick = event => {
        event.currentTarget.dataset.clicked = 'true';
    };</script>''')

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            point = await page.pointer_position("#target")
            bounds = await page._selector_bounds("#target")
            assert abs(point['y'] - (bounds['y'] + bounds['height'] / 2)) > 10
            for kind in ('mousePressed', 'mouseReleased'):
                await page.session.send('Input.dispatchMouseEvent', {
                    'type': kind, **point, 'button': 'left', 'clickCount': 1})
            await page.wait_for_attribute('#target', 'data-clicked', 'true')
            await page.evaluate("document.body.insertAdjacentHTML('beforeend', '<div id=cover></div>')")
            with pytest.raises(RuntimeError, match='Pointer target is covered: #target'):
                await page.pointer_position('#target')
            await page.evaluate("document.querySelector('#popup').showPopover()")
            await page.pointer_position('#popup-target')
            await page.evaluate("document.querySelector('#popup').hidePopover()")
            with pytest.raises(RuntimeError, match='Pointer target is clipped: #popup-target'):
                await page.pointer_position('#popup-target')
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())
