"""Replay two offline changes through the same task logic as both clients."""

from pyjs_examples.todo.tasks import TaskList


def main() -> None:
    board = TaskList()
    board.apply("a", "add", "Buy milk")
    board.apply("a", "rename", "Buy oat milk")
    board.apply("a", "complete")
    for task in board.tasks:
        print(("[x] " if task.done else "[ ] ") + task.title)


if __name__ == "__main__":
    main()
