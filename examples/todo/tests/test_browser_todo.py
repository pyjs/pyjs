import pytest
from pyjs import js

from .test_sync import check_journal, check_offline_edits

pytestmark = pytest.mark.pyjs_web


@js
def test_shared_tasks_in_browser():
    check_offline_edits()
    check_journal()
