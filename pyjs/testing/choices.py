"""Browser observations and real input for accessible choice controls."""

import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from pyjs.tooling.browser import BrowserPage


@dataclass(frozen=True)
class ChoiceOption:
    value: str
    label: str
    disabled: bool = False


class ChoiceView:
    """Observe a combobox by accessible label, optionally within a CSS scope.

    options() returns filtered, CSS-visible options in DOM order, including
    disabled rows and rows reached by scrolling within the popup.
    selected_values() reads the field's committed data-values, even when closed.
    Supply an action such as AndroidBrowser.tap to use touch instead of mouse.
    """

    def __init__(self, page: BrowserPage, label: str, *, within: str = "body",
                 activate: Callable[[str], Awaitable[None]] | None = None,
                 timeout: float = 5):
        self.page = page
        self.label = label
        self.within = within
        self.activate = activate or page.pointer_click
        self.timeout = timeout

    def _expression(self, body: str) -> str:
        return f"""(() => {{
            const root = document.querySelector({json.dumps(self.within)});
            const matches = Array.from(root?.querySelectorAll('[role=combobox]') || [])
                .filter(node => node.getAttribute('aria-label') === {json.dumps(self.label)});
            if (matches.length !== 1) throw new Error(
                {json.dumps(self.label)} + ': expected one combobox; found ' + matches.length);
            const control = matches[0];
            const list = document.getElementById(control.getAttribute('aria-controls'));
            const options = Array.from(list?.querySelectorAll('[role=option]') || []);
            {body}
        }})()"""

    async def options(self) -> list[ChoiceOption]:
        rows = await self.page.evaluate(self._expression("""
            return options.filter(row => row.checkVisibility()).map(row => ({
                value: row.getAttribute('data-value'),
                label: row.getAttribute('data-label') || row.textContent.trim(),
                disabled: row.getAttribute('aria-disabled') === 'true',
            }));
        """))
        return [ChoiceOption(**row) for row in rows]

    async def groups(self) -> list[str]:
        return await self.page.evaluate(self._expression("""
            return Array.from(list.querySelectorAll('[role=group]'))
                .filter(row => row.checkVisibility()).map(row => row.getAttribute('aria-label'));
        """))

    async def focused_query(self) -> str:
        return await self.page.evaluate(self._expression("""
            if (document.activeElement !== control) throw new Error('Choice search lost focus');
            return control.value;
        """))

    async def selected_values(self) -> list[str]:
        return await self.page.evaluate(self._expression("""
            const field = control.closest('[data-values]');
            if (!field) throw new Error('Missing committed choice value');
            return JSON.parse(field.getAttribute('data-values'));
        """))

    async def placement(self) -> str:
        return await self.page.evaluate(self._expression("""
            if (control.getAttribute('aria-expanded') !== 'true') return 'closed';
            if (!list) throw new Error('Open combobox has no controlled listbox');
            const anchor = control.getBoundingClientRect();
            const popup = list.getBoundingClientRect();
            if (popup.bottom <= anchor.top) return 'top';
            if (popup.top >= anchor.bottom) return 'bottom';
            if (popup.right <= anchor.left) return 'left';
            if (popup.left >= anchor.right) return 'right';
            return 'overlap';
        """))

    async def expect_placement(self, expected: str):
        actual = await self.placement()
        assert actual == expected, f"{self.label}: placement expected {expected!r}; found {actual!r}"

    async def open(self):
        if await self.placement() != "closed":
            return
        # aria-controls names the public listbox even when it is portalled.
        selector = await self.page.evaluate(self._expression("""
            return '[role=combobox][aria-controls="' +
                CSS.escape(control.getAttribute('aria-controls')) + '"]';
        """))
        await self.activate(selector)
        await self.page.wait_for(self._expression(
            "return control.getAttribute('aria-expanded') === 'true';"),
            f"{self.label}: expected open picker after activation", timeout=self.timeout)

    async def choose(self, value: str, *, options: Sequence[ChoiceOption],
                     selected: Sequence[str] | None = None):
        await self.open()
        await self.page.wait_for(self._expression("return control.getAttribute('aria-busy') !== 'true';"),
                                 f"{self.label}: options loaded", timeout=self.timeout)
        actual = await self.options()
        assert actual == list(options), (
            f"{self.label}: options expected {list(options)!r}; found {actual!r}")
        multiple = await self.page.evaluate(self._expression(
            "return list.getAttribute('aria-multiselectable') === 'true';"))
        if multiple and selected is None:
            raise ValueError("Supply expected selected keys for a multiple-choice action")
        assert any(row.value == value and not row.disabled for row in actual), (
            f"{self.label}: no enabled option {value!r}; found {actual!r}")
        selector = await self.page.evaluate(self._expression("""
            const row = options.find(row => row.getAttribute('data-value') === VALUE);
            return '#' + CSS.escape(row.id);
        """.replace("VALUE", json.dumps(value))))
        await self.activate(selector)
        expected = [value] if selected is None else list(selected)
        # Touch acknowledgement can precede the synthesized click. Wait for its
        # observable result without repeating an action that may toggle a value.
        try:
            await self.page.wait_for(self._expression("""
                const values = JSON.parse(control.closest('[data-values]').getAttribute('data-values'));
                return JSON.stringify(values) === JSON.stringify(EXPECTED);
            """.replace("EXPECTED", json.dumps(expected))),
                f"{self.label}: selected values", timeout=self.timeout)
        except TimeoutError:
            actual_selected = await self.selected_values()
            raise AssertionError(
                f"{self.label}: selection expected {expected!r}; found {actual_selected!r}") from None
