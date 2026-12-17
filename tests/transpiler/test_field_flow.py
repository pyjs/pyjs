"""A field proof belongs to a particular read of a particular receiver."""

import sys
from textwrap import indent

import pytest

from pyjs.analysis.analyzer import JS_ENVIRONMENT
from pyjs.analysis.diagnostics import CompilationError
from pyjs.analysis.source import analyze_source
from pyjs.java.analysis import JVM_ENVIRONMENT
from pyjs.native.analysis import NATIVE_ENVIRONMENT
from pyjs.testing.helpers import at
from pyjs.webassembly.analysis import WEBASSEMBLY_ENVIRONMENT

ENVIRONMENTS = [JS_ENVIRONMENT, JVM_ENVIRONMENT, NATIVE_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT]

SOURCE = '''
from pyjs import js

@js
class Published:
    def share(self) -> int:
        return 7

@js
class Draft:
    pass

@js
class Box:
    def __init__(self):
        self.item: Draft | Published = Published()
        self.count = 0
        self.entries: list[int] = [1, 2]

    def replace(self) -> None:
        self.item = Draft()

    def observe(self) -> int:
        return self.count

    def increment(self, value: int) -> int:
        n = value
        return n + 1

    def __add__(self, value: int) -> int:
        self.replace()
        return value

    def add_self(self, value: int) -> int:
        return self + 1

    def add_other(self, other: "Box", value: int) -> int:
        alias = other
        return alias + 1

    @property
    def change(self) -> int:
        self.replace()
        return 1

    def __bool__(self) -> bool:
        self.replace()
        return True

@js
def increment(value: int) -> int:
    return value + 1

@js
def replace(box: Box) -> None:
    box.item = Draft()

@js
def observe(box: Box) -> int:
    return box.count

@js
def identity(box: Box) -> Box:
    return box

@js
def watch(box: Box) -> int:
    return identity(box).observe()

@js
def edit(box: Box) -> None:
    box.replace()

@js
def relay(first: Box, second: Box) -> Box:
    edit(box=second)
    return identity(first)
'''


def guarded(body, *, args="", setup="box = Box()\nother = Box()"):
    return (SOURCE + f"\ndef main({args}) -> int:\n" + indent(setup, "    ")
            + "\n    if isinstance(box.item, Published):\n" + indent(body, "        ")
            + "\n    return 0\n")


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("body", [
    "box.replace()",
    "alias = box\nalias.replace()",
    "alias = box\nother = alias\nother.replace()",
    "alias = other if box.count else box\nalias.replace()",
    "replace(box)",
    "edit(box)",
    "alias = identity(box)\nedit(alias)",
    "n = box.add_self(1)",
    "n = other.add_other(box, 1)",
    "n = other.add_other(value=1, other=box)",
    "relay(other, box)",
    "alias = box\nother = alias\nrelay(box, other)",
    "alias = other\nif box.count:\n    alias = box\nedit(alias)",
    "alias = box\nif isinstance(box.item, Published):\n    alias.replace()",
    "ignored = box.change",
    "if box:\n    pass",
    "try:\n    box.replace()\nfinally:\n    pass",
    "try:\n    assert box.count, str(box.change)\nexcept AssertionError:\n    pass",
    "while box.count > 0:\n    box.replace()",
    "if box.count:\n    box.replace()",
    "box.count = 1\n" * 132,
])
def test_uncertain_read_requires_common_member(environment, body):
    with pytest.raises(CompilationError, match="share"):
        analyze_source(guarded(body + "\nreturn box.item.share()"), wrap=False, environment=environment)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_super_lookup_does_not_make_the_receiver_an_exact_parent(environment):
    source = SOURCE + '''
@js
class Base:
    def perform(self, box: Box) -> None:
        self.edit(box)

    def edit(self, box: Box) -> None:
        pass

@js
class Child(Base):
    def edit(self, box: Box) -> None:
        box.replace()

    def check(self, box: Box) -> int:
        if isinstance(box.item, Published):
            super().perform(box)
            return box.item.share()
        return 0

def main() -> int:
    return Child().check(Box())
'''
    analyze_source(source.replace("super()", "Base()"), wrap=False, environment=environment)
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


