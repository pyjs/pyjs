from pyjs import js

from ..sync import Edit, Editor, Journal, replay
from ..tasks import TaskList


@js
def check_offline_edits() -> None:
    board = TaskList()
    board.apply("a", "add", "Buy milk")
    board.apply("b", "add", "Buy milk")
    board.apply("a", "rename", "Buy oat milk")
    board.apply("a", "complete")
    assert board.tasks[0].title == "Buy oat milk"
    assert board.tasks[0].done
    assert not board.tasks[1].done
    board.apply("a", "reopen")
    assert not board.tasks[0].done
    board.apply("a", "delete")
    board.apply("a", "rename", "Late edit")
    assert len(board.tasks) == 1
    assert board.tasks[0].key == "b"


@js
def check_journal() -> None:
    add = Edit(event="a", key="a", action="add", title="Buy milk")
    rename = Edit(event="b", key="a", action="rename", title="Buy oat milk")
    complete = Edit(event="c", key="a", action="complete")
    phone = Journal(history=[add], pending=[complete])
    restored = Journal.model_validate_json(phone.model_dump_json())
    assert replay(restored).tasks[0].done
    assert replay(restored).tasks[0].title == "Buy milk"
    for history in [[add, rename, complete], [add, complete, rename]]:
        synced = replay(Journal(history=history))
        assert synced.tasks[0].title == "Buy oat milk"
        assert synced.tasks[0].done

    editor = Editor()
    assert not editor.save("d", "   ")
    assert editor.save("e", "  Call home  ")
    assert editor.journal.pending[0].title == "Call home"
    assert len(Editor().journal.pending) == 0


def test_sync():
    check_offline_edits()
    check_journal()
