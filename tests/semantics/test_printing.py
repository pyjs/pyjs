from textwrap import indent

import pytest

from pyjs.testing.helpers import ad, at

from .helpers import assert_semantics, run_javascript


def test_print_accepts_zero_one_and_multiple_objects():
    assert_semantics(
        """\
        print()
        print("one")
        print(1, "two", 2.5)
        print(None, True, False)
        """
    )


def test_print_converts_present_optional_numbers_to_text():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def emit(value: int | None, decimal: float | None):
            print(value, end="!")
            print(decimal, flush=True)

        def main():
            emit(None, None)
            emit(47, 1.25)
            values: dict[str, int] = {"key": 0}
            value = values.get("key")
            absent = values.get("missing")
            print(value, [1])
            print(*[absent, value])
            print(absent, flush=True)

        main()
        """
    )


def test_print_preserves_statically_known_float_spelling():
    assert_semantics(
        """\
        print(1.0)
        print(6 / 3)
        print(-0.0)
        """
    )


def test_print_supports_sep_and_end():
    assert_semantics(
        """\
        print("left", "right", sep="|")
        print([1, 2], {"answer": 42}, sep=" | ")
        print((1, 2), {1, 2}, end="!\\n")
        print("same", end=" ")
        print("line")
        print(end="done")
        """
    )


def test_print_evaluates_flush_and_other_options_once_in_source_order():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def flag() -> bool:
            print("flush")
            return True

        @js
        def option(value: str) -> str:
            print(value)
            return value

        def main():
            print(1, 2, end=option("!"), flush=flag(), sep=option("|"))

        main()
        """
    )


def test_print_options_can_mutate_values_or_raise_before_string_conversion():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Item:
            def __str__(self) -> str:
                print("converted")
                return "item"

        @js
        def flag(values: list[int]) -> bool:
            values.append(2)
            return True

        @js
        def fail() -> bool:
            raise ValueError("stop")

        def main():
            values = [1]
            print(values, flush=flag(values))
            print("%s", values, flag(values))
            try:
                print(Item(), flush=fail())
            except ValueError:
                print("caught")

        main()
        """
    )


def test_print_options_use_host_output_even_with_a_local_process():
    assert_semantics(
        """\
        process = "sample"
        print(process, end="!")
        print(process, flush=True)
        """
    )


def test_print_preserves_unpacked_values_around_deferred_conversions():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Label:
            def __str__(self) -> str:
                return "item"

        @js
        def display(words: list[str]):
            print(*words, [3, 4], sep="|")
            print([3, 4], *words, sep="|")
            print(*words, Label(), *words)
            print(Label(), *words, flush=True)
            print(*(n * 2 for n in range(3)), [0], sep=",")
            print(*[Label(), Label()], sep=";")

        def main():
            display([])
            display(["alpha", "beta"])

        main()
        """
    )


def test_print_snapshots_expansions_before_options_and_converts_each_item():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def mutate(words: list[str]) -> bool:
            words.append("late")
            return True

        def main():
            words = ["alpha", "beta"]
            print(*words, words, flush=mutate(words))
            print(*[True, False], *[1.0, 2.5], sep="|")
            print(*[[1], [2]], end="!")

        main()
        """
    )


def test_print_evaluates_a_sole_starred_source_before_options_but_iterates_after():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def source(words: list[str]) -> list[str]:
            print("source")
            return words

        @js
        def option(words: list[str]) -> str:
            words.append("late")
            return "|"

        def main():
            words = ["early"]
            print(*source(words), sep=option(words))
            print(*source(words), "last", sep=option(words))
            print(*words)

        main()
        """
    )


def test_print_acquires_mapping_keys_after_options_for_a_sole_expansion():
    assert_semantics(
        """\
        from collections.abc import Iterable
        from typing import NotRequired, TypedDict
        from pyjs import js

        class Row(TypedDict):
            first: int
            late: NotRequired[int]

        @js
        def grow(row: Row) -> bool:
            row["late"] = 2
            return True

        @js
        def display(keys: Iterable[str], row: Row):
            print(*keys, flush=grow(row))

        def main():
            row: Row = {"first": 1}
            display(row, row)
            other: Row = {"first": 1}
            print(*other, flush=grow(other))

        main()
        """
    )


def test_print_keeps_containers_and_literal_strings_in_unions_and_erased_values():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def show(value: str | list[int]):
            print(value, "done")
            print(*[value], "done")

        @js
        def erased(first: object, second: object):
            print(first, second)
            print(first, second, sep="|", flush=True)

        def main():
            empty: list[int] = []
            show(empty)
            show("%s")
            show([1, 2])
            erased(empty, empty)
            erased("%s", [1, 2])
            erased({"x": 2}, {1})

        main()
        """
    )


def test_print_retains_dataclass_repr_without_an_explicit_repr_call():
    assert_semantics(
        """\
        from dataclasses import dataclass
        from pyjs import js

        @js
        @dataclass
        class Point:
            x: int
            y: int

        @js
        def show(point: Point | None, points: list[Point] | None):
            print("found:", point)
            print("points:", points)

        def main():
            p = Point(3, 4)
            print("p:", p)
            print("pts:", [p])
            print(p, "tail")
            print(p)
            print([p])
            show(p, [p])
            show(None, None)

        main()
        """
    )


def test_print_dataclass_fields_retain_nested_repr_without_other_prints():
    result, generated = run_javascript(
        """\
        from dataclasses import dataclass, field
        from pyjs import js

        @js
        @dataclass
        class Point:
            x: int

        @js
        class Hidden:
            def __repr__(self) -> str:
                return "hidden field"

        @js
        @dataclass
        class Path:
            points: list[Point]
            hidden: list[Hidden] = field(repr=False)

        def main():
            print(Path([Point(1), Point(2)], [Hidden()]))

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Path(points=[Point(x=1), Point(x=2)])\n"
    assert "hidden field" not in generated