@pytest.mark.parametrize("environment", [JVM_ENVIRONMENT, NATIVE_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT])
def test_qualified_constructors_and_field_guards(environment, tmp_path, monkeypatch):
    name = "field_flow_constructors"
    (tmp_path / f"{name}.py").write_text("""
from collections.abc import Callable

class Plain:
    pass

class Run:
    def __init__(self, action: Callable[[], None]):
        action()
""")
    monkeypatch.syspath_prepend(str(tmp_path))
    source = f"import {name} as module\n" + guarded("module.Plain()\nreturn box.item.share()")
    try:
        analyze_source(source, wrap=False, environment=environment)
        with pytest.raises(CompilationError, match="share"):
            analyze_source(source.replace("module.Plain()", "module.Run(box.replace)"),
                           wrap=False, environment=environment)
    finally:
        sys.modules.pop(name, None)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("body", [
    "other.replace()",
    "alias = other\nalias.replace()",
    "box.count = 3",
    "a = {box.count: 1}\nb = {'key'}",
    "n = len(box.entries)",
    "box.entries.append(3)",
    "box.entries.extend([3])",
    "n = box.entries.pop()",
    "n = box.entries[0]",
    "lookup = {1: 2}\nn = lookup[1]",
    "if len(box.entries) > 0:\n    return box.item.share()",
    "n = increment(box.count)",
    "n = box.increment(box.count)",
    "print('debug')",
    "s = str(box.count)",
    "a = box.observe()",
    "a = observe(box)",
    "replace(other)",
    "ignored = watch(box)",
    "edit(box=other)",
    "relay(second=other, first=box)",
    "alias = other\nedit(alias)\nalias = box",
    "if box.count:\n    box.replace()\n    return 0",
])
def test_known_effects_preserve_field(environment, body):
    source = guarded(body + "\nreturn box.item.share()")
    with analyze_source(source, wrap=False, environment=environment) as analysis:
        assert "share" in analysis.types


def test_keyword_read_cannot_assume_an_expanded_iterator_preserved_a_field():
    source = guarded("return collect(*items, extra=box.item.share())",
                     setup="box = Box()\nitems = stream(box)")
    source = source.replace("def main(", '''
from collections.abc import Iterator

@js
def stream(owner: Box) -> Iterator[int]:
    owner.replace()
    yield 1

@js
def collect(n: int, *, extra: int) -> int:
    return extra

def main(''')
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("use", ["box.item.share()", "use(box.item)"])
def test_invalidated_field_reports_the_intervening_call(use):
    source = guarded("box.replace()\nreturn " + use)
    source = source.replace("def main(", "@js\ndef use(item: Published) -> int:\n    return 1\n\ndef main(")
    with pytest.raises(CompilationError) as caught:
        analyze_source(source, wrap=False)
    diagnostic = caught.value.diagnostic
    assert "local" in diagnostic.help[0]
    label, = diagnostic.secondary
    assert source[label.span.start:label.span.end] == "box.replace()"


