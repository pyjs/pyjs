import asyncio

from pyjs import js
from pyjs.javascript.transpiler import bundle
from pyjs.testing.android_browser import AndroidBrowser
from pyjs.testing.choices import ChoiceOption, ChoiceView
from pyjs.tooling.browser import Browser
from pyjs.web.domx import div, tag
from pyjs.web.events import AbortSignal
from pyjs.web.navigation import NavigationLayout
from pyjs.web.network import fetch
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox
from pyjs.web.ui.popover import Popover, PopoverContent, PopoverTrigger
from pyjs.web.ui.remote_combobox import RemoteCombobox
from pyjs.web.ui.tooltip import Tooltip, TooltipContent
from tests.web.ui.serve import serve_directory, write_page


@js
def plain_popover():
    return Popover(PopoverTrigger("Details"), PopoverContent("Details"))


@js
def described_popover():
    popup = plain_popover()
    tooltip = Tooltip(popup, TooltipContent("Show details"), anchor=popup.trigger.element)
    # Both the group and button use the description. Only the button opens it.
    popup.setAttribute("role", "group")
    popup.setAttribute("aria-describedby", popup.trigger.getAttribute("aria-describedby") or "")
    return tooltip


@js
def described_pair():
    layout = NavigationLayout(div(described_popover(), described_popover()))
    layout.add(layout.outlet)
    return layout


@js
def local_picker():
    return Combobox(ChoiceItem("one", "One"), label="Name")


@js
class DirectorySearch(RemoteCombobox):
    debounce_ms = 10

    async def load_options(self, query: str, signal: AbortSignal) -> list[ChoiceItem]:
        response = await fetch("/search?q=" + query, {"signal": signal})
        if not response.ok:
            raise ValueError("Search failed")
        return [ChoiceItem(query or "all", await response.text())]


@js
def remote_picker():
    return tag("form", DirectorySearch(ChoiceItem("a", "Alpha"), label="Name", name="name", value="a"))


@js
class CachedSearch(RemoteCombobox):
    debounce_ms = 0

    def initialize(self):
        self.north = ChoiceItem("n", "North")
        self.south = ChoiceItem("s", "South")
        super().initialize()

    async def load_options(self, query: str, signal: AbortSignal) -> list[ChoiceItem]:
        if query == "duplicate":
            return [self.south, self.south]
        if query == "south":
            return [self.south]
        if query == "ranked":
            return [self.south, self.north]
        return [self.north, self.south]


@js
def cached_picker():
    return CachedSearch(ChoiceItem("n", "North"), value="n", label="Region")


def test_remote_results_can_reuse_and_rerank_choices(tmp_path):
    path = write_page(tmp_path / "catalog.html", cached_picker)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for("document.querySelector('cached-search')?._initialized", "hydration")
            picker = ChoiceView(page, "Region")
            north, south = ChoiceOption("n", "North"), ChoiceOption("s", "South")
            ready = '[role=combobox][aria-busy=false]'
            await picker.open()
            await page.wait_for_selector(ready)
            assert await picker.options() == [north, south]
            await page.fill('[role=combobox]', "duplicate")
            await page.wait_for_text('[role=status]', "could not be loaded")
            assert await picker.options() == [north, south]
            for query, expected in [("south", [south]), ("", [north, south]),
                                    ("ranked", [south, north])]:
                await page.fill('[role=combobox]', query)
                await page.wait_for_selector(ready)
                assert await picker.options() == expected
            await page.press("Enter")
            assert await picker.selected_values() == ["s"]
            assert not page.exceptions, page.exceptions

    asyncio.run(scenario())


def test_unused_controls_stay_out_of_simple_bundles():
    plain, _ = bundle(plain_popover, include_main=True, call_main=False)
    described, _ = bundle(described_popover, include_main=True, call_main=False)
    local, _ = bundle(local_picker, include_main=True, call_main=False)
    remote, _ = bundle(remote_picker, include_main=True, call_main=False)
    assert "Show details" in described and "aria-describedby" in described
    assert "class Tooltip " in described and "class Tooltip " not in plain
    assert "class RemoteCombobox " in remote and "class RemoteCombobox " not in local
    assert "new AbortController(" in remote and "new AbortController(" not in local


