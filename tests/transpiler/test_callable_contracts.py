import pytest

from pyjs.analysis.diagnostics import CompilationError, DiagnosticCode
from pyjs.analysis.objects import (
    specialization_cache_key,
    specialization_type_name,
    union_type_key,
)
from pyjs.analysis.type_relations import (
    merge_conditional_types,
    substitute_type_variables,
)
from pyjs.analysis.value_representation import same_erased_type
from pyjs.java.analysis import JVM_ENVIRONMENT
from pyjs.native.analysis import NATIVE_ENVIRONMENT
from pyjs.testing.helpers import (
    ad,
    analyze_module_source,
    assert_module_transpile,
    diagnostic_text,
)
from pyjs.webassembly.analysis import WEBASSEMBLY_ENVIRONMENT
from tests.semantics.helpers import assert_semantics, run_javascript


@pytest.mark.parametrize("callee", ["use", "indirect"])
@pytest.mark.parametrize("callback", ["lambda *, x: x", "lambda *, x: 1", "lambda *, y=1, x: x"])
def test_positional_callback_cannot_supply_required_lambda_keywords(callee, callback):
    with pytest.raises(CompilationError, match="expects a callable that accepts 0 positional arguments") as caught:
        analyze_module_source(f'''\
from collections.abc import Callable
from pyjs import js
@js
def use(cb: Callable[[], object]) -> object:
    return cb()
def main() -> object:
    indirect: Callable[[Callable[[], object]], object] = use
    return {callee}({callback})
''')
    assert caught.value.diagnostic.code == DiagnosticCode.INCOMPATIBLE_ARGUMENT
    assert caught.value.lineno == 8


def test_positional_callback_accepts_optional_lambda_keywords():
    assert_semantics('''
        from collections.abc import Callable
        from pyjs import js
        @js
        def use(cb: Callable[[], object]) -> object:
            return cb()
        indirect: Callable[[Callable[[], object]], object] = use
        print(use(lambda *, x=42: x), indirect(lambda *, x=43: x))
    ''')


def test_supplied_callable_defaults_fail_early_on_javascript():
    from tests.backend_semantics import SUPPLIED_CALLABLE_DEFAULT_CONTRACT
    namespace = {}
    exec(SUPPLIED_CALLABLE_DEFAULT_CONTRACT.source, namespace)
    assert namespace["main"]() == 0
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments") as caught:
        analyze_module_source(SUPPLIED_CALLABLE_DEFAULT_CONTRACT.source)
    assert caught.value.diagnostic.code == DiagnosticCode.INCOMPATIBLE_ARGUMENT


def test_optional_callable_view_diagnostic_locates_the_source_function():
    ad(
        '''\
        from collections.abc import Callable
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        def main():
            callback: Callable[[int, int], int] = add
        ''',
        diagnostic_text(
            "callback.py", 7, "callback: Callable[[int, int], int] = add",
            "                                      ^^^",
            "pyjs.CompilationError: JavaScript callable views cannot require optional positional arguments [PYJS1104]",
            "help: Call the named function directly or use a fixed-arity wrapper.",
        ),
        filename="callback.py",
    )


def test_native_optional_parameters_keep_their_positional_calling_convention():
    result, _ = run_javascript('''
        from collections.abc import Callable
        from pyjs import js
        @js.native
        class RegExp:
            def __init__(self, pattern: str): ...
            def test(self, value: str = "") -> bool: ...
        @js
        def consume(callback: Callable[[str], bool]) -> bool:
            return callback("abc")
        @js
        def main() -> None:
            print(consume(RegExp("a").test))
            original = RegExp("a").test
            print(consume(original))
            print(original("abc"))
    ''')
    assert result.returncode == 0, result.stderr
    assert result.stdout == "True\nTrue\nTrue\n"


def test_variadic_function_views_do_not_need_an_options_object():
    assert_semantics('''
        from collections.abc import Callable
        from pyjs import js
        @js
        def total(*values: int) -> int:
            return values[0] + values[1]
        @js
        def consume(callback: Callable[[int, int], int]) -> int:
            return callback(1, 2)
        @js
        def main() -> None:
            print(consume(total))
        main()
    ''')