def test_print_erased_containers_need_repr_even_if_the_item_has_str():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Badge:
            def __str__(self) -> str:
                return "badge"

            def __repr__(self) -> str:
                return "Badge(42)"

        @js
        def show(value: object):
            print("item", value)

        def main():
            badge = Badge()
            show(badge)
            show([badge])
            show({"key": badge})

        main()
        """
    )


def test_print_concrete_container_from_function_uses_python_representation():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def fields() -> dict[str, str]:
            return {"name": "value"}

        def main():
            print(fields())

        main()
        """
    )


def test_print_single_container_with_erased_items_uses_python_representation():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Badge:
            def __str__(self) -> str:
                return "badge"

            def __repr__(self) -> str:
                return "Badge(42)"

        @js
        def show(items: list[object], rows: dict[str, object]):
            print(items)
            print(rows)

        def main():
            badge = Badge()
            show([badge, None], {"key": badge})

        main()
        """
    )


def test_print_recursive_dataclass_guards_only_the_active_path():
    assert_semantics(
        """\
        from dataclasses import dataclass
        from pyjs import js

        @js
        @dataclass
        class Node:
            n: int
            parent: object = None

        def main():
            first = Node(1)
            first.parent = first
            print("found", first)
            second = Node(2, first)
            first.parent = [second]
            print([first, first])
            print(repr(second))

        main()
        """
    )


def test_outer_containers_stay_active_while_rendering_dataclass_fields():
    assert_semantics(
        """\
        from dataclasses import dataclass
        from pyjs import js

        @js
        class Tag:
            def __init__(self):
                self.calls = 0

            def __repr__(self) -> str:
                self.calls += 1
                return "tag"

        @js
        @dataclass
        class Box:
            items: object

        def main():
            tag = Tag()
            items: list[object] = [tag]
            for i in range(4):
                items.append(Box(items))
            print(items)
            print(tag.calls)
            rows: dict[str, object] = {"tag": tag}
            rows["box"] = Box(rows)
            print(rows, rows)
            print(tag.calls)

        main()
        """
    )


def test_dataclass_repr_clears_the_recursion_guard_after_a_field_raises():
    assert_semantics(
        """\
        from dataclasses import dataclass
        from pyjs import js

        @js
        class Item:
            def __init__(self):
                self.ready = False

            def __repr__(self) -> str:
                if not self.ready:
                    raise ValueError("wait")
                return "ready"

        @js
        @dataclass
        class Box:
            item: Item

        def main():
            item = Item()
            box = Box(item)
            items = [box]
            try:
                print(items)
            except ValueError:
                item.ready = True
            print(items)

        main()
        """
    )


def test_print_retains_repr_for_erased_values_and_uses_str_only_at_top_level():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Label:
            def __repr__(self) -> str:
                return "Label()"

        @js
        class Named(Label):
            def __str__(self) -> str:
                return "%s"

        @js
        def erased(value: object):
            print(value, "end")

        def main():
            erased(Label())
            name = Named()
            print(name)
            print("name:", name)
            print([name])
            print("items:", [name], {"name": name})

        main()
        """
    )


def test_print_nested_records_retain_repr_without_printing_the_item_directly():
    assert_semantics(
        """\
        from dataclasses import dataclass
        from typing import TypedDict
        from pyjs import js

        @js
        @dataclass
        class Point:
            x: int

        class Record(TypedDict):
            points: list[Point]

        def main():
            row: Record = {"points": [Point(3)]}
            print("rows:", [row])

        main()
        """
    )


def test_print_class_arguments_do_not_emit_constructor_source():
    result, _ = run_javascript(
        """\
        from pyjs import js

        @js
        class Point:
            def __init__(self, n: int):
                self.n = n

        @js
        def show(cls: type[Point] | None):
            print("optional:", cls)

        @js
        def mixed(value: type[Point] | str):
            print("value", value)
            print(value, "end")

        def main():
            print("cls:", Point)
            print(Point, "end", sep="|")
            print(*[Point, Point], sep=",")
            show(Point)
            show(None)
            mixed(Point)
            mixed("%s")

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "cls: <class 'Point'>", "<class 'Point'>|end", "<class 'Point'>,<class 'Point'>",
        "optional: <class 'Point'>", "optional: None",
        "value <class 'Point'>", "<class 'Point'> end", "value %s", "%s end",
    ]


def test_print_class_name_is_independent_of_static_members_and_inheritance():
    result, _ = run_javascript(
        """\
        from pyjs import js

        @js
        class Animal:
            name = "generic"

        @js
        class Pet(Animal):
            pass

        @js
        class Tool:
            @staticmethod
            def name() -> str:
                return "tool"

        def main():
            print(Animal, Animal(), Animal.name)
            print(Pet, Pet())
            print("tools", [Tool], Tool(), Tool.name())

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "<class 'Animal'> <Animal object> generic",
        "<class 'Pet'> <Pet object>",
        "tools [<class 'Tool'>] <Tool object> tool",
    ]


