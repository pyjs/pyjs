from typing import Literal, cast

from pyjs import js
from pyjs.server.django import DjangoFetchTransport
from pyjs.web.crypto import crypto
from pyjs.web.dom import localStorage, window
from pyjs.web.domx import CustomElement, form, h1, p, ref, tag, tw
from pyjs.web.events import Event
from pyjs.web.html import HTMLInputElement, PageTransitionEvent
from pyjs.web.ui.button import Button
from pyjs.web.ui.card import Card, CardAction, CardContent, CardDescription, CardHeader
from pyjs.web.ui.checkbox import Checkbox, CheckboxTarget
from pyjs.web.ui.field import Field, FieldContent, FieldGroup
from pyjs.web.ui.input import Input
from pyjs.web.ui.item import Item, ItemActions, ItemContent, ItemGroup, ItemTitle

from .sync import Editor, TodoAPI, replay, synchronize
from .tasks import Task


@js
class TaskRow:
    def __init__(self, app: TodoApp, task: Task):
        self.app = app
        self.task = task
        check = Checkbox(checked=task.done)
        check.setAttribute("aria-label", "Complete " + task.title)
        check.on_change(self.toggle)
        rename = Button("Edit", variant="outline", size="sm")
        rename.on_click(self.rename)
        delete = Button("Delete", variant="ghost", size="sm")
        delete.on_click(self.delete)
        style = tw("wrap-anywhere line-through text-slate-500") if task.done else tw("wrap-anywhere")
        title = ItemTitle(style, task.title)
        self.element = Item(
            CheckboxTarget(check), ItemContent(title), ItemActions(rename, delete),
            variant="outline", size="sm",
        )

    def toggle(self, event: Event):
        self.app.change(self.task.key, "reopen" if self.task.done else "complete")

    def rename(self, event: Event):
        self.app.edit(self.task)

    def delete(self, event: Event):
        self.app.change(self.task.key, "delete")


@js
class TodoApp(CustomElement):
    def __init__(self):
        super().__init__()
        self.sync_button = ref(Button("Sync", variant="outline"))
        self.sync_button.on_click(self.sync)
        self.status = ref(CardDescription({"role": "status"}))
        self.input = ref(Input(placeholder="What needs doing?", name="title"))
        self.input.setAttribute("aria-label", "Task title")
        self.save_button = ref(Button("Add"))
        self.save_button.setAttribute("type", "submit")
        self.cancel_button = ref(Button("Cancel", variant="ghost"))
        self.cancel_button.on_click(self.cancel)
        self.cancel_button.setAttribute("hidden", "")
        self.form = ref(form(
            Field(FieldContent(self.input), self.save_button, self.cancel_button,
                  orientation="horizontal"),
        ))
        self.form.addEventListener("submit", self.save)
        self.rows = ref(ItemGroup())
        tag(
            self,
            tag("main", tw("mx-auto max-w-xl px-3 py-10"),
                Card(
                    CardHeader(h1(tw("text-2xl font-bold"), "Tasks"),
                               self.status, CardAction(self.sync_button)),
                    CardContent(FieldGroup(self.form, self.rows)),
                ),
            ),
        )

    def initialize(self):
        self.editor = Editor()
        self.restore()
        self.reconnected()

    def reconnected(self):
        window.addEventListener("pagehide", self)
        window.addEventListener("pageshow", self)

    def disconnected(self):
        window.removeEventListener("pagehide", self)
        window.removeEventListener("pageshow", self)

    def handleEvent(self, event: PageTransitionEvent):
        if not event.persisted:
            return
        if event.type == "pagehide":
            # Retire the editor before a suspended sync can finish on return.
            self.editor = Editor()
        else:
            self.cancel(event)
            self.removeAttribute("inert")
            self.restore()

    def restore(self):
        self.editor.restore(localStorage.getItem("todo-journal") or "")
        self.render()

    def render(self):
        self.status.textContent = self.editor.status()
        self.rows.replaceChildren()
        tasks = replay(self.editor.journal).tasks
        if not tasks:
            self.rows.append(p(tw("text-slate-500 py-4 text-center"), "No tasks yet"))
        for task in tasks:
            self.rows.append(TaskRow(self, task).element)

    def persist(self):
        self.render()
        try:
            localStorage.setItem("todo-journal", self.editor.journal.model_dump_json())
        except Exception:
            self.status.textContent = "Could not save locally. Sync before closing."

    def change(self, key: str, action: Literal["complete", "reopen", "delete"]):
        if self.editor.busy or self.editor.editing:
            return
        self.editor.change(crypto.randomUUID(), key, action)
        self.persist()

    def edit(self, task: Task):
        if self.editor.busy or self.editor.editing:
            return
        self.editor.editing = task.key
        self.input.set_value(task.title)
        cast(HTMLInputElement, self.input.element).focus()
        self.save_button.element.textContent = "Save"
        self.cancel_button.removeAttribute("hidden")
        self.sync_button.setAttribute("disabled", "")
        self.rows.setAttribute("inert", "")

    def cancel(self, event: Event):
        self.editor.editing = ""
        self.input.set_value("")
        self.save_button.element.textContent = "Add"
        self.cancel_button.setAttribute("hidden", "")
        self.sync_button.removeAttribute("disabled")
        self.rows.removeAttribute("inert")

    def save(self, event: Event):
        event.preventDefault()
        if self.editor.busy:
            return
        if not self.editor.save(crypto.randomUUID(), self.input.get_value()):
            self.status.textContent = "Enter a task title."
            return
        self.cancel(event)
        self.persist()
        cast(HTMLInputElement, self.input.element).focus()

    async def sync(self, event: Event):
        editor = self.editor
        if editor.busy or editor.editing:
            return
        editor.busy = True
        self.setAttribute("inert", "")
        self.status.textContent = "Syncing…"
        try:
            api = TodoAPI(transport=DjangoFetchTransport(), timeout_ms=5000)
            journal = await synchronize(editor.journal, api)
        except Exception:
            journal = None
        if editor is not self.editor:
            return
        editor.busy = False
        self.removeAttribute("inert")
        if journal is None:
            self.status.textContent = "Sync failed. Changes kept. Try again."
            return
        editor.journal = journal
        self.persist()


def main():
    return TodoApp()