@pytest.mark.parametrize("parameters,expression", [
    ("value: int, extra: int", "value + extra"),
    ("value: int, *extra: int", "value + extra[0]"),
])
@pytest.mark.parametrize("binding", [
    "callback: Callable[[int, int], int] = add",
    "original = add\ncallback: Callable[[int, int], int] = original",
    "original = [add]\ncallback: Callable[[int, int], int] = original[0]",
    "original = {'add': add}\ncallback: Callable[[int, int], int] = original['add']",
    "original = ordinary\noriginal = add\ncallback: Callable[[int, int], int] = original",
])
def test_callable_views_use_the_inline_value_implementation_abi(parameters, expression, binding):
    binding = binding.replace("\n", "\n            ")
    source = f'''
        from collections.abc import Callable
        from pyjs import js
        @js.inline("({{value}} + {{extra}})")
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @add.value
        def add({parameters}) -> int:
            return {expression}
        @js
        def ordinary(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def consume(callback: Callable[[int, int], int]) -> int:
            return callback(1, 2)
        @js
        def main() -> None:
            {binding}
            print(callback(3, 4))
            print(consume(add))
        main()
    '''
    assert_semantics(source)


@pytest.mark.parametrize("default", ["", " = 10"])
@pytest.mark.parametrize("binding", ["add", "original"])
def test_callable_views_reject_optional_value_implementations(default, binding):
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments"):
        analyze_module_source(f'''
            from collections.abc import Callable
            from pyjs import js
            @js.inline("({{value}} + {{extra}})")
            def add(value: int, extra: int{default}) -> int:
                return value + extra
            @add.value
            def add(value: int, extra: int = 10) -> int:
                return value + extra
            def main() -> int:
                original = add
                callback: Callable[[int, int], int] = {binding}
                return callback(1, 2)
        ''')


def test_callable_abi_identity_survives_aliases_substitution_and_conditional_joins():
    with analyze_module_source('''
        from pyjs import js
        @js.inline("({value} + {extra})")
        def adapted(value: int, extra: int = 10) -> int:
            return value + extra
        @adapted.value
        def adapted(value: int, *extra: int) -> int:
            return value + (extra[0] if extra else 10)
        @js
        def ordinary(value: int, extra: int = 10) -> int:
            return value + extra
        def main(condition: bool) -> int:
            positional = adapted
            options = ordinary
            mixed = positional if condition else options
            return mixed(1)
    ''') as analysis:
        scope = analysis.entry_point.scope
        positional, options, mixed = (
            scope.lookup(name).cls for name in ("positional", "options", "mixed")
        )
        assert positional.minimum_arguments == options.minimum_arguments == 1
        assert positional.javascript_options_start is None
        assert options.javascript_options_start == mixed.javascript_options_start == 1
        assert not same_erased_type(positional, options)
        for key in (union_type_key, specialization_cache_key, specialization_type_name):
            assert key(positional) != key(options)
        for value in (positional, options):
            assert substitute_type_variables(value, {}).javascript_options_start == value.javascript_options_start
        assert merge_conditional_types(options, positional).javascript_options_start == 1


@pytest.mark.parametrize("choice", ["positional if condition else options",
                                    "options if condition else positional"])
def test_conditional_alias_cannot_hide_an_optional_value_implementation(choice):
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments"):
        analyze_module_source(f'''
            from collections.abc import Callable
            from pyjs import js
            @js.inline("({{value}} + {{extra}})")
            def adapted(value: int, extra: int = 10) -> int:
                return value + extra
            @adapted.value
            def adapted(value: int, *extra: int) -> int:
                return value + (extra[0] if extra else 10)
            @js
            def ordinary(value: int, extra: int = 10) -> int:
                return value + extra
            def main(condition: bool) -> int:
                positional = adapted
                options = ordinary
                mixed = {choice}
                callback: Callable[[int, int], int] = mixed
                return callback(1, 2)
        ''')