def test_print_default_instances_keep_the_class_name_without_exposing_fields():
    result, _ = run_javascript(
        """\
        from pyjs import js

        @js
        class Box:
            def __init__(self, n: int):
                self.n = n

        def main():
            box = Box(2)
            print(box)
            print("box:", box)
            print("boxes:", [box])

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "<Box object>", "box: <Box object>", "boxes: [<Box object>]",
    ]


def test_print_keeps_inherited_and_nested_client_method_replacements():
    result, _ = run_javascript(
        """\
        from pyjs import js

        @js
        class Item:
            @js
            def __str__(self) -> str:
                return "python str"

            @__str__.client
            def __str__(self) -> str:
                return "client str"

            @js
            def __repr__(self) -> str:
                return "python repr"

            @__repr__.client
            def __repr__(self) -> str:
                return "client repr"

        @js
        class Child(Item):
            pass

        def main():
            child = Child()
            print(child)
            print("item:", child, [child])

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "client str\nitem: client str [client repr]\n"


def test_typed_print_retains_only_needed_string_methods():
    result, generated = run_javascript(
        """\
        from pyjs import js

        @js
        class Item:
            def __init__(self, n: int = 42):
                self.n = n

            def __str__(self) -> str:
                return "item"

            def __repr__(self) -> str:
                return "unused representation"

            def count(self) -> int:
                return self.n

        @js
        class Replacement:
            def __str__(self) -> str:
                return "replacement"

        @js
        class Other:
            def value(self) -> int:
                return 9

            def __str__(self) -> str:
                return "unrelated string"

            def __repr__(self) -> str:
                return "unrelated representation"

        @js
        class Holder:
            def __init__(self, item: Item | Replacement):
                self.item = item

            def reset(self, value: Item | Replacement) -> None:
                numbers = [value + 1 for value in [1, 2]]
                self.item = value

        @js
        def show_count(holder: Holder):
            current = holder.item
            if isinstance(current, Item):
                print(current.count())
                print(Item(current.count()))
                count = current.count()
                print(Item(count))
                holder.reset(Replacement())
                print(holder.item)

        def main():
            other = Other()
            print(other.value())
            show_count(Holder(Item()))
            print(Item())
            print(*[Item()])
            print("label:", Item())

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "9\n42\nitem\nitem\nreplacement\nitem\nitem\nlabel: item\n"
    assert "unused representation" not in generated
    assert "unrelated string" not in generated
    assert "unrelated representation" not in generated


@pytest.mark.parametrize("action", [
    "print(holder.item)",
    "current = holder.item\nholder.reset()\nprint(current)",
    "other.reset()\nprint(holder.item)",
])
def test_stable_guard_excludes_unrelated_renderer(action):
    result, generated = run_javascript(
        f"""\
        from pyjs import js

        @js
        class Item:
            def __str__(self) -> str:
                return "ok"

        @js
        class Preview:
            def __str__(self) -> str:
                return "unused renderer"

        @js
        class Holder:
            def __init__(self, value: Item | Preview):
                self.item = value

            def reset(self) -> None:
                self.item = Preview()

        def main():
            holder = Holder(Item())
            other = Holder(Preview())
            if isinstance(holder.item, Item):
{indent(action, " " * 16)}

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "ok\n"
    assert "unused renderer" not in generated


@pytest.mark.parametrize("storage", ["object", "Item | Preview", "Base"])
@pytest.mark.parametrize("action", [
    "print(holder.item)",
    "print(repr(holder.item))",
    "print([holder.item])",
    "print({'result': holder.item})",
    "print((holder.item,))",
    "items = [holder.item]\nprint(*items)",
    "items = [holder.item]\nprint(items.copy())",
    "items = [holder.item]\nprint(next(iter(items)))",
    "items = [[holder.item]]\nprint([row[0] for row in items])",
    "emit(holder.item)",
    "read = lambda: holder.item\nprint(read())",
    "item, code = holder.item, 4\nprint(item, code)",
])
def test_print_uses_possible_replacements_after_a_guard(storage, action):
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "original"

            def __repr__(self) -> str:
                return "Original()"

        @js
        class Item(Base):
            pass

        @js
        class Preview(Base):
            def __str__(self) -> str:
                return "replacement"

            def __repr__(self) -> str:
                return "Preview()"

        @js
        class Holder:
            def __init__(self, item: {storage}):
                self.item = item

            def store(self, item: {storage}):
                self.item = item

        @js
        def emit(value: {storage}):
            print(value)

        @js
        def show(holder: Holder, replace: bool):
            alias = holder
            if isinstance(holder.item, Item):
                if replace:
                    alias.store(Preview())
{indent(action, " " * 16)}

        def main():
            show(Holder(Item()), False)
            show(Holder(Item()), True)

        main()
        """
    )


@pytest.mark.parametrize("other", ["repr(Child())", "[Child()]"])
def test_independent_repr_does_not_render_a_replacement(other):
    result, generated = run_javascript(
        f"""\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            def __repr__(self) -> str:
                return "child"

        @js
        class Sibling(Base):
            def __str__(self) -> str:
                return "sibling"

            def __repr__(self) -> str:
                return "unused sibling repr"

        @js
        class Holder:
            def __init__(self, value: Base):
                self.item = value

            def reset(self) -> None:
                self.item = Sibling()

        def main():
            holder = Holder(Child())
            if isinstance(holder.item, Child):
                holder.reset()
                print(holder.item)
            print({other})

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["sibling", "[child]" if other.startswith("[") else "child"]
    assert "unused sibling repr" not in generated


@pytest.mark.parametrize("receiver, argument, write, path", [
    ("Holder | Other", "Holder(Child())", "holder.reset()", "item"),
    ("Holder", "Holder(Child())", "replace(holder)", "item"),
    ("Holder", "Special(Child())", "holder.reset()", "item"),
    ("Redeclared", "Redeclared(Child())", "holder.reset()", "item"),
    ("Outer", "Outer(Holder(Child()))", "holder.reset()", "inner.item"),
    ("Erased", "Erased(Child())", "select(holder)", "item"),
])
def test_print_follows_replaced_fields_across_views(receiver, argument, write, path):
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            pass

        @js
        class Replacement(Base):
            def __str__(self) -> str:
                return "replacement"

        @js
        class Holder:
            def __init__(self, item: Base):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        @js
        class Other:
            def __init__(self, item: Base):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        @js
        class Special(Holder):
            def reset(self) -> None:
                self.item = Replacement()

        @js
        class Redeclared(Holder):
            item: Base

        @js
        class Outer:
            def __init__(self, inner: Holder):
                self.inner = inner

            def reset(self) -> None:
                self.inner = Holder(Replacement())

        @js
        def replace(holder: Holder | Other) -> None:
            holder.item = Replacement()

        @js
        class Erased:
            def __init__(self, item: object):
                self.item = item

            def reset(self, value: object) -> None:
                self.item = value

        @js
        def select(holder: Erased) -> None:
            items: list[object] = [Replacement()]
            holder.reset(items[0])

        @js
        def show(holder: {receiver}) -> None:
            if isinstance(holder.{path}, Child):
                {write}
                print(holder.{path})

        def main():
            show({argument})

        main()
        """
    )


@pytest.mark.parametrize("action", [
    "print(repr(captured))",
    "print(Record(value=holder.item))",
    "print(Envelope(holder.item))",
    "items: set[Child | Replacement] = {Child()}\nitems.clear()\nitems.add(holder.item)\nprint(items)",
    "items: set[Child | Replacement] = {Child()}\nitems.clear()\nitems.update([holder.item])\nprint(items)",
    "items: set[Child | Replacement] = {Child()}\nitems.clear()\nitems.symmetric_difference_update([holder.item])\nprint(items)",
])
def test_repr_follows_replacement_through_record_or_local(action):
    assert_semantics(
        f"""\
        from dataclasses import dataclass
        from typing import TypedDict

        from pyjs import js

        @js
        class Child:
            def __repr__(self) -> str:
                return "child"

        @js
        class Replacement:
            def __repr__(self) -> str:
                return "replacement"

        class Record(TypedDict):
            value: Child | Replacement

        @js
        @dataclass
        class Envelope:
            value: Child | Replacement

        @js
        class Holder:
            def __init__(self, item: Child | Replacement):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        def main():
            holder = Holder(Child())
            if isinstance(holder.item, Child):
                holder.reset()
                captured = holder.item
{indent(action, " " * 16)}

        main()
        """
    )


@pytest.mark.parametrize("transfer", [
    "read = lambda: sink.item\nsink = other\nprint(read())",
    "read = lambda: sink.item\nprint(read())\nsink = other",
    "read = lambda: sink.item\nrelay = lambda: read()\n"
    "read = lambda: relay() if not len([1]) else sink.item\n"
    "print(read())\nsink = other\nprint(relay())",
    "read = lambda: print(sink.item)\nrelay = lambda: read()\n"
    "relay()\nread = lambda: print(other.item)\nrelay()",
    "items = (sink.item for i in [1])\nsink = other\nprint(next(items))",
    "read = lambda: sink.item\nfor sink in [other]:\n    pass\nprint(read())",
    "read = lambda: sink.item\nfor box in [sink, other]:\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "items = (sink.item for i in [1])\nfor box in [sink, other]:\n"
    "    if isinstance(box.item, First):\n        items = (box.item for i in [1])\nprint(next(items))",
    "read = lambda: sink.item\nfor value in [First(), Second()]:\n    box = Sink(value)\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "read = lambda: sink.item\nfor value in [First(), None, Second()]:\n"
    "    if value is not None:\n        box = Sink(value)\n    else:\n        continue\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "items = (sink.item for i in [1])\nfor row in [[sink], [other]]:\n    for box in row:\n        pass\n"
    "    if isinstance(box.item, First):\n        items = (box.item for i in [1])\nprint(next(items))",
    "read = lambda: sink.item\nfor value in [First(), Second()]:\n"
    "    try:\n        box = Sink(value)\n    except ValueError:\n        continue\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "read = lambda: sink.item\nfor value in [First(), Second()]:\n"
    "    for i in [1]:\n        box = Sink(value)\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "read = lambda: sink.item\nfor value in [First(), Second()]:\n"
    "    for i in [1]:\n        pass\n    else:\n        box = Sink(value)\n"
    "    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
    "read = lambda: sink.item\ni = 0\nwhile i < 2:\n    box = Sink(First() if i == 0 else Second())\n"
    "    i += 1\n    if isinstance(box.item, First):\n        read = lambda: box.item\nprint(read())",
])
def test_print_deferred_field_read_observes_current_owner(transfer):
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class First:
            def __str__(self) -> str:
                return "first"

        @js
        class Second:
            def __str__(self) -> str:
                return "second"

        @js
        class Sink:
            def __init__(self, item: First | Second):
                self.item = item

        def main():
            sink = Sink(First())
            other = Sink(Second())
            if isinstance(sink.item, First):
{indent(transfer, " " * 16)}

        main()
        """
    )


@pytest.mark.parametrize("operation", [
    "1 in cache.save(read)",
    "cache.save(read).__contains__(1)",
    "1 not in cache.save(read)",
    "1 in cache.save(lambda: print(sink.item))",
    "if len([1]):\n    alias = read\nelse:\n    alias = lambda: None\n"
    "read = lambda: None\ncache.save(alias)",
    "if len([1]):\n    alias = read\nelse:\n    alias = cache.read\n"
    "read = lambda: None\ncache.save(alias)",
    "read = read if len([1]) else cache.read\ncache.save(read)",
    "read = (lambda: print(sink.item)) if len([1]) else cache.read\nread()\ncache.save(read)",
    "other = (lambda: None) if 1 in cache.save(read) else read\nother()",
    "cache.save((lambda: read)())",
    "cache.save((lambda: read if len([1]) else cache.read)())",
    "other = lambda: None\nread, other = other, read\ncache.save(other)",
    "other = lambda: None\nempty: list[Callable[[], None]] = []\n"
    "a, b, c = *empty, read, *[other, other]\nb()\ncache.save(a)",
    "other = lambda: None\nempty: list[Callable[[], None]] = []\n"
    "a, b, c = [*[other, other], read, *empty]\nb()\ncache.save(c)",
    "cache.save(lambda: read())",
    "inner = lambda: read()\nouter = lambda: inner()\nouter()\ncache.save(outer)",
    "make = lambda: (lambda: read())\nchosen = make()\nchosen()\ncache.save(chosen)",
    "make = lambda: (lambda: read())\nmake()()\ncache.save(make())",
])
def test_print_callback_saved_by_forwarded_static_receiver(operation):
    assert_semantics(
        f"""\
        from collections.abc import Callable
        from pyjs import js

        @js
        def contains(value: int) -> bool:
            return value == 1

        @js
        class Bag:
            @staticmethod
            @js.inline(call=contains)
            def __contains__(value: int) -> bool:
                return contains(value)

        @js
        class Cache:
            def __init__(self, read: Callable[[], None]):
                self.read = read

            def save(self, read: Callable[[], None]) -> Bag:
                self.read = read
                return Bag()

        @js
        class First:
            def __str__(self) -> str:
                return "first"

        @js
        class Second:
            def __str__(self) -> str:
                return "second"

        @js
        class Sink:
            def __init__(self, item: First | Second):
                self.item = item

        def main():
            cache = Cache(lambda: None)
            for sink in [Sink(First()), Sink(Second())]:
                if isinstance(sink.item, First):
                    read = lambda: print(sink.item)
                    read()
{indent(operation, " " * 20)}
            cache.read()

        main()
        """
    )

@pytest.mark.parametrize("factory", ["make_item", "lambda: Replacement()"])
@pytest.mark.parametrize("receiver", ["Relay()", "relay"])
def test_print_follows_call_result_instead_of_property_getter(factory, receiver):
    assert_semantics(
        f"""\
        from typing import Callable

        from pyjs import js

        @js
        class Original:
            def __str__(self) -> str:
                return "original"

        @js
        class Replacement:
            def __str__(self) -> str:
                return "replacement"

        @js
        def make_item() -> object:
            return Replacement()

        @js
        class Relay:
            @property
            def picker(self) -> Callable[[], object]:
                return {factory}

        @js
        class Sink:
            def __init__(self, item: object):
                self.item = item

            def set(self, item: object) -> None:
                self.item = item

        def main():
            relay = Relay()
            sink = Sink(Original())
            if isinstance(sink.item, Original):
                sink.set({receiver}.picker())
                print(sink.item)

        main()
        """
    )


def test_newly_reached_renderer_can_add_a_caller_to_a_print_helper():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            pass

        @js
        class Sibling(Base):
            def __str__(self) -> str:
                return "sibling"

        @js
        class Inner:
            def __init__(self, item: Child | Sibling):
                self.item = item

            def reset(self) -> None:
                self.item = Sibling()

        @js
        def emit(item: Child | Sibling) -> None:
            print(item)

        @js
        class Injected:
            def __str__(self) -> str:
                h = Inner(Child())
                if isinstance(h.item, Child):
                    h.reset()
                    emit(h.item)
                return "outer"

        @js
        class Start:
            def __str__(self) -> str:
                return "start"

        @js
        class Outer:
            def __init__(self, item: Start | Injected):
                self.item = item

            def reset(self) -> None:
                self.item = Injected()

        def main():
            emit(Child())
            h = Outer(Start())
            if isinstance(h.item, Start):
                h.reset()
                print(h.item)

        main()
        """
    )


@pytest.mark.parametrize("guard", ["item is not None", "isinstance(item, Base)", "isinstance(item, Child)"])
@pytest.mark.parametrize("store", ["sink.item = item", "sink.set(item)"])
def test_print_follows_replacement_allowed_by_local_guard(guard, store):
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            pass

        @js
        class Sibling(Base):
            def __str__(self) -> str:
                return "sibling"

        @js
        class Holder:
            def __init__(self, item: Child | Sibling | None):
                self.item = item

            def reset(self) -> None:
                self.item = Sibling()

        @js
        class Sink:
            def __init__(self, item: Child | Sibling):
                self.item = item

            def set(self, item: Child | Sibling) -> None:
                self.item = item

        def main():
            holder = Holder(Child())
            sink = Sink(Child())
            if not isinstance(holder.item, Sibling) and isinstance(sink.item, Child):
                holder.reset()
                item = holder.item
                if {guard}:
                    {store}
                print(sink.item)

        main()
        """
    )


