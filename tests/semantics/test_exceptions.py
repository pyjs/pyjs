import pytest

from tests.backend_semantics import (
    ASSERT_TRUTH_CONTRACT,
    CONTEXT_MANAGER_CONTRACT,
    CUSTOM_EXCEPTION_CONTRACT,
    EXCEPTION_CLEANUP_CONTRACT,
    EXCEPTION_CONTROL_FLOW_CONTRACT,
    EXCEPTION_OBJECT_CONTRACT,
    EXCEPTION_VALUE_IDENTITY_CONTRACT,
    FIELD_FLOW_CONTRACT,
    NULLABLE_RECEIVER_CONTRACT,
)

from .helpers import assert_semantics


@pytest.mark.parametrize("contract", [FIELD_FLOW_CONTRACT, NULLABLE_RECEIVER_CONTRACT],
                         ids=["alias", "optional"])
def test_field_access(contract):
    assert_semantics(contract.print_source + "\nmain()\n")


def test_inline_template_cannot_reorder_or_duplicate_checked_receiver():
    assert_semantics(
        '''\
        from pyjs import js

        @js
        class Number:
            def __init__(self):
                self.n = 3
            @js.inline("{other} + {self}.n + {self}.n")
            def add(self, other: int) -> int:
                return other + self.n + self.n

        @js
        class User:
            def __init__(self, value: Number | None):
                self.stored = value
                self.n = 0
            @property
            def value(self) -> Number | None:
                self.n = self.n * 10 + 1
                return self.stored
            def arg(self) -> int:
                self.n = self.n * 10 + 2
                return self.n

        def main():
            a = User(Number())
            print(a.value.add(a.arg()))
            print(a.n)
            b = User(None)
            try:
                print(b.value.add(b.arg()))
            except AttributeError:
                print(b.n)

        main()
        '''
    )


@pytest.mark.parametrize("domain", ["Number", "Number | None"])
def test_inline_closure_captures_receiver_and_arguments_per_call(domain):
    assert_semantics(f'''
        import asyncio
        from collections.abc import Callable
        from pyjs import js

        @js
        async def offset(n: int) -> int:
            print("offset", n)
            return n

        @js
        class Number:
            def __init__(self, n: int):
                self.n = n

            @js.inline("() => {{self}}.n")
            def reader(self) -> Callable[[], int]:
                return lambda: self.n

            @js.inline("() => {{self}}.n + {{extra}}")
            def adjusted(self, extra: int) -> Callable[[], int]:
                return lambda: self.n + extra

        @js
        async def main() -> None:
            items: list[{domain}] = [Number(1), Number(2)]
            readers: list[Callable[[], int]] = []
            for item in items:
                readers.append(item.reader())
                readers.append(item.adjusted(await offset(10)))
            print(readers[0](), readers[1](), readers[2](), readers[3]())

        asyncio.run(main())
    ''')


def test_inline_template_await_preserves_caller_timing_and_loop_captures():
    assert_semantics('''
        import asyncio
        from collections.abc import Callable
        from pyjs import js

        @js
        class Number:
            def __init__(self, n: int):
                self.n = n

            @js.inline("(await Promise.resolve(0), queueMicrotask(() => console.log('tick')), () => {self}.n)")
            def reader(self) -> Callable[[], int]:
                asyncio.get_running_loop().call_soon(print, "tick")
                return lambda: self.n

            @js.inline("(await Promise.resolve({self}.n)) + 1")
            async def increment(self) -> int:
                return self.n + 1

        @js.inline("Promise.resolve()")
        async def pause() -> None:
            await asyncio.sleep(0)

        @js
        async def check(item: Number | None) -> None:
            try:
                print(await item.increment())
            except AttributeError:
                print("missing")

        @js
        async def main() -> None:
            readers: list[Callable[[], int]] = []
            for n in range(2):
                readers.append(Number(n).reader())
                print("after", n)
                await pause()
            print(readers[0](), readers[1]())
            await check(Number(4))
            await check(None)

        asyncio.run(main())
    ''')


def test_async_inline_capture_scopes():
    assert_semantics('''
        import asyncio
        from collections.abc import Callable
        from pyjs import js

        @js
        class Number:
            def __init__(self, n: int):
                self.n = n

            @js.inline("() => {self}.n")
            def reader(self) -> Callable[[], int]:
                return lambda: self.n

        @js
        def keep(readers: list[Callable[[], int]], read: Callable[[], int]) -> bool:
            readers.append(read)
            return read() < 2

        @js
        async def main() -> None:
            readers = [Number(n).reader() for n in range(2)]
            print(readers[0](), readers[1]())
            saved: list[Callable[[], int]] = []
            n = 0
            while keep(saved, Number(n).reader()):
                n += 1
            print(saved[0](), saved[1](), saved[2]())

        asyncio.run(main())
    ''')