@pytest.mark.parametrize("binding", [
    "callback: Callable[[int, int], int] = add",
    "callback: Callable[[int, int], int] | None = None\ncallback = add",
    "original = add\ncallback: Callable[[int, int], int] = original",
    "callbacks: list[Callable[[int, int], int]] = [add]\ncallback = callbacks[0]",
    "callback: Callable[[int, int], int] = add if condition else strict",
    "callback: Callable[[int, int], int] | None = add if condition else None",
    "original = add if condition else None\ncallback: Callable[[int, int], int] | None = original",
    "callback: Callable[[int, int], int] | None = strict if condition else (add if condition else None)",
    "original = strict\noriginal = add\ncallback: Callable[[int, int], int] = original",
    "original = strict\nif condition:\n    original = add\ncallback: Callable[[int, int], int] = original",
    "original = strict\noriginal, = (add,)\ncallback: Callable[[int, int], int] = original",
])
def test_optional_callable_abi_cannot_be_erased_through_storage(binding):
    source = '''from collections.abc import Callable
from pyjs import js
@js
def add(value: int, extra: int = 10) -> int:
    return value + extra
@js
def strict(value: int, extra: int) -> int:
    return value + extra
@js
def main(condition: bool) -> int:
'''
    source += "".join("    " + line + "\n" for line in binding.splitlines())
    source += "    return callback(1, 2)\n"
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments"):
        analyze_module_source(source)


@pytest.mark.parametrize("assignment", ["callback = add", "if condition:\n        callback = add",
                                        "callback, = (add,)"])
def test_reassigned_inferred_callable_rejects_optional_indirect_arguments(assignment):
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments"):
        assert_module_transpile(f'''
from pyjs import js
@js
def strict(value: int, extra: int) -> int:
    return value + extra
@js
def add(value: int, extra: int = 10) -> int:
    return value + extra
def main(condition: bool) -> int:
    callback = strict
    {assignment}
    return callback(1, 2)
''', "")


def test_reassigned_shorter_inferred_callable_keeps_omission_supported():
    assert_semantics('''
        from pyjs import js
        @js
        def identity(value: int) -> int:
            return value
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def choose(condition: bool) -> int:
            callback = identity
            if condition:
                callback = add
            return callback(2)
        @js
        def main() -> None:
            print(choose(True))
            print(choose(False))
        main()
    ''')


@pytest.mark.parametrize("environment", [None, NATIVE_ENVIRONMENT, JVM_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT],
                         ids=["javascript", "native", "java", "webassembly"])
@pytest.mark.parametrize("declaration", [
    "callback: Callable[[int], object] = add",
    "callback: Callable[[int], object] | None = None",
])
def test_reassignment_keeps_declared_callable_arity(environment, declaration):
    source = f'''
        from collections.abc import Callable
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def main() -> int:
            {declaration}
            callback = add
            return callback(1) + 1
    '''
    with analyze_module_source(source, environment=environment, wrap=False):
        pass
    with pytest.raises(CompilationError, match="Callable expects 1 arguments, got 2"):
        with analyze_module_source(source.replace("callback(1)", "callback(1, 2)"),
                                   environment=environment, wrap=False):
            pass


def test_callable_identity_retains_optional_and_keyword_requirements():
    with analyze_module_source('''
        from collections.abc import Callable
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def named(value: int, extra: int = 10, *, label: str) -> int:
            return value + extra
        @js
        def strict(value: int, extra: int) -> int:
            return value + extra
        def main() -> int:
            optional = add
            fixed: Callable[[int, int], int] = strict
            keyword = named
            return optional(1)
    ''') as analysis:
        scope = analysis.entry_point.scope
        optional, fixed, keyword = (scope.lookup(name).cls for name in ("optional", "fixed", "keyword"))
        assert optional.minimum_arguments == 1 and fixed.minimum_arguments == 2
        assert keyword.required_keywords == ("label",)
        for other in (fixed, keyword):
            assert not same_erased_type(optional, other)
            assert union_type_key(optional) != union_type_key(other)
            assert specialization_cache_key(optional) != specialization_cache_key(other)
            assert specialization_type_name(optional) != specialization_type_name(other)
        assert merge_conditional_types(optional, fixed).minimum_arguments == 2
        assert substitute_type_variables(optional, {}).minimum_arguments == 1