@pytest.mark.parametrize("operation", ["min(items)", "items.sort()"])
def test_runtime_comparison_can_receive_more_than_the_direct_arguments(operation):
    assert_semantics(
        f"""\
        from __future__ import annotations
        from pyjs import js

        @js
        class Entry:
            def __str__(self) -> str:
                return "entry"

            def __lt__(self, other: Entry | Marker) -> bool:
                box = Box(Entry())
                if isinstance(box.value, Entry):
                    box.store(other)
                    print(box.value)
                return False

        @js
        class Marker:
            def __str__(self) -> str:
                return "marker"

            def __lt__(self, other: Entry | Marker) -> bool:
                return True

        @js
        class Box:
            def __init__(self, value: Entry | Marker):
                self.value = value

            def store(self, value: Entry | Marker) -> None:
                self.value = value

        def main():
            item = Entry()
            print(item < Entry())
            items: list[Entry | Marker] = [Marker(), item]
            {operation}

        main()
        """
    )


@pytest.mark.parametrize("storage", ["parameter", "field", "swap"])
@pytest.mark.parametrize("source, copy, write, result", [
    ("[[1]]", "saved = rows.copy()", "rows.append(holder.item)", "saved"),
    ("[[1]]", "saved = rows.copy()", "rows.append(holder.item)", "saved[-1]"),
    ("[[1]]", "saved = [*rows]", "rows.append(holder.item)", "saved"),
    ("[[1]]", "saved = rows + rows", "rows.append(holder.item)", "saved"),
    ("[[1]]", "saved: list[list[int] | Replacement] = [[2]]\nsaved.extend(rows)", "rows.append(holder.item)", "saved"),
    ("{0: [1]}", "saved = rows.copy()", "rows[0] = holder.item", "saved"),
    ("{0: [1]}", "saved: dict[int, list[int] | Replacement] = {1: [2]}\nsaved.update(rows)", "rows[0] = holder.item", "saved"),
])
def test_print_copy_keeps_writes_from_earlier_calls(storage, source, copy, write, result):
    rows_type = "dict[int, list[int] | Replacement]" if source.startswith("{") else "list[list[int] | Replacement]"
    through_field = storage != "parameter"
    if storage == "swap":
        copy = f"fresh: {rows_type} = {source}\n{copy}\ndata.rows = fresh"
        write = write.replace("rows", "fresh")
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class Replacement:
            def __repr__(self) -> str:
                return "Replacement()"

            def __str__(self) -> str:
                return "replacement"

        @js
        class Holder:
            def __init__(self, item: list[int] | Replacement):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        @js
        class Store:
            def __init__(self) -> None:
                self.rows: {rows_type} = {source}

        @js
        def step(data: {"Store" if through_field else rows_type}, holder: Holder) -> None:
            rows = {"data.rows" if through_field else "data"}
            if isinstance(holder.item, list):
                holder.reset()
{indent(copy, " " * 16)}
                {write}
                print({result})

        def main():
            data: {"Store" if through_field else rows_type} = {"Store()" if through_field else source}
            step(data, Holder([7]))
            step(data, Holder([8]))

        main()
        """
    )


@pytest.mark.parametrize("action, result", [
    ("row: list[list[int] | Replacement] = [[0]]\nfor row in store.rows[:1]:\n    pass\nsaved = row.copy()\nrow.append(holder.item)", "saved[-1]"),
    ("row: list[list[int] | Replacement] = [[0]]\nfor row in store.rows:\n    break\nsaved = row.copy()\nrow.append(holder.item)", "saved[-1]"),
    ("row, = store.rows[:1]\nsaved = row.copy()\nrow.append(holder.item)", "saved[-1]"),
    ("group = {0: store.rows[:1]}\nrow, = group[0]\nsaved = row.copy()\nrow.append(holder.item)", "saved[-1]"),
    ("copies = [row.copy() for row in store.rows]\nsaved = copies[0]\nstore.rows[-1].append(holder.item)", "saved[-1]"),
    *[
        (f"{setup}\ncopies = [row.copy() for row in {source}]\n"
         "item = copies[0][-1]\nstore.rows[-1].append(holder.item)", "item")
        for setup, source in (
            ("", "[*store.rows]"),
            ("local: list[list[list[int] | Replacement]] = []\nlocal.extend(store.rows)", "local"),
            ("local: list[list[list[int] | Replacement]] = []\nlocal.extend(store.rows)", "local.copy()"),
        )
    ],
    *[
        (f"row = {source}[0]\nitem = row.copy()[-1]\nstore.rows[-1].append(holder.item)", "item")
        for source in ("[*store.rows]", "store.rows.copy()", "store.rows[:]", "list(store.rows)")
    ],
    ("store.boxes.append(Box([[1]]))\ncopies = [box.data.copy() for box in store.boxes]\n"
     "item = copies[0][-1]\nstore.boxes[-1].data.append(holder.item)", "item"),
])
def test_print_snapshot_of_loop_element_from_earlier_call(action, result):
    assert_semantics(
        f"""\
        from pyjs import js

        @js
        class Replacement:
            def __str__(self) -> str:
                return "replacement"

        @js
        class Holder:
            def __init__(self, item: list[int] | Replacement):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        @js
        class Box:
            def __init__(self, data: list[list[int] | Replacement]):
                self.data = data

        @js
        class Store:
            def __init__(self):
                self.rows: list[list[list[int] | Replacement]] = []
                self.boxes: list[Box] = []

        @js
        def step(store: Store, holder: Holder) -> None:
            if isinstance(holder.item, list):
                holder.reset()
                store.rows.append([[1]])
{indent(action, " " * 16)}
                print({result})

        def main():
            store = Store()
            step(store, Holder([2]))
            step(store, Holder([3]))

        main()
        """
    )

def test_print_replaced_field_yielded_from_a_generator():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            pass

        @js
        class Replacement(Base):
            def __str__(self) -> str:
                return "replacement"

        @js
        class Holder:
            def __init__(self, item: Base):
                self.item = item

            def reset(self) -> None:
                self.item = Replacement()

        @js
        def items(holder: Holder, replace: bool):
            if isinstance(holder.item, Child):
                if replace:
                    holder.reset()
                yield holder.item

        def main():
            print(next(items(Holder(Child()), True)))
            for item in items(Holder(Child()), False):
                print(item)

        main()
        """
    )


