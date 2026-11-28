"""Ordered selection independent of rendering and form submission."""

from pyjs import js


@js
class Selection:
    def __init__(self, values: list[str] | None = None, *, multiple: bool = False):
        self.multiple = multiple
        self.values: list[str] = []
        if values is not None:
            self.set(values)

    @property
    def value(self) -> str | None:
        if self.multiple:
            raise ValueError("Use values for a multiple selection")
        return self.values[0] if self.values else None

    def set(self, values: list[str]):
        unique: list[str] = []
        for value in values:
            if value not in unique:
                unique.append(value)
        if not self.multiple and len(unique) > 1:
            raise ValueError("Single selection accepts at most one value")
        self.values = unique

    def choose(self, value: str):
        if not self.multiple:
            self.values = [value]
        elif value in self.values:
            self.values = [selected for selected in self.values if selected != value]
        else:
            self.values.append(value)

    def retain(self, available: list[str]):
        self.values = [value for value in self.values if value in available]
