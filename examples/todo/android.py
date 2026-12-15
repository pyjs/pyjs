from pyjs.android import (
    Activity,
    Bundle,
    Button,
    Gravity,
    LayoutParams,
    LinearLayout,
    LinearLayoutParams,
    OnClickListener,
    TextView,
    View,
)
from pyjs.android.controls import CheckBox, EditText, ScrollView
from pyjs.android.dispatch import Handler, main_looper
from pyjs.java import run_sync
from pyjs.java.concurrent import Runnable, Thread
from pyjs.java.uuid import random_uuid

from .mobile import sync_with_server
from .sync import Editor, Journal, replay


class SyncResult(Runnable):
    def __init__(self, activity: TodoActivity, result: Journal | None):
        self.activity = activity
        self.result = result

    def run(self) -> None:
        if not self.activity.destroyed:
            self.activity.finish_sync(self.result)


class SyncWorker(Runnable):
    def __init__(self, activity: TodoActivity, journal: Journal):
        self.activity = activity
        self.journal = journal

    def run(self) -> None:
        handler = Handler(main_looper())
        try:
            result = run_sync(sync_with_server(self.journal, "http://10.0.2.2:8000"))
        except Exception:
            handler.post(SyncResult(self.activity, None))
            return
        handler.post(SyncResult(self.activity, result))


class Click(OnClickListener):
    def __init__(self, activity: TodoActivity, action: str, key: str = ""):
        self.activity = activity
        self.action = action
        self.key = key

    def onClick(self, view: View) -> None:
        self.activity.act(self.action, self.key)


class TodoActivity(Activity):
    def row(self) -> LinearLayout:
        row = LinearLayout(self)
        row.setOrientation(LinearLayout.HORIZONTAL)
        row.setGravity(Gravity.CENTER)
        return row

    def button(self, label: str, key: str = "") -> Button:
        button = Button(self)
        button.setText(label)
        button.setOnClickListener(Click(self, label, key))
        return button

    def onCreate(self, state: Bundle | None) -> None:
        super().onCreate(state)
        self.destroyed = False
        self.editor = Editor()
        self.prefs = self.get_shared_preferences("tasks", 0)
        self.editor.restore(self.prefs.get_string("journal", "") or "")
        root = LinearLayout(self)
        root.setOrientation(LinearLayout.VERTICAL)
        root.setPadding(32, 36, 32, 36)
        header = self.row()
        heading = TextView(self)
        heading.setText("Tasks")
        heading.setTextSize(28.0)
        heading.setLayoutParams(LinearLayoutParams(0, LayoutParams.WRAP_CONTENT, 1.0))
        header.addView(heading)
        self.sync_button = self.button("Sync")
        header.addView(self.sync_button)
        root.addView(header)
        self.status = TextView(self)
        self.status.setPadding(0, 12, 0, 32)
        root.addView(self.status)
        form = self.row()
        self.input = EditText(self)
        self.input.setId(101)
        self.input.setSingleLine(True)
        self.input.setHint("What needs doing?")
        self.input.setLayoutParams(LinearLayoutParams(0, LayoutParams.WRAP_CONTENT, 1.0))
        form.addView(self.input)
        self.save_button = self.button("Add")
        self.cancel_button = self.button("Cancel")
        form.addView(self.save_button)
        form.addView(self.cancel_button)
        root.addView(form)
        self.rows = LinearLayout(self)
        self.rows.setOrientation(LinearLayout.VERTICAL)
        root.addView(self.rows)
        scroll = ScrollView(self)
        scroll.setFitsSystemWindows(True)
        scroll.addView(root)
        self.setContentView(scroll)
        if state is not None:
            self.editor.editing = state.get_string("editing") or ""
        self.render()

    def onSaveInstanceState(self, state: Bundle) -> None:
        state.put_string("editing", self.editor.editing)
        super().onSaveInstanceState(state)

    def onDestroy(self) -> None:
        self.destroyed = True
        super().onDestroy()

    def render(self) -> None:
        editing = self.editor.editing != ""
        enabled = not self.editor.busy and not editing
        self.sync_button.setEnabled(enabled)
        self.save_button.setEnabled(not self.editor.busy)
        self.save_button.setText("Save" if editing else "Add")
        self.cancel_button.setVisibility(View.VISIBLE if editing else View.GONE)
        self.status.setText(self.editor.status())
        self.rows.removeAllViews()
        for task in replay(self.editor.journal).tasks:
            row = self.row()
            check = CheckBox(self)
            check.set_checked(task.done)
            check.setText(task.title)
            check.setLayoutParams(LinearLayoutParams(0, LayoutParams.WRAP_CONTENT, 1.0))
            check.setOnClickListener(Click(self, "reopen" if task.done else "complete", task.key))
            check.setEnabled(enabled)
            row.addView(check)
            edit = self.button("Edit", task.key)
            edit.setEnabled(enabled)
            row.addView(edit)
            delete = self.button("Delete", task.key)
            delete.setEnabled(enabled)
            row.addView(delete)
            self.rows.addView(row)

    def persist(self) -> None:
        self.prefs.edit().put_string("journal", self.editor.journal.model_dump_json()).apply()
        self.render()

    def act(self, action: str, key: str) -> None:
        if self.editor.busy:
            return
        if action == "Sync":
            self.editor.busy = True
            self.render()
            self.status.setText("Syncing…")
            Thread(SyncWorker(self, self.editor.journal)).start()
            return
        if action == "Edit":
            for task in replay(self.editor.journal).tasks:
                if task.key == key:
                    self.editor.editing = key
                    self.input.setText(task.title)
                    self.input.requestFocus()
            self.render()
            return
        if action == "Cancel":
            self.editor.editing = ""
            self.input.setText("")
            self.render()
            return
        event = random_uuid().toString()
        if action == "Add":
            if not self.editor.save(event, self.input.get_text().to_string()):
                self.status.setText("Enter a task title.")
                return
            self.input.setText("")
        elif action == "Delete":
            self.editor.change(event, key, "delete")
        elif action == "complete":
            self.editor.change(event, key, "complete")
        else:
            self.editor.change(event, key, "reopen")
        self.persist()

    def finish_sync(self, result: Journal | None) -> None:
        self.editor.busy = False
        if result is None:
            self.render()
            self.status.setText("Sync failed. Changes kept. Try again.")
        else:
            self.editor.journal = result
            self.persist()


def main() -> int:
    TodoActivity().onCreate(Bundle())
    return 0