def test_print_preserves_python_class_names_for_escaped_bindings():
    result, _ = run_javascript(
        """\
        from pyjs import js

        @js
        class default:
            name = "custom"

        @js
        class switch(default):
            pass

        def main():
            print(default, default(), default.name)
            print([default, switch])
            print(*[switch, switch()])

        main()
        """
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "<class 'default'> <default object> custom",
        "[<class 'default'>, <class 'switch'>]",
        "<class 'switch'> <switch object>",
    ]


def test_print_keeps_typed_dict_fields_through_unions_erasure_and_nested_values():
    assert_semantics(
        """\
        from typing import NotRequired, TypedDict
        from pyjs import js

        class Row(TypedDict):
            score: int
            toString: str
            __repr__: str
            parent: NotRequired[object]

        @js
        def erased(record: object):
            print(1, record)
            print(*[record], sep="|")
            print("nested", [record], {"row": record})

        @js
        def mixed(record: Row | bool):
            print(1, record)

        @js
        def named(record: Row | str):
            print(record, "done")

        def main():
            row: Row = {"score": 42, "toString": "label", "__repr__": "%d"}
            erased(row)
            mixed(row)
            mixed(False)
            named(row)
            named("%s")
            print("direct", row)
            row["parent"] = row
            erased(row)

        main()
        """
    )