def test_checked_inline_template_yields_in_the_calling_generator():
    assert_semantics('''
        from collections.abc import Iterable
        from pyjs import js

        @js
        class Number:
            def __init__(self, n: int):
                self.n = n

            @js.inline("((yield {self}.n), {self}.n + 1)")
            def step(self) -> int:
                return self.n + 1

        @js
        def values(item: Number | None) -> Iterable[int]:
            try:
                yield item.n
                yield item.step()
            except AttributeError:
                yield -1

        @values.client
        def values(item: Number | None) -> Iterable[int]:
            try:
                yield item.step()
            except AttributeError:
                yield -1

        @js
        def main() -> None:
            for value in values(Number(4)):
                print(value)
            for value in values(None):
                print(value)

        main()
    ''')


def test_inline_captures_evaluate_expansions_before_later_operands():
    assert_semantics('''
        from collections.abc import Callable
        from pyjs import js

        @js
        class Number:
            @js.inline("Math.max({_args_joined})")
            def largest(self, *values: int) -> int:
                return max(values)

            @js.inline("() => Math.max({_args_joined})")
            def reader(self, *values: int) -> Callable[[], int]:
                return lambda: max(values)

        @js
        def change(values: list[int]) -> int:
            print("changed")
            values.clear()
            return 4

        @js
        def check(item: Number | None) -> None:
            values = [2, 9, 3]
            try:
                print(item.largest(*values))
                print(item.largest(1, *values, 14))
                print(item.largest(*values, change(values)))
            except AttributeError:
                print("missing")

        @js
        def main() -> None:
            check(Number())
            check(None)
            values = [2, 9, 3]
            read = Number().reader(1, *values, 4)
            values.clear()
            print(read())

        main()
    ''')


@pytest.mark.parametrize("prefix", ["", "1, "], ids=["sole", "mixed"])
def test_inline_star_captures_across_keyword_evaluation(prefix):
    assert_semantics(f'''
        import asyncio
        from collections.abc import Callable, Iterator
        from pyjs import js

        @js
        class Number:
            @js.inline("() => Math.max({{extra}}, {{_args_joined}})")
            def reader(self, *items: int, extra: int) -> Callable[[], int]:
                return lambda: max((extra, *items))

            @js.inline("Math.max({{_args_joined}}, {{extra}})")
            def largest(self, *items: int, extra: int) -> int:
                return max((extra, *items))

        @js.inline("Math.max({{extra}}, {{_args_joined}})")
        def first_keyword(*items: int, extra: int) -> int:
            return max((extra, *items))

        @js
        def change(items: list[int], fail: bool) -> int:
            print("keyword")
            if fail:
                raise ValueError("stop")
            items.append(14)
            return 5

        @js
        def stream(items: list[int]) -> Iterator[int]:
            print("iterate")
            for item in items:
                yield item

        @js
        def source(items: list[int]) -> Iterator[int]:
            print("source")
            return stream(items)

        @js
        def check(number: Number | None, fail: bool) -> None:
            items = [2, 9]
            try:
                result = number.largest({prefix}*source(items), extra=change(items, fail))
                print(result)
            except ValueError:
                print("stopped")
            except AttributeError:
                print("missing")

        @js
        async def main() -> None:
            check(None, False)
            check(Number(), True)
            check(Number(), False)
            items = [2, 9]
            read = Number().reader({prefix}*items, extra=change(items, False))
            items.append(99)
            print(read(), read())
            other = [2, 9]
            print(first_keyword({prefix}*source(other), extra=change(other, False)))

        asyncio.run(main())
    ''')


def test_assertion_truth_and_lazy_evaluation():
    assert_semantics(ASSERT_TRUTH_CONTRACT.print_source + "\nmain()\n")


@pytest.mark.parametrize("protocol, annotation, result", [
    ("__bool__", "bool", "self.calls == 1"),
    ("__len__", "int", "1 if self.calls == 1 else 0"),
])
@pytest.mark.parametrize("expression", [
    "value or False", "value and True", "value and value", "value or value",
    "not (value or False)", "not (value and False)",
    "(value or False) and True", "(value and False) or True",
    "value if value or False else False", "False if value and False else value",
])
def test_assertion_short_circuit_truth_runs_only_at_the_consumed_operands(
    protocol, annotation, result, expression,
):
    assert_semantics(f'''
        from pyjs import js
        @js
        class Changing:
            def __init__(self):
                self.calls = 0
            def {protocol}(self) -> {annotation}:
                self.calls += 1
                print("truth", self.calls)
                return {result}
        @js
        def message() -> str:
            print("message")
            return "failed"
        value = Changing()
        try:
            assert {expression}, message()
            print("passed")
        except AssertionError:
            print("failed")
        print(value.calls)
    ''')


@pytest.mark.parametrize("empty, present", [
    ("[]", "[0]"), ("()", "(0,)"), ("{}", "{0: 0}"),
    ("set[int]()", "{0}"), ("''", "'0'"), ("0", "1"), ("None", "True"),
])
def test_assertions_share_collection_and_scalar_truthiness(empty, present):
    assert_semantics(f'''
        try:
            assert {empty}
        except AssertionError:
            print("empty")
        value = {present}
        assert value
        print("present")
    ''')