@pytest.mark.parametrize("operation", [
    "callback.append(3)", "n = len(callback)", "n = callback[0]",
    "print(callback)", "s = str(callback)", "n = add(callback)",
    "items = {callback}", "items = {(callback,): 2}",
    "box.entries.append(callback[0])",
])
def test_builtin_names_and_protocols_do_not_hide_application_calls(operation):
    source = guarded(operation + "\nreturn box.item.share()", setup="box = Box()\ncallback = Callback(box)")
    source = source.replace("def main(", '''
@js
class Callback:
    def __init__(self, owner: Box):
        self.owner = owner

    def append(self, value: int) -> None:
        self.owner.replace()

    def __len__(self) -> int:
        self.owner.replace()
        return 1

    def __getitem__(self, index: int) -> int:
        self.owner.replace()
        return 1

    def __str__(self) -> str:
        self.owner.replace()
        return "x"

    def __add__(self, value: int) -> int:
        self.owner.replace()
        return value

    def __hash__(self) -> int:
        self.owner.replace()
        return 1

@js
def add(value: Callback) -> int:
    return value + 1

def main(''')
    with pytest.raises(CompilationError, match="share") as caught:
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)
    if operation == "items = {callback}":
        label, = caught.value.diagnostic.secondary
        assert source[label.span.start:label.span.end] == "callback"


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("before, after", [
    ("alias = box", ""),
    ("", "alias = box"),
    ("", "alias = box\nif isinstance(box.item, Published):\n    pass"),
    ("alias = identity(box)", ""),
    ("alias = other", "alias = relay(box, other)"),
    ("alias = other\nalias = box", "edit(other)"),
])
def test_guard_follows_an_alias_at_the_read(environment, before, after):
    source = guarded(after + "\nreturn alias.item.share()", setup="box = Box()\nother = Box()\n" + before)
    with analyze_source(source, wrap=False, environment=environment) as analysis:
        assert "share" in analysis.types


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("change", [
    "alias = other",
    "if box.count:\n    alias = other",
    "for i in range(2):\n    alias = other",
    "edit(alias)",
])
def test_guard_does_not_follow_a_lost_alias(environment, change):
    source = guarded(change + "\nreturn alias.item.share()", setup="box = Box()\nother = Box()\nalias = box")
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_alias_of_parameter_in_reverse_direction(environment):
    source = guarded("return owner.item.share()", args="owner: Box", setup="box = owner")
    with analyze_source(source, wrap=False, environment=environment) as analysis:
        assert "share" in analysis.types


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("setup", ["", "if flag:\n    box = other", "rows = [i for i in range(2)]"])
@pytest.mark.parametrize("change", ["", "alias.n = None", "alias.clear()", "box = other"])
def test_known_field_initialization_does_not_mask_later_effects(environment, setup, change):
    source = f'''
from pyjs import js
@js
class Box:
    def __init__(self, n: int | None):
        self.n = n

    def clear(self) -> None:
        self.n = None

def main(box: Box, other: Box, flag: bool) -> int:
{indent(setup, "    ")}
    alias = box
    if box.n is None:
        box.n = 4
    if box.n == 3:
        box.n = 5
    {change}
    return box.n + 1
'''
    if change:
        with pytest.raises(CompilationError, match=r"\+"):
            analyze_source(source, wrap=False, environment=environment)
    else:
        with analyze_source(source, wrap=False, environment=environment) as analysis:
            assert "n" in analysis.types


@pytest.mark.parametrize("helper, operation", [
    ("def indirect(box: Box) -> None:\n    indirect(box)", "indirect(other)"),
    ("def indirect(box: Box) -> int:\n    return box.change", "indirect(box)"),
    ("def indirect(callback: Callable[[], None]) -> None:\n    callback()", "indirect(box.replace)"),
    ("def indirect(box: Box) -> None:\n    alias = box\n    alias.replace()", "indirect(box)"),
    ("def indirect(box: Box) -> None:\n    wrapper0(box)", "indirect(box)"),
])
def test_unknown_and_indirect_effects_are_not_treated_as_pure(helper, operation):
    wrappers = "".join(
        f"@js\ndef wrapper{i}(box: Box) -> None:\n    wrapper{i + 1}(box)\n\n"
        for i in range(7)
    ) + "@js\ndef wrapper7(box: Box) -> None:\n    box.replace()\n\n"
    source = guarded(operation + "\nreturn box.item.share()")
    source = source.replace("def main(", f"{wrappers}@js\n{helper}\n\ndef main(")
    with pytest.raises(CompilationError, match="share"):
        analyze_source("from collections.abc import Callable\n" + source, wrap=False,
                       environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_independent_parameters_can_alias(environment):
    source = guarded("other.replace()\nreturn box.item.share()", args="box: Box, other: Box", setup="")
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_loop_visit_includes_later_iteration_effects(environment):
    source = guarded("for i in range(2):\n    x = box.item.share()\n    box.replace()")
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


@pytest.mark.parametrize("body", [
    "read = lambda: box.item.share()\nbox.replace()\nreturn read()",
    "change = lambda: box.replace()\nchange()\nreturn box.item.share()",
    "return (box.change, box.item.share())[1]",
    "try:\n    box.replace()\n    raise ValueError('x')\nexcept ValueError:\n    return box.item.share()",
])
def test_deferred_reads_and_nonlocal_exits(body):
    with pytest.raises(CompilationError, match="share"):
        analyze_source(guarded(body), wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("expression", [
    "lambda: item.share()",
    "lambda: lambda: item.share()",
    "lambda: [item.share() for _ in [1]]",
    "(item.share() for _ in [1])",
    "(v for _ in [1] for v in [item.share()])",
    "(item.share() for _ in [1] if isinstance(item, Published) for i in [1, 2])",
])
def test_deferred_read_cannot_use_a_guard_before_reassignment(expression):
    source = SOURCE + f'''
def main(item: Published | Draft) -> int:
    if isinstance(item, Published):
        read = {expression}
        item = Draft()
    return 0
'''
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("expression", [
    "lambda: item.share() if isinstance(item, Published) else 0",
    "(item.share() for _ in [1] if isinstance(item, Published))",
    "(item.share() for _ in [1] for i in [1, 2] if isinstance(item, Published))",
    "(i for _ in [1] if isinstance(item, Published) for i in [item.share()])",
    "(v.share() for v in [item, Draft()] if isinstance(v, Published) for _ in [1, 2])",
    "(n for n in [item.share()])",
    "[item.share() for _ in [1]]",
    "lambda: saved.share()",
])
def test_capture_keeps_fresh_guards_and_immediate_reads(expression):
    source = SOURCE + f'''
def main(item: Published | Draft) -> int:
    if isinstance(item, Published):
        saved = item
        read = {expression}
        item = Draft()
    return 0
'''
    with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT) as analysis:
        assert "share" in analysis.types


def test_loop_can_replace_a_guarded_capture_on_the_next_iteration():
    source = SOURCE + '''
def main() -> int:
    for item in [Published(), Draft()]:
        if isinstance(item, Published):
            read = lambda: item.share()
    return read()
'''
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("result, expression", [
    ("Callable[[], int]", "(lambda: item.share()) if isinstance(item, Published) else (lambda: 0)"),
    ("int", "next(item.share() for _ in [1]) if isinstance(item, Published) else 0"),
])
def test_outer_assignment_cannot_rebind_a_lambda_parameter(result, expression):
    source = "from collections.abc import Callable\n" + SOURCE + f'''
def main() -> int:
    factory: Callable[[Published | Draft], {result}] = lambda item: {expression}
    read = factory(Published())
    item = Draft()
    return 0
'''
    with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT) as analysis:
        assert "share" in analysis.types


