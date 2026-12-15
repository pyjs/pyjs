"""A field proof belongs to a particular read of a particular receiver."""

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

    def replace(self) -> None:
        self.item = Draft()

    def observe(self) -> int:
        return self.count

    @property
    def change(self) -> int:
        self.replace()
        return 1

    def __bool__(self) -> bool:
        self.replace()
        return True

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
    "relay(other, box)",
    "alias = box\nother = alias\nrelay(box, other)",
    "alias = other\nif box.count:\n    alias = box\nedit(alias)",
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
@pytest.mark.parametrize("body", [
    "other.replace()",
    "alias = other\nalias.replace()",
    "box.count = 3",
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


@pytest.mark.parametrize("environment", ENVIRONMENTS)
@pytest.mark.parametrize("before, after", [
    ("alias = box", ""),
    ("", "alias = box"),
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
            var $receiver0;
            return ($receiver0 = $require_receiver(text, 'upper'), $receiver0.toUpperCase());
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