def test_assertion_length_protocol_and_errors_evaluate_once():
    assert_semantics('''
        from pyjs import js
        @js
        class Sized:
            def __init__(self, count: int):
                self.count = count
            def __len__(self) -> int:
                print("length")
                if self.count < 0:
                    raise ValueError("unavailable")
                return self.count
        @js
        def condition(count: int) -> Sized:
            print("condition")
            return Sized(count)
        @js
        def message() -> str:
            print("message")
            return "empty"
        for count in [0, 1, -1]:
            try:
                assert condition(count), message()
            except (AssertionError, ValueError) as error:
                print(str(error))
    ''')


def test_assertion_union_truth_dispatches_without_erasing_the_value():
    assert_semantics('''
        from pyjs import js
        @js
        def check(value: list[int] | str | None) -> None:
            try:
                assert value, "empty"
                if isinstance(value, str):
                    print(value.upper())
                else:
                    print(value[0])
            except AssertionError as error:
                print(str(error))
        check([])
        check([0])
        check("")
        check("kept")
        check(None)
    ''')


@pytest.mark.parametrize("contract", [EXCEPTION_CONTROL_FLOW_CONTRACT, EXCEPTION_CLEANUP_CONTRACT, EXCEPTION_VALUE_IDENTITY_CONTRACT, CUSTOM_EXCEPTION_CONTRACT, EXCEPTION_OBJECT_CONTRACT], ids=["handlers", "cleanup", "owned-value", "custom", "custom-owned"])
def test_shared_exception_control_flow_contract(contract):
    assert_semantics(contract.print_source + "\nmain()\n")


def test_shared_context_manager_contract():
    assert_semantics(CONTEXT_MANAGER_CONTRACT.print_source + "\nmain()\n")


def test_custom_exceptions_preserve_type_and_message():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class ValidationError(Exception):
            pass

        try:
            raise ValidationError("invalid")
        except Exception as error:
            print(isinstance(error, ValidationError))
            print(str(error))
        """
    )


def test_specific_handlers_preserve_order_and_rethrow_unmatched_errors():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class ValidationError(ValueError):
            pass

        @js
        def classify(kind: int):
            try:
                if kind == 1:
                    raise ValidationError("validation")
                if kind == 2:
                    raise TypeError("type")
                raise Exception("other")
            except ValidationError:
                print("validation")
            except (TypeError, ValueError) as error:
                print(str(error))

        for kind in (1, 2):
            classify(kind)
        try:
            classify(3)
        except Exception:
            print("other")
        """
    )


def test_common_exception_types_preserve_hierarchy_and_runtime_identity():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class MissingSetting(KeyError):
            pass

        @js
        def assertion_message() -> str:
            print("message")
            return "failed"

        @js
        def classify(kind: int):
            try:
                if kind == 1:
                    raise MissingSetting("setting")
                if kind == 2:
                    raise IndexError("index")
                if kind == 3:
                    raise RuntimeError("runtime")
                raise AssertionError("assertion")
            except MissingSetting:
                print("missing")
            except LookupError:
                print("lookup")
            except RuntimeError:
                print("runtime")
            except AssertionError:
                print("assertion")

        for kind in (1, 2, 3, 4):
            classify(kind)

        assert True, assertion_message()
        try:
            assert False, assertion_message()
        except AssertionError as error:
            print(str(error))

        try:
            next(iter([]))
        except StopIteration:
            print("stopped")
        """
    )


def test_not_implemented_error_preserves_runtime_error_hierarchy():
    assert_semantics(
        """\
        try:
            raise NotImplementedError("missing implementation")
        except RuntimeError as error:
            print(isinstance(error, NotImplementedError))
            print(str(error))
        """
    )


def test_try_else_only_runs_after_a_successful_body_and_precedes_finally():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def run(fail: bool):
            try:
                print("body")
                if fail:
                    raise ValueError("failed")
            except ValueError:
                print("handled")
            else:
                print("succeeded")
            finally:
                print("finally")

        run(False)
        run(True)
        """
    )


def test_try_else_does_not_run_after_return_or_catch_its_own_errors():
    assert_semantics(
        """\
        from pyjs import js

        @js
        def finish(early: bool) -> int:
            try:
                if early:
                    return 1
            except ValueError:
                print("handled")
            else:
                print("else")
            finally:
                print("finally")
            return 2

        print(finish(True))
        print(finish(False))
        try:
            try:
                print("body")
            except ValueError:
                print("inner")
            else:
                raise TypeError("from else")
        except TypeError:
            print("outer")
        """
    )


def test_bare_raise_rethrows_the_active_exception():
    assert_semantics(
        """\
        from pyjs import js

        @js
        class ValidationError(ValueError):
            pass

        @js
        def validate():
            try:
                raise ValidationError("invalid")
            except ValidationError as error:
                print(str(error))
                raise

        try:
            validate()
        except ValidationError as error:
            print(isinstance(error, ValidationError), str(error))
        """
    )
