"""A combobox whose options come from a cancellable application search."""

from typing import cast

from pyjs import js
from pyjs.javascript import JSON
from pyjs.web.dom import AbortController, Element, document
from pyjs.web.domx import span
from pyjs.web.events import AbortSignal, Event, InputEvent
from pyjs.web.timers import clearTimeout, setTimeout
from pyjs.web.ui.choice import ChoiceItem
from pyjs.web.ui.combobox import Combobox


@js
class RemoteCombobox(Combobox):
    """Override load_options to return matching choices in display order."""

    debounce_ms = 200

    async def load_options(self, query: str, signal: AbortSignal) -> list[ChoiceItem]:
        raise NotImplementedError("Implement load_options for this search")

    def initialize(self):
        self._request: AbortController | None = None
        self._timer: int | None = None
        self._query: str | None = None
        self._composing = False
        self.input.addEventListener("compositionstart", self._composition_started)
        self.input.addEventListener("compositionend", self.on_input)
        super().initialize()

    def _cancel_search(self):
        clearTimeout(self._timer)
        self._timer = None
        if self._request is not None:
            self._request.abort()
            self._request = None
        self._query = None

    def _composition_started(self, event: Event):
        self._composing = True
        self._cancel_search()

    def on_input(self, event: Event):
        if event.type == "compositionend":
            self._composing = False
        # A final composition/input pair can arrive after Tab dismissed the popup.
        if document.activeElement is not self.input:
            return
        if self._composing or (event.type == "input" and cast(InputEvent, event).isComposing):
            return
        super().on_input(event)

    def open(self):
        super().open()
        if not self.is_open or self._composing:
            return
        query = self.input.value if self._editing else ""
        if self._query != query:
            self._cancel_search()
            self._query = query
            self.set_status(span("Loading options…"), busy=True)
            self._timer = setTimeout(self._search, self.debounce_ms)

    async def _search(self):
        self._timer = None
        query = self._query
        if query is None:
            return
        request = AbortController()
        self._request = request
        try:
            choices = await self.load_options(query, request.signal)
            if not request.signal.aborted:
                self._show_results(choices)
                self.set_status()
        except Exception:
            if not request.signal.aborted:
                self._query = None
                self.set_status(span("Options could not be loaded. Reopen to retry."))
        finally:
            if self._request is request:
                self._request = None

    def _show_results(self, choices: list[ChoiceItem]):
        rows = [choice.element for choice in choices]
        defaults: list[str] = JSON.parse(self.getAttribute("data-default-values") or "[]")
        retained = defaults + self.values
        results = [row.getAttribute("data-value") for row in rows]
        # A loader may reuse its option objects. Keep missing form values on
        # private rows so a retained key can reappear in a later result.
        for item in self.navigation.items:
            key = item.getAttribute("data-value")
            if key is not None and key in retained and key not in results:
                saved = ChoiceItem(key, item.getAttribute("data-label") or key).element
                saved.setAttribute("hidden", "")
                rows.append(saved)
        # A new query has its own ranking. Same-list refreshes use replace_items.
        self._replace_options(rows, results[0] if results else None)

    def _filter_options(self, query: str) -> int:
        # The source may match aliases or rank by relevance, even with no label match.
        return sum(1 for item in self.navigation.items if not item.hasAttribute("hidden"))

    def choose(self, item: Element):
        if not self.status.hasAttribute("data-message"):
            super().choose(item)

    def close(self):
        self._composing = False
        self._cancel_search()
        super().close()
        self.set_status()