def test_remote_search_keeps_focus_inside_a_shadow_root(tmp_path):
    path = write_page(tmp_path / "shadow.html", cached_picker)
    path.write_text(path.read_text().replace('<script src="shadow.js"></script>', ''))

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for_selector('cached-search [role=combobox]')
            assert not await page.evaluate("Boolean(customElements.get('cached-search'))")
            await page.evaluate("""(() => {
                window.picker = document.querySelector('cached-search');
                const host = document.body.appendChild(document.createElement('div'));
                host.attachShadow({mode:'open'}).append(picker);
                window.field = picker.querySelector('[role=combobox]');
                document.body.appendChild(document.createElement('input')).id = field.id;
                field.focus();
                field.select();
            })()""")
            await page.insert_text("south")
            other = await browser.new_page("about:blank")
            await other.bring_to_front()
            assert await page.evaluate("!document.hasFocus() && field.getRootNode().activeElement === field")
            await page.evaluate("document.head.appendChild(Object.assign(document.createElement('script'), {src:'shadow.js'}))")
            await page.wait_for("picker._initialized", "picker hydration")
            assert await page.evaluate("field.value") == "south"
            await page.bring_to_front()
            ready = "picker.is_open && field.getAttribute('aria-busy') === 'false'"
            await page.wait_for(ready, "search typed before hydration")
            active = "picker.list.querySelector('[data-highlighted]')?.dataset.value"
            assert await page.evaluate(active) == "s"
            await page.evaluate("field.select()")
            await page.insert_text("north")
            await page.wait_for(ready + " && " + active + " === 'n'", "new search in shadow root")
            await page.press("Tab")
            assert not await page.evaluate("field.matches(':focus')")
            await page.evaluate("field.dispatchEvent(new CompositionEvent('compositionend'))")
            assert not await page.evaluate("picker.is_open")
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_shared_tooltip_buttons_after_hydration(tmp_path):
    path = write_page(tmp_path / "details.html", described_pair)

    async def accessible_buttons(page):
        tree = await page.session.send("Accessibility.getFullAXTree")
        return [(node["name"]["value"], node.get("description", {}).get("value"))
                for node in tree["nodes"] if node.get("role", {}).get("value") == "button"]

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for("document.querySelector('pyjs-tooltip')?._initialized", "hydration")
            assert await page.evaluate("""Array.from(document.querySelectorAll('button'), b => [
                b.textContent, b.dataset.slot, b.tabIndex,
                document.getElementById(b.getAttribute('aria-describedby')).textContent])""") == [
                    ["Details", "popover-trigger", 0, "Show details"]] * 2
            assert await page.evaluate("""new Set(Array.from(document.querySelectorAll('button'),
                b => b.getAttribute('aria-describedby'))).size""") == 2
            await page.press("Tab")
            await page.wait_for_selector('[role=tooltip]:popover-open')
            await page.press("Enter")
            await page.wait_for_selector('button[aria-expanded=true]:focus')
            assert await page.evaluate("document.querySelector('[role=tooltip]:popover-open') === null")
            assert await accessible_buttons(page) == [("Details", "Show details")] * 2
            assert await page.evaluate("document.querySelector('[role=dialog]:popover-open')"
                                       ".parentElement.hasAttribute('data-popup-container')")
            await page.press("Escape")
            await page.wait_for_selector('button[aria-expanded=false]:focus')
            await page.press("Tab")
            assert await page.evaluate('document.activeElement === document.querySelectorAll("button")[1]')
            # Clear keyboard focus before checking independent pointer activation.
            await page.evaluate("document.activeElement.blur()")
            position = await page.pointer_position("button")
            await page.session.send("Input.dispatchMouseEvent", {"type": "mouseMoved", **position})
            await page.wait_for_selector('[role=tooltip]:popover-open')
            await page.session.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 900, "y": 400})
            await page.wait_for("!document.querySelector('[role=tooltip]:popover-open')", "pointer left")
            await page.evaluate("document.querySelector('button').focus()")
            await page.wait_for_selector('[role=tooltip]:popover-open')
            await page.evaluate("document.querySelector('[role=tooltip]:popover-open').hidePopover()")
            await page.wait_for("document.querySelector('pyjs-tooltip').is_open === false", "native dismissal")
            assert await accessible_buttons(page) == [("Details", "Show details")] * 2
            assert not page.exceptions
    asyncio.run(scenario())


