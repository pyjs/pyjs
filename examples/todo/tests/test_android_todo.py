import pytest
from pyjs.android.testing import application_context, by_id, by_text, launch, recreate

from ..android import TodoActivity
from .test_sync import check_journal, check_offline_edits

pytestmark = pytest.mark.pyjs_android_jvm


def test_shared_tasks_on_android() -> None:
    check_offline_edits()
    check_journal()


def test_android_restores_pending_edits() -> None:
    prefs = application_context().get_shared_preferences("tasks", 0)
    prefs.edit().clear().commit()
    launch(TodoActivity)
    by_id(101).replace_text("Buy milk")
    by_id(101).close_keyboard()
    by_text("Add").click()
    by_text("Buy milk").click()
    recreate()
    by_text("Buy milk").assert_displayed()
    by_text("2 changes waiting to sync").assert_displayed()
    by_text("Delete").click()
    by_text("Buy milk").assert_absent()
