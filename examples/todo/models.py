from django.db import models, transaction
from pyjs.server.errors import operation_error

from .sync import Edit


class RecordedEdit(models.Model):
    event = models.CharField(max_length=36, unique=True)
    key = models.CharField(max_length=36)
    action = models.CharField(max_length=10)
    title = models.TextField()


@transaction.atomic
def exchange(edits: list[Edit]) -> list[Edit]:
    for edit in edits:
        if not edit.key or not edit.event or len(edit.key) > 36 or len(edit.event) > 36:
            raise operation_error("Expected a task and edit identifier.")
        if edit.action == "add" and edit.key != edit.event:
            raise operation_error("The first edit identifies the task.")
        if edit.action in ("add", "rename") and not edit.title.strip():
            raise operation_error("Enter a title.")
        # A lost response can cause a whole batch to arrive again, even after
        # another client has renamed or deleted one of its tasks.
        row, created = RecordedEdit.objects.get_or_create(
            event=edit.event, defaults=edit.model_dump(exclude={"event"}),
        )
        if not created and Edit.model_validate(row, from_attributes=True) != edit:
            raise operation_error("Edit identifier already used.", status=409)
    return [Edit.model_validate(row, from_attributes=True)
            for row in RecordedEdit.objects.order_by("pk")]