def test_print_dispatches_mixed_custom_strings_after_options_and_formats_booleans():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class Label:
            def __str__(self) -> str:
                print("convert")
                return "%d"

        @js
        def flag() -> bool:
            print("flag")
            return True

        @js
        def show(value: Label | str, flags: list[bool | None]):
            print(value, 4)
            print(*[value], flush=flag())
            print(*flags, sep="|")

        def main():
            show(Label(), [False, True, None])
            show("%s", [])

        main()
        """
    )


def test_print_optional_or_unpacked_leading_strings_are_not_format_templates():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def output(value: str | None):
            print(value, "fruit")

        @js
        def other(value: object, either: int | str):
            print(value, 6)
            print(either, 7)

        def main():
            output("%s")
            output(None)
            other("%i", "%o")
            print(*["%s", "fruit"])

        main()
        """
    )


def test_print_formats_none_from_an_optional_value():
    assert_semantics(
        """\
        values: dict[str, int] = {"present": 1}
        print(values.get("present"), values.get("missing"))
        """
    )

    at(
        """\
        def main(value: int | None):
            print(value)
        """,
        """
        def main(value: int | None) -> None:
            print(value)
        """,
        """
        export function main(value) {
            console.log(((value)=>value===null?'None':value)(value));
        }
        """,
    )


