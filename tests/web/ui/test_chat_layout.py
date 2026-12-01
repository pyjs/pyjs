"""The same hydrated conversation exercises desktop layout and actual Android IME."""

import asyncio
import json

import pytest

from examples.components.chat_composition import chat_page
from pyjs import js
from pyjs.testing.android_browser import AndroidBrowser
from pyjs.tooling.browser import Browser
from pyjs.web.domx import div, tag
from pyjs.web.ui import Widget
from pyjs.web.ui.chat import ChatPanel
from pyjs.web.ui.styles import Stylesheet
from tests.web.ui.serve import serve_directory, write_page


@js
def styled_marker():
    css = '[data-marker="</STYLE>"] { color: rgb(7, 8, 9); }'
    return div(Stylesheet(css), tag('p', {'data-marker': '</STYLE>'}, 'Case-sensitive selector'))


@js
class PanelStateFixture(Widget):
    def __init__(self):
        super().__init__()
        for state in (True, False):
            panel = ChatPanel(div('Heading'), div('Content'))
            panel.setAttribute('id', 'saved-closed' if state else 'saved-open')
            panel.set_collapsed(state)
            self.add(panel)
        self.add(div({'id': 'server-marker'}, styled_marker()))

    def initialize(self):
        panel = ChatPanel(div('Heading'), div('Content'))
        panel.setAttribute('id', 'client-closed')
        panel.set_collapsed(True)
        self.add(panel, div({'id': 'client-marker'}, styled_marker()))
        self.setAttribute('data-ready', '')


@js
def state_page():
    return PanelStateFixture()


@pytest.fixture(scope='module')
def chat_origin(tmp_path_factory):
    path = tmp_path_factory.mktemp('chat-layout')
    write_page(path / 'index.html', chat_page)
    (path / 'ssr.html').write_text((path / 'index.html').read_text().split('<script')[0])
    write_page(path / 'state.html', state_page)
    with serve_directory(path) as origin:
        yield origin


async def assert_field_visible(page, root):
    await page.wait_for('''(() => {
      const r = document.querySelector(ROOT + ' textarea').getBoundingClientRect();
      const v = visualViewport;
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return r.height > 16 && r.top >= v.offsetTop &&
        r.bottom <= v.offsetTop + v.height && v.offsetTop + v.height - r.bottom < 40 &&
        document.documentElement.scrollWidth <= innerWidth &&
        hit === document.querySelector(ROOT + ' textarea');
    })()'''.replace('ROOT', json.dumps(root)), 'composer remains inside viewport')


