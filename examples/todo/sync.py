from typing import Literal

from pydantic import BaseModel
from pyjs import js
from pyjs.server import API, mutation

from .tasks import TaskList


@js
class Edit(BaseModel):
    event: str
    key: str
    action: Literal["add", "rename", "complete", "reopen", "delete"]
    title: str = ""


@js
class Journal(BaseModel):
    history: list[Edit] = []
    pending: list[Edit] = []


@js
class TodoAPI(API):
    @mutation
    async def exchange(self, edits: list[Edit]) -> list[Edit]:
        from asgiref.sync import sync_to_async

        from .models import exchange

        return await sync_to_async(exchange)(edits)


@js
def replay(journal: Journal) -> TaskList:
    result = TaskList()
    for edit in journal.history:
        result.apply(edit.key, edit.action, edit.title)
    for edit in journal.pending:
        result.apply(edit.key, edit.action, edit.title)
    return result


@js
async def synchronize(journal: Journal, api: TodoAPI) -> Journal:
    history = await api.exchange(journal.pending)
    return Journal(history=history)


@js
class Editor:
    def __init__(self):
        self.journal = Journal()
        self.editing = ""
        self.busy = False

    def restore(self, saved: str) -> None:
        if saved:
            self.journal = Journal.model_validate_json(saved)

    def save(self, event: str, text: str) -> bool:
        title = text.strip()
        if not title:
            return False
        if self.editing:
            edit = Edit(event=event, key=self.editing, action="rename", title=title)
        else:
            edit = Edit(event=event, key=event, action="add", title=title)
        self.journal.pending.append(edit)
        self.editing = ""
        return True

    def change(self, event: str, key: str, action: Literal["complete", "reopen", "delete"]) -> None:
        self.journal.pending.append(Edit(event=event, key=key, action=action))

    def status(self) -> str:
        count = len(self.journal.pending)
        if count == 0:
            return "No pending changes." if self.journal.history else "Sync to fetch tasks."
        if count == 1:
            return "1 change waiting to sync"
        return str(count) + " changes waiting to sync"