def test_print_evaluates_expressions_that_return_none():
    assert_semantics(
        """\
        values = [1]
        print(None)
        print(values.clear())
        print(len(values))
        """
    )
    at(
        """\
        def main(values: list[int]):
            print(None)
            print(values.clear())
        """,
        """
        def main(values: list__int) -> None:
            print(None)
            print(values.[list__int]clear!())
        """,
        """
        export function main(values) {
            console.log('None');
            console.log(((values.length = 0, null), 'None'));
        }
        """,
    )


def test_none_text_conversion_evaluates_the_operand_once():
    assert_semantics('''
        from pyjs import js

        @js
        def record(label: str) -> None:
            print(label)
            if label == "fail":
                raise ValueError(label)

        print(str(record("str")), repr(record("repr")))
        print(f"{record('text')}/{record('converted')!r}")
        print(str(None), repr(None), f"{None}")
        try:
            print(f"before {record('fail')} after")
        except ValueError:
            print("caught")
    ''')


def test_print_has_concise_javascript_for_default_and_custom_separators():
    at(
        """\
        def main():
            print(1, "two")
            print("left", "right", sep="|")
        """,
        """
        def main() -> None:
            print(1, 'two')
            print('left', 'right', sep='|')
        """,
        """
        export function main() {
            console.log(1, 'two');
            console.log(['left', 'right'].join('|'));
        }
        """,
    )