def test_comprehension_target_does_not_rebind_an_enclosing_capture():
    source = SOURCE + '''
def main(item: Published | Draft) -> int:
    if isinstance(item, Published):
        read = lambda: item.share()
        other = [item for item in [Draft()]]
        return read()
    return 0
'''
    with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT) as analysis:
        assert "share" in analysis.types


@pytest.mark.parametrize("clause", [
    "if [x for z in [1]]",
    "if [x for x in [x]]",
    "if (lambda: x)",
])
def test_comprehension_read_of_changing_layout_requires_compatible_storage(clause):
    source = f'''
def main() -> int:
    return len([x for x in [1] for i in [1, 2] {clause} for x in ["done"]])
'''
    with pytest.raises(CompilationError, match="targets cannot change type or representation"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("first, second", [
    ("n", "0.5"),
    ("Draft()", "Published()"),
])
def test_comprehension_capture_after_an_inner_loop_checks_every_write(first, second):
    source = "from collections.abc import Callable\n" + SOURCE + f'''
def main() -> str:
    reads: list[Callable[[], str]] = [
        lambda: str(item) for n in [1, 2] for item in [{first}]
        for i in [0] for item in ([{second}] if n == 1 else [])
    ]
    return reads[0]()
'''
    with pytest.raises(CompilationError, match="targets cannot change type or representation"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


def test_repeated_comprehension_cell_cannot_hide_an_incompatible_write():
    source = SOURCE + '''
def main() -> int:
    items: list[Published | Draft] = [Published(), Draft()]
    reads = [lambda: item.share() for item in items if isinstance(item, Published) for item in [item]]
    return reads[0]()
'''
    # The final Draft stays in the cell even though it never reaches the
    # narrower second assignment. A distinct inner name is a safe snapshot.
    with pytest.raises(CompilationError, match="targets cannot change type or representation"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)
    snapshot = source.replace("item.share()", "saved.share()").replace("for item in [item]", "for saved in [item]")
    with analyze_source(snapshot, wrap=False, environment=JS_ENVIRONMENT) as analysis:
        assert "share" in analysis.types


@pytest.mark.parametrize("clauses, accepted", [
    ("if isinstance(item, Published) for i in [1, 2] for copy in [item] for item in items", False),
    ("if isinstance(item, Published) for i in [1, 2] for copy in [item] for other in items", True),
    ("for i in [1, 2] if isinstance(item, Published) for copy in [item] for item in items", True),
])
def test_comprehension_guard_must_hold_on_every_iteration(clauses, accepted):
    source = SOURCE + f'''
def main(items: list[Published | Draft]) -> int:
    item = "outer"
    reads = [copy.share() for item in items {clauses}]
    return len(reads)
'''
    if accepted:
        with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT) as analysis:
            assert "share" in analysis.types
    else:
        with pytest.raises(CompilationError, match="share"):
            analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("clauses", [
    "if save(lambda: later.share()) for item in items",
    "for item in (items if save(lambda: later.share()) else items)",
    "for i in ([1, 2] if save(lambda: later.share()) else [3]) for item in items",
])
def test_comprehension_forward_capture_observes_intervening_assignment(clauses):
    source = "from collections.abc import Callable\n" + SOURCE + f'''
@js
def save(read: Callable[[], int]) -> bool:
    return True

def main(items: list[Published | Draft]) -> int:
    reads = [later for item in items if isinstance(item, Published)
             {clauses} for later in [item]]
    return len(reads)
'''
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_captured_value_does_not_depend_on_later_writes(environment):
    source = guarded("item = box.item\nbox.replace()\nreturn item.share()")
    with analyze_source(source, wrap=False, environment=environment) as analysis:
        assert "share" in analysis.types


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_virtual_method_cannot_use_the_base_implementation_as_a_proof(environment):
    source = guarded("ignored = box.observe()\nreturn box.item.share()", args="box: Box", setup="")
    source = source.replace("def main(", '''
@js
class Editor(Box):
    def observe(self) -> int:
        self.replace()
        return 1

def main(''')
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_replacing_intermediate_owner_loses_nested_proof(environment):
    source = SOURCE + '''
@js
class Shelf:
    def __init__(self, box: Box):
        self.box = box

def main() -> int:
    shelf = Shelf(Box())
    alias = shelf
    if isinstance(shelf.box.item, Published):
        other = Box()
        other.replace()
        alias.box = other
        return shelf.box.item.share()
    return 0
'''
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=environment)


