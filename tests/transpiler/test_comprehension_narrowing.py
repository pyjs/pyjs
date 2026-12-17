import pytest

from pyjs.analysis.analyzer import JS_ENVIRONMENT, InferenceVisitor
from pyjs.analysis.diagnostics import CompilationError
from pyjs.analysis.source import analyze_source
from pyjs.java.analysis import JVM_ENVIRONMENT
from pyjs.native.analysis import NATIVE_ENVIRONMENT
from pyjs.webassembly.analysis import WEBASSEMBLY_ENVIRONMENT


def test_forward_lookup_reports_an_unsupported_filter_binding_at_its_definition():
    source = """\
def main() -> int:
    return len([later for i in [0] if i == 0 or later == 1
                if isinstance(n := i, int) for later in [n]])
"""
    with pytest.raises(CompilationError, match="assignment expressions are not supported") as caught:
        with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT):
            pass
    error = caught.value
    assert error.lineno == 3
    assert error.text[error.offset - 1:error.end_offset - 1] == "n := i"


@pytest.mark.parametrize("annotation, guard, message", [
    ("Box | int", "isinstance(row.value, str)", "Attribute 'value' is not defined"),
    ("list[Box] | int", "row[i].value is not None", "Subscript access on union values"),
])
def test_forward_lookup_still_checks_incidental_filters(annotation, guard, message):
    source = f"""\
from pyjs import js
@js
class Box:
    def __init__(self, value: str | None):
        self.value = value
def main(row: {annotation}) -> int:
    box = Box("a")
    return len([later for i in [0] if i == 0 or later == "a"
                if {guard}
                for j in [str(i)] if box.value is not None if j
                for later in [box.value]])
"""
    with pytest.raises(CompilationError, match=message) as caught:
        with analyze_source(source, wrap=False, environment=JS_ENVIRONMENT):
            pass
    assert caught.value.lineno == 9


@pytest.fixture
def comprehension_visits(monkeypatch):
    visits = 0
    original = InferenceVisitor.analyze_comprehension_generators

    def count(visitor, node):
        nonlocal visits
        visits += 1
        return original(visitor, node)

    monkeypatch.setattr(InferenceVisitor, "analyze_comprehension_generators", count)

    def analyze(program):
        nonlocal visits
        visits = 0
        with analyze_source(program, wrap=False, environment=JS_ENVIRONMENT):
            return visits

    return analyze


@pytest.mark.parametrize("intermediate", [False, True])
def test_forward_lookup_bounds_nested_source_visits(comprehension_visits, intermediate):
    levels = 8
    expression = "[1]"
    for depth in range(levels):
        source = f"[len({expression})]"
        target = f"item{depth}" if intermediate else f"x{depth}"
        extra = f" for x{depth} in [item{depth}]" if intermediate else ""
        expression = (f"[x{depth} for i{depth} in [0] if i{depth} == 0 or x{depth} == 1 "
                      f"for {target} in {source}{extra}]")
    program = f"def main() -> int:\n    return len({expression})\n"
    assert levels <= comprehension_visits(program) <= levels ** 2


@pytest.mark.parametrize("source", ["[1]", "[i{depth}]", "[item{depth}]", "[row.name]"])
@pytest.mark.parametrize("attribute", [False, True])
def test_forward_lookup_does_not_replay_unrelated_nested_filters(comprehension_visits, source, attribute):
    levels = 6

    def measure(forward):
        expression = "[row]" if attribute else "True"
        for depth in range(levels):
            check = f"{expression}[0].name" if attribute else expression
            guard = f"or x{depth} == 1" if forward else ""
            item = "row" if attribute else f"x{depth}"
            expression = (f"[{item} for i{depth} in [0] if i{depth} == 0 {guard} "
                          f"if {check} for item{depth} in [1] for x{depth} in {source.format(depth=depth)}]")
        program = f'''
from pyjs import js
@js
class Row:
    def __init__(self):
        self.name = 1
def main() -> int:
    row = Row()
    return len({expression})
'''
        return comprehension_visits(program)

    control = measure(False)
    assert levels <= measure(True) <= control + levels
    if not attribute:
        assert control <= 2 * levels


@pytest.mark.parametrize("environment", [JS_ENVIRONMENT, NATIVE_ENVIRONMENT, JVM_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT],
                         ids=["javascript", "llvm", "jvm-analysis", "wasm-analysis"])
@pytest.mark.parametrize("guard_first", [True, False])
def test_filter_narrowing_is_ordered_and_preserves_portable_arguments(environment, guard_first):
    filters = ("if value is not None if accept(value)" if guard_first else
               "if accept(value) if value is not None")
    source = f'''
from pyjs import int8, js
@js
def accept(value: int8) -> bool:
    return value != 0
@js
def main() -> int:
    values: list[int8 | None] = [None, int8(127)]
    return len([value + 1 for value in values {filters}])
'''
    if not guard_first:
        with pytest.raises(CompilationError, match="expects int, got int.*None") as caught:
            with analyze_source(source, wrap=False, environment=environment):
                pass
        assert caught.value.lineno == 9
        return
    # Successful analysis must reach the strictly typed callee: merely accepting
    # a comprehension node without analyzing its later filter is insufficient.
    with analyze_source(source, wrap=False, environment=environment) as analysis:
        accept = analysis.entry_point.container.search("accept")
        assert accept in analysis.entry_point.compilation_objects


@pytest.mark.parametrize("environment", [JS_ENVIRONMENT, NATIVE_ENVIRONMENT, JVM_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT],
                         ids=["javascript", "llvm", "jvm-analysis", "wasm-analysis"])
@pytest.mark.parametrize("recheck", [False, True])
def test_replaced_comprehension_receiver_invalidates_field_proof(environment, recheck):
    source = '''
from pyjs import js
@js
class Row:
    def __init__(self, label: str | None):
        self.label = label
@js
def accept(label: str) -> bool:
    return bool(label)
@js
def main() -> int:
    rows = [Row("ready")]
    return len([row for row in rows if row.label is not None
                for row in [Row(None)] RECHECK if accept(row.label)])
'''.replace("RECHECK", "if row.label is not None" if recheck else "")
    if recheck:
        with analyze_source(source, wrap=False, environment=environment):
            pass
    else:
        with pytest.raises(CompilationError, match="expects str, got.*None"):
            with analyze_source(source, wrap=False, environment=environment):
                pass