def test_custom_print_text_stringifies_statically_known_containers():
    at(
        """\
        def main():
            values: list[int] = [1, 2]
            print(values, {"answer": 42}, sep=" | ")
        """,
        """
        def main() -> None:
            values: list[int] = [1, 2]
            print(values, {'answer': 42}, sep=' | ')
        """,
        """
        import { print_value as $print_value, write_print as $write_print } from './pyjs.python.js';

        export function main() {
            var values = [1, 2];
            $write_print([[values, $print_value], [new Map([['answer', 42]]), $print_value]], {sep: ' | '});
        }
        """,
    )


def test_print_uses_the_float_runtime_only_for_float_values():
    at(
        """\
        def main(value: float):
            print(1, value)
        """,
        """
        def main(value: float) -> None:
            print(1, $float_string(value))
        """,
        """
        import { float_string as $float_string } from './pyjs.python.js';

        export function main(value) {
            console.log(1, $float_string(value));
        }
        """,
    )


def test_f_strings_format_common_numeric_values():
    assert_semantics(
        """\
        value = 1.234
        count = 42
        negative = -42
        ratio = 0.256
        print(f"{value:.2f}")
        print(f"{count:05d}")
        print(f"{negative:05d}")
        print(f"{ratio:.1%}")
        print(f"{-0.0:.2f}")
        print(f"{-0.0:06.2f}")
        print(f"{value:8.2f}")
        print(f"{value:f}")
        print(f"{ratio:%}")
        print(f"{value:.3e}")
        print(f"{-0.0:.2e}")
        print(f"{1200.0:12.2E}")
        print(f"{value:e}")
        print(f"{1e10:.1e}")
        print(f"{1e-10:.1e}")
        print(f"{-12.3:012.2e}")
        print(f"{float('inf'):010.2e}")
        print(f"{float('-inf'):10.2E}")
        print(f"{float('nan'):.2e}")
        """
    )


def test_numeric_f_strings_preserve_formatting_in_javascript():
    at(
        """\
        def main():
            value = 1.234
            count = 42
            fixed = f"{value:.2f}"
            padded = f"{count:05d}"
            scientific = f"{value:.3e}"
        """,
        """
        def main() -> None:
            value: float = 1.234
            count: int = 42
            fixed: str = f'{value:.2f}'
            padded: str = f'{count:05d}'
            scientific: str = f'{value:.3e}'
        """,
        """
        export function main() {
            var value = 1.234;
            var count = 42;
            var fixed = ((value)=>{const negative=value<0||Object.is(value,-0);return (negative?'-':'')+Math.abs(Number(value)).toFixed(2);})(value);
            var padded = ((value) => {const negative=value<0||Object.is(value,-0);return (negative?'-':'') + (String(Math.abs(Math.trunc(value)))).padStart(5 - (negative?1:0), '0');})(count);
            var scientific = ((value)=>{const negative=value<0||Object.is(value,-0);return (negative?'-':'')+(Number.isNaN(Math.abs(Number(value)))?'nan':Number.isFinite(Math.abs(Number(value)))?(Math.abs(Number(value)).toExponential(3)).replace(/([eE][+-])(\\d)$/,(_, exponent, digit) => exponent + '0' + digit):'inf');})(value);
        }
        """,
    )


def test_unsupported_f_string_format_has_a_focused_diagnostic():
    ad(
        """\
        def main():
            value = 42
            print(f"{value:#x}")
        """,
        """
          File "unsupported_format.py", line 3
            print(f"{value:#x}")
                          ^^^
        pyjs.CompilationError: f-string format specification '#x' is not supported [PYJS2001]
        help: Use d, e, E, f, or % with optional zero padding, width, and precision.
        """,
        filename="unsupported_format.py",
    )


def test_dynamic_f_string_format_has_a_focused_diagnostic():
    ad(
        """\
        def main():
            value = 1.25
            precision = 2
            print(f"{value:.{precision}f}")
        """,
        """
          File "dynamic_format.py", line 4
            print(f"{value:.{precision}f}")
                          ^^^^^^^^^^^^^^
        pyjs.CompilationError: dynamic f-string format specifications are not supported [PYJS2001]
        help: Use a constant d, e, E, f, or % format specification.
        """,
        filename="dynamic_format.py",
    )


def test_invalid_supported_format_combinations_have_focused_diagnostics():
    ad(
        """\
        def main():
            print(f"{42:.2d}")
        """,
        """
          File "integer_precision.py", line 2
            print(f"{42:.2d}")
                       ^^^^
        pyjs.CompilationError: precision is not allowed with integer f-string formatting [PYJS2001]
        help: Remove the precision from the d format specification.
        """,
        filename="integer_precision.py",
    )

    ad(
        """\
        def main():
            print(f"{1.25!r:.2f}")
        """,
        """
          File "formatted_conversion.py", line 2
            print(f"{1.25!r:.2f}")
                    ^^^^^^^^^^^^
        pyjs.CompilationError: f-string conversions cannot be combined with numeric formatting [PYJS2001]
        help: Apply !s or !r without a numeric format specification.
        """,
        filename="formatted_conversion.py",
    )


def test_numeric_f_string_format_rejects_incompatible_values():
    ad(
        """\
        def main():
            value = "42"
            print(f"{value:05d}")
        """,
        """
          File "incompatible_format.py", line 3
            print(f"{value:05d}")
                     ^^^^^
        pyjs.CompilationError: Format code 'd' does not support str [PYJS1104]
        help: Format a compatible numeric value.
        """,
        filename="incompatible_format.py",
    )


def test_required_function_arguments_accept_keywords():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def subtract(a: int, b: int) -> int:
            return a - b

        print(subtract(b=2, a=5))
        print(subtract(8, b=3))
        """
    )