def test_hydrated_chat_layout_focus_and_actions(chat_origin):
    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(chat_origin)
            for width, height in ((1280, 800), (360, 640), (360, 320), (640, 160), (640, 41)):
                await page.set_viewport(width, height)
                await page.navigate(chat_origin)
                try:
                    await page.wait_for_selector('[data-ready]')
                except TimeoutError:
                    raise AssertionError(page.exceptions) from None
                for root in ('[data-slot=chat-view]', '[data-slot=chat-panel]'):
                    if root.endswith('panel]'):
                        if await page.evaluate("document.querySelector('[data-slot=chat-panel-toggle]').getAttribute('aria-expanded') === 'false'"):
                            await page.click('[data-slot=chat-panel-toggle]')
                    await page.evaluate(f'document.querySelector({json.dumps(root + " textarea")}).focus()')
                    await page.fill(root + ' textarea', 'Line of a long draft\n' * 20)
                    await assert_field_visible(page, root)
                    if height >= 240:
                        await page.pointer_click(root + ' [data-slot=prompt-attachments] button')
                        await page.wait_for_selector(root + ' [data-removed]')
                    await page.pointer_click(root + ' button[type=submit]')
                    await page.wait_for_selector(root + ' [data-sent]')
                    assert await page.evaluate(f'document.querySelector({json.dumps(root + " [data-sent]")}).getAttribute("data-sent")') == 'Line of a long draft\n' * 20
                    if root.endswith('panel]') and height >= 240:
                        await page.click('[data-slot=chat-panel-toggle]')
                assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_chat_styles_and_panel_state_before_and_after_hydration(chat_origin):
    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(chat_origin + '/ssr.html')
            for width, padding, collapsed in ((360, 4, True), (1280, 12, False)):
                await page.set_viewport(width, 640)
                await page.navigate(chat_origin + '/ssr.html')
                assert await page.evaluate("""(() => {
                    const panel = document.querySelector('[data-slot=chat-panel]');
                    const content = document.querySelector('[data-slot=message-scroller-content]');
                    return [panel.getBoundingClientRect().height < 100,
                            parseFloat(getComputedStyle(content).paddingLeft)];
                })()""") == [collapsed, padding]
                await page.navigate(chat_origin + '/state.html')
                await page.wait_for_selector('[data-ready]')
                await page.wait_for_selector('#client-closed [aria-expanded=false]')
                assert await page.evaluate("""['saved-closed', 'saved-open', 'client-closed'].map(id => {
                    const panel = document.getElementById(id);
                    return [panel.dataset.collapsed,
                            panel.querySelector('[data-slot=chat-panel-content]').hidden];
                })""") == [['true', True], ['false', False], ['true', True]]
                assert await page.evaluate("""['server-marker', 'client-marker'].map(id =>
                    getComputedStyle(document.querySelector('#' + id + ' p')).color)
                """) == ['rgb(7, 8, 9)', 'rgb(7, 8, 9)']
                assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_rich_chat_keeps_draft_and_history_while_attachment_actions_change(chat_origin, tmp_path):
    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page()
            for width in (1280, 360):
                await page.set_viewport(width, 740)
                await page.navigate(chat_origin)
                await page.wait_for_selector('[data-ready]')
                for root in ('[data-slot=chat-view]', '[data-slot=chat-panel]'):
                    if root.endswith('panel]'):
                        if await page.attribute('[data-slot=chat-panel-toggle]', 'aria-expanded') == 'false':
                            await page.pointer_click('[data-slot=chat-panel-toggle]')
                    viewport = root + ' [data-slot=message-scroller-viewport]'
                    distance = ('(node => node.scrollHeight - node.clientHeight - node.scrollTop)'
                                f'(document.querySelector({json.dumps(viewport)}))')
                    await page.wait_for(distance + ' < 2', 'latest message is visible')
                    point = await page.pointer_position(viewport)
                    await page.session.send('Input.dispatchMouseEvent', {
                        'type': 'mouseWheel', **point, 'deltaX': 0, 'deltaY': -300})
                    await page.wait_for(distance + ' > 100', 'history scrolls independently')
                    await page.fill(root + ' textarea', 'Keep this draft while the upload changes.')
                    await page.evaluate('''(() => {
                        const composer = document.querySelector(ROOT + ' chat-composer');
                        window.originalEditor = composer.querySelector('textarea');
                        originalEditor.focus();
                        composer.dispatchEvent(new Event('upload-error'));
                    })()'''.replace('ROOT', json.dumps(root)))
                    assert await page.evaluate('document.activeElement === originalEditor')
                    assert await page.attribute(root + ' [data-slot=attachment]', 'data-state') == 'error'
                    assert await page.evaluate('''Array.from(document.querySelector(
                        ROOT + ' [data-align=block-end]').children)
                        .map(node => node.getAttribute('aria-label'))
                    '''.replace('ROOT', json.dumps(root))) == ['Retry image upload', 'Send message']
                    await page.pointer_click(root + ' [aria-label="Retry image upload"]')
                    assert await page.attribute(root + ' [data-slot=attachment]', 'data-state') == 'done'
                    assert await page.evaluate('originalEditor.value') == 'Keep this draft while the upload changes.'
                    await page.pointer_click(root + ' [aria-label="Scroll to latest message"]')
                    await page.wait_for(distance + ' < 2', 'return to latest message')
                    await page.settle()
                    await page.screenshot(tmp_path / f'chat-{width}-{"panel" if root.endswith("panel]") else "page"}.png')
                    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_chat_with_android_keyboard(pyjs_android_browser_avd, chat_origin, tmp_path):
    async def scenario():
        async with AndroidBrowser(pyjs_android_browser_avd, artifacts=tmp_path) as browser:
            origin = await browser.reverse(int(chat_origin.rsplit(':', 1)[1]))
            page = await browser.new_page(origin)
            await page.wait_for_selector('[data-ready]')
            for root in ('[data-slot=chat-view]', '[data-slot=chat-panel]'):
                name = 'panel' if root.endswith('panel]') else 'page'
                if root.endswith('panel]'):
                    await browser.tap(page, '[data-slot=chat-panel-toggle]')
                    await page.wait_for_attribute('[data-slot=chat-panel-toggle]', 'aria-expanded', 'true')
                await browser.tap(page, root + ' textarea')
                await browser.wait_for_keyboard(page=page)
                await page.session.send('Input.insertText', {'text': 'Long draft\n' * 20})
                await assert_field_visible(page, root)
                await browser.screenshot(tmp_path / (name + '-portrait-keyboard.png'))
                await browser.tap(page, root + ' [data-slot=prompt-attachments] button')
                await page.wait_for_selector(root + ' [data-removed]')
                await browser.rotate(page, landscape=True)
                await browser.tap(page, root + ' textarea')
                await browser.wait_for_keyboard(page=page)
                await assert_field_visible(page, root)
                await browser.screenshot(tmp_path / (name + '-landscape-keyboard.png'))
                await browser.tap(page, root + ' button[type=submit]')
                await page.wait_for_selector(root + ' [data-sent]')
                await browser.screenshot(tmp_path / (name + '.png'))
                await browser.dismiss_keyboard(page)
                await browser.rotate(page)
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())
