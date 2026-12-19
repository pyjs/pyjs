from pyjs.tooling.llvm import LLVM


def test_native_task_replay_matches_python():
    result = LLVM().assert_matches_python('''
from pyjs_examples.todo.native import main as replay
from pyjs_examples.todo.tests.test_sync import check_offline_edits

def main() -> None:
    check_offline_edits()
    replay()
''')
    assert result.native.returncode == 0
    assert result.native.stdout == "[x] Buy oat milk\n"