@pytest.mark.parametrize("environment", [None, NATIVE_ENVIRONMENT, JVM_ENVIRONMENT, WEBASSEMBLY_ENVIRONMENT],
                         ids=["javascript", "native", "java", "webassembly"])
@pytest.mark.parametrize("use,message", [
    ("wide: Callable[[object], str] = callback", "Cannot assign Callable"),
    ("deferred = lambda: callback('wrong')", "Callable argument 1 expects int, got str"),
])
def test_reassignment_does_not_widen_declared_callable_inputs(environment, use, message):
    source = f'''
        from collections.abc import Callable
        from pyjs import js
        @js
        def broad(value: object) -> str:
            return repr(value)
        @js
        def main() -> None:
            callback: Callable[[int], str] = broad
            callback = broad
            {use}
    '''
    with pytest.raises(CompilationError, match=message):
        with analyze_module_source(source, environment=environment, wrap=False):
            pass


def test_javascript_indirect_optional_argument_boundary_and_direct_positive():
    source = '''
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        def main() -> int:
            callback = add
            return callback(1)
    '''
    assert_module_transpile(source, '''
        export function add(value, { extra=10} = {}) {
            return value + extra;
        }

        export function main() {
            var callback = add;
            return callback(1);
        }
    ''')
    with pytest.raises(CompilationError, match="JavaScript indirect calls cannot supply optional positional arguments"):
        assert_module_transpile(source.replace("callback(1)", "callback(1, 2)"), "")
    assert_semantics('''
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def main() -> None:
            callback = add
            print(callback(1), add(1, 2))
        main()
    ''')


def test_structural_mapping_callable_view_uses_iterable_key_conversion():
    # This historical rejection is now supported: Iterable acquisition owns
    # mapping-to-keys conversion, including calls through a returned callback.
    assert_semantics('''
        from collections.abc import Callable, Iterable
        from pyjs import js
        @js
        def consume(values: Iterable[int]) -> int:
            result = 0
            for value in values:
                result += value
            return result
        @js
        def factory() -> Callable[[dict[int, str]], int]:
            return consume
        @js
        def main() -> None:
            print(factory()({1: "one", 3: "three"}), factory()({}))
        main()
    ''')


@pytest.mark.parametrize("arguments", ["*(1, 2)", "*[1, 2]", "*(1, *(2,))", "*pair", "*values"])
def test_javascript_optional_callable_spreads_cannot_bypass_the_boundary(arguments):
    source = f'''
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        def main() -> int:
            pair = (1, 2)
            values = [1, 2]
            callback = add
            return callback({arguments})
    '''
    with pytest.raises(CompilationError, match="JavaScript indirect calls cannot supply optional positional arguments"):
        assert_module_transpile(source, "")


def test_javascript_optional_callable_spreads_preserve_omitted_defaults():
    assert_semantics('''
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def main() -> None:
            single = (1,)
            callback = add
            print(callback(*(1,)), callback(*[1]), callback(*single))
        main()
    ''')


@pytest.mark.parametrize("declaration", [
    "callback: Callable[[int, int], int] = add",
    "callback: Callable[[int, int], int] | None = None",
])
def test_javascript_fixed_callable_view_rejects_hidden_optional_arguments(declaration):
    with pytest.raises(CompilationError, match="callable views cannot require optional positional arguments"):
        analyze_module_source(f'''
        from collections.abc import Callable
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def main() -> None:
            {declaration}
            callback = add
            print(callback(1, 2))
        main()
        ''')


def test_javascript_fixed_callable_view_default_wrapper():
    assert_semantics('''
        from collections.abc import Callable
        from pyjs import js
        @js
        def add(value: int, extra: int = 10) -> int:
            return value + extra
        @js
        def adapted(value: int, extra: int) -> int:
            return add(value, extra)
        @js
        def main() -> None:
            callback: Callable[[int, int], int] = adapted
            print(callback(1, 2))
        main()
    ''')
