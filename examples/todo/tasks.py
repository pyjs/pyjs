from pyjs import js


@js
class Task:
    def __init__(self, key: str, title: str):
        self.key = key
        self.title = title
        self.done = False


@js
class TaskList:
    def __init__(self):
        self.tasks: list[Task] = []

    def apply(self, key: str, action: str, title: str = "") -> None:
        if action == "add":
            self.tasks.append(Task(key, title))
            return
        # An offline edit to a deleted task must not bring it back.
        for index in range(len(self.tasks)):
            task = self.tasks[index]
            if task.key == key:
                if action == "rename":
                    task.title = title
                elif action == "delete":
                    self.tasks.pop(index)
                elif action == "complete" or action == "reopen":
                    task.done = action == "complete"
                return