def test_remote_search_cancellation_composition_and_committed_value(tmp_path):
    path = write_page(tmp_path / "search.html", remote_picker)

    async def scenario():
        async with Browser() as browser:
            page = await browser.new_page(path.as_uri())
            await page.wait_for("document.querySelector('directory-search')?._initialized", "hydration")
            await page.evaluate("""(() => {
                window.picker = document.querySelector('directory-search');
                window.field = picker.querySelector('[role=combobox]');
                window.requests = [];
                // This transport resolves even after abort, like a cached application loader.
                window.fetch = (url, {signal}) => new Promise(resolve =>
                    requests.push({url, signal, reply: (text, status=200) =>
                        resolve(new Response(text, {status}))}));
                field.focus();
            })()""")
            await page.evaluate("""(() => {
                field.dispatchEvent(new CompositionEvent('compositionstart'));
                field.value = '東京';
                field.dispatchEvent(new InputEvent('input', {isComposing:true}));
            })()""")
            await page.wait_for_frames(3)
            assert await page.evaluate("requests.length") == 0
            await page.evaluate("""field.dispatchEvent(new CompositionEvent('compositionend'));
                field.dispatchEvent(new InputEvent('input'))""")
            await page.wait_for("requests.length === 1", "committed query")
            assert await page.evaluate("requests[0].url") == "/search?q=東京"
            await page.fill('[role=combobox]', 'second')
            await page.wait_for("requests.length === 2", "replacement query")
            assert await page.evaluate("requests[0].signal.aborted")
            await page.evaluate("requests[1].reply('Ranked by alias')")
            await page.wait_for_text('[role=listbox]', 'Ranked by alias')
            await page.evaluate("requests[0].reply('Late result')")
            await page.wait_for_frames()
            assert await page.evaluate("picker.value") == "a"
            assert await page.evaluate("""Array.from(document.querySelectorAll('[role=option]:not([hidden])'),
                x => x.textContent)""") == ["Ranked by alias"]
            await page.fill('[role=combobox]', 'broken')
            await page.wait_for("requests.length === 3", "failing query")
            await page.evaluate("requests[2].reply('Unavailable', 503)")
            await page.wait_for_text('[role=status]', 'could not be loaded')
            await page.press("Escape")
            assert await page.evaluate("field.value") == "Alpha"
            await page.press("ArrowDown")
            await page.wait_for("requests.length === 4", "retry on reopen")
            await page.evaluate("field.dispatchEvent(new CompositionEvent('compositionstart'))")
            await page.press("Tab")
            assert await page.evaluate("document.activeElement !== field && !picker.is_open")
            await page.evaluate("""field.dispatchEvent(new CompositionEvent('compositionend'));
                field.dispatchEvent(new InputEvent('input', {inputType:'insertCompositionText'}))""")
            assert not await page.evaluate("picker.is_open")
            await page.click('[role=combobox]')
            await page.wait_for("requests.length === 5", "fresh request")
            await page.evaluate("picker.remove(); requests[4].reply('After disconnect')")
            await page.wait_for_frames()
            assert await page.evaluate("requests[3].signal.aborted && requests[4].signal.aborted")
            assert not page.exceptions, page.exceptions
    asyncio.run(scenario())


def test_remote_picker_with_android_ime(pyjs_android_browser_avd, tmp_path):
    write_page(tmp_path / "index.html", remote_picker)
    (tmp_path / "search").write_text("Result")

    async def scenario(origin):
        async with AndroidBrowser(pyjs_android_browser_avd, artifacts=tmp_path) as browser:
            local = await browser.reverse(int(origin.rsplit(":", 1)[1]))
            page = await browser.new_page(local)
            await page.wait_for("document.querySelector('directory-search')?._initialized", "hydration")
            await page.evaluate("""(() => {
                window.events = [];
                for (const type of ['compositionstart', 'compositionend'])
                    document.addEventListener(type, () => events.push(type), true);
                const fetch = window.fetch.bind(window);
                window.fetch = (url, init) => { events.push(url); return fetch(url, init); };
            })()""")
            picker = ChoiceView(page, "Name", activate=lambda selector: browser.tap(page, selector))
            await picker.open()
            await browser.wait_for_keyboard(page=page)
            await page.wait_for_text('[role=listbox]', 'Result')
            await page.evaluate("document.activeElement.select()")
            await page.session.send("Input.imeSetComposition", {
                "text": "東", "selectionStart": 1, "selectionEnd": 1,
            })
            await page.wait_for_frames(3)
            # Android may already have committed the preedit. Replace the field
            # in either case and check requests against the actual IME events.
            await page.evaluate("document.activeElement.select()")
            await page.insert_text("東京")
            await page.wait_for("events.includes('/search?q=東京')", "final query")
            await picker.choose("東京", options=[ChoiceOption("東京", "Result")])
            events = await page.evaluate("events")
            assert events[:3] == ["/search?q=", "compositionstart", "compositionend"]
            assert events[3:] in (["/search?q=東京"], ["/search?q=東", "/search?q=東京"])
            assert await page.evaluate("new FormData(document.querySelector('form')).get('name')") == "東京"
            await page.evaluate("document.querySelector('form').reset()")
            assert await picker.selected_values() == ["a"]
            assert not page.exceptions, page.exceptions

    with serve_directory(tmp_path) as origin:
        asyncio.run(scenario(origin))