def test_suspension_can_invalidate_guard_without_explicit_writer():
    source = SOURCE + '''
@js
async def pause() -> int:
    return 0

async def main(box: Box) -> int:
    if isinstance(box.item, Published):
        await pause()
        return box.item.share()
    return 0
'''
    with pytest.raises(CompilationError, match="share"):
        analyze_source(source, wrap=False, environment=JS_ENVIRONMENT)


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("expression", ["value + 1", "need(value)", "value[0]"])
def test_implicit_receiver_checks_are_limited_to_attribute_access(environment, expression):
    annotation = "list[int]" if expression == "value[0]" else "int"
    with pytest.raises(CompilationError):
        analyze_source(f'''
from pyjs import js
@js
def need(value: int) -> int:
    return value

def main(value: {annotation} | None) -> int:
    return {expression}
''', wrap=False, environment=environment)


def test_optional_inline_lookup_checks_before_call():
    at('''
        def main(text: str | None) -> str:
            return text.upper()
    ''', '''
        def main(text: str | None) -> str:
            return $require_receiver(text, 'upper').[str]upper!()
    ''', '''
        import { require_receiver as $require_receiver } from './pyjs.python.js';

        export function main(text) {
            return (($receiver0) => ($receiver0.toUpperCase()))($require_receiver(text, 'upper'));
        }
    ''')


def test_builtin_scalar_formatting_preserves_a_guard_within_an_f_string():
    source = '''
from pyjs import js
@js
class Page:
    def __init__(self, total: int | None):
        self.total = total

def main(page: Page, count: int) -> str:
    if page.total is not None:
        return f"{count} of {page.total}"
    return "unknown"
'''
    with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT) as analysis:
        assert "$require_receiver" not in analysis.types


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_numeric_field_requires_a_new_check_after_alias_write(environment):
    source = '''
from pyjs import js
@js
class Box:
    def __init__(self, n: int | None):
        self.number = n

def main() -> int:
    box = Box(1)
    alias = box
    if box.number is not None:
        alias.number = None
        return box.number + 1
    return 0
'''
    with pytest.raises(CompilationError, match="Operator"):
        analyze_source(source, wrap=False, environment=environment)
