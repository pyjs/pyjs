import pytest

from pyjs.analysis.diagnostics import CompilationError
from pyjs.javascript.source import compile_source

from .helpers import assert_semantics


@pytest.mark.parametrize("array_type", [
    "Int8Array", "Int16Array", "Int32Array", "Uint8Array", "Uint8ClampedArray",
    "Uint16Array", "Uint32Array", "Float16Array", "Float32Array", "Float64Array",
])
def test_typed_array_iteration_is_live_repeatable_and_bounded(array_type):
    assert_semantics(f"""
        from pyjs import js
        from pyjs.javascript import {array_type}

        @js
        def main() -> None:
            values = {array_type}([1, 2, 3, 4])
            view = values.subarray(1, 3)
            result = 0
            for value in view:
                result += int(value)
                values[2] = 9
            assert result == 11
            result = 0
            for value in view:
                result += int(value)
            assert result == 11
            for value in {array_type}(0):
                raise AssertionError("An empty typed array must not yield values")
            print(result)

        main()
    """)


def test_fractional_and_negative_typed_array_values_are_not_coerced():
    assert_semantics("""
        from pyjs import js
        from pyjs.javascript import Float64Array, Int8Array

        @js
        def main() -> None:
            result = 0.0
            for value in Float64Array([-1.25, 2.5]):
                result += float(value)
            assert result == 1.25
            for value in Int8Array([-1, -128]):
                result += float(value)
            assert result == -127.75
            print(result)

        main()
    """)


def test_explicit_typed_array_iterators_read_live_values_and_keep_independent_cursors():
    assert_semantics("""
        from pyjs import js
        from pyjs.javascript import Uint8Array

        @js
        def main() -> None:
            values = Uint8Array([1, 2, 3, 4])
            view = values.subarray(1, 3)
            first = iter(view)
            second = iter(view)
            values[1] = 7
            assert next(first) == 7
            values[1] = 8
            assert next(second) == 8
            values[2] = 9
            assert next(first) == 9 and next(second) == 9
            assert next(first, -1) == -1
            values[2] = 10
            assert next(first, -1) == -1
            assert next(iter(view)) == 8
            assert any(Uint8Array([0, 2]))
            assert not any(Uint8Array(0))
            print("live independent iterators")

        main()
    """)


@pytest.mark.parametrize("array_type", ["BigInt64Array", "BigUint64Array"])
def test_bigint_typed_array_iteration_matches_indexed_values(array_type):
    assert_semantics(f"""
        from pyjs import int64, js
        from pyjs.javascript import {array_type}

        @js
        def main() -> None:
            values = {array_type}([int64(9007199254740993), int64(7)])
            position = 0
            for value in values:
                assert value == values[position]
                position += 1
            assert position == 2
            print(position)

        main()
    """)


def test_signed_and_unsigned_elements_keep_their_width_through_views_and_iteration():
    assert_semantics("""
        from pyjs import int64, js
        from pyjs.javascript import BigInt64Array, BigUint64Array, uint64

        @js
        def main() -> None:
            signed = BigInt64Array([1, -1, 3])
            unsigned = BigUint64Array(signed.buffer)
            assert unsigned[1] == uint64(18446744073709551615)
            assert unsigned[1] + 1 == 0
            assert next(iter(unsigned.subarray(1))) + 1 == 0
            copy = unsigned.slice(1)
            unsigned[1] = uint64(9223372036854775808)
            assert signed[1] - 1 == int64(9223372036854775807)
            assert copy[0] + 1 == 0
            signed.set(signed.subarray(0, 2), 1)
            assert signed[1] == 1 and signed[2] == int64(-9223372036854775808)
            print("wrapped")

        main()
    """)


def test_typed_array_conversions_preserve_low_bits_and_handle_number_inputs():
    assert_semantics("""
        from pyjs import int64, js
        from pyjs.javascript import BigInt64Array, Uint32Array, Uint8ClampedArray

        @js
        def main() -> None:
            wide = int64(9007199254740993)
            narrow = Uint32Array([wide, wide])
            assert narrow[0] == 1
            narrow[0] = wide + 1
            narrow.set(BigInt64Array([wide + 2]), 1)
            assert narrow[0] == 2 and narrow[1] == 3
            converted = BigInt64Array(narrow)
            converted.set([-1.75], 0)
            converted[1] = 4
            assert converted[0] == -1 and converted[1] == 4
            assert Uint8ClampedArray([wide])[0] == 255
            print("converted")

        main()
    """)


def test_typed_array_bounds_and_represented_indices():
    assert_semantics("""
        from pyjs import int64, js
        from pyjs.javascript import Uint32Array

        @js
        def main() -> None:
            items = Uint32Array(int64(2))
            items[int64(0)] = 3
            items.set([5], int64(1))
            for index in [-1, 2]:
                try:
                    items[index] = 7
                except IndexError:
                    print("write")
                try:
                    print(items[index])
                except IndexError:
                    print("read")
            print(items[int64(0)], items[int64(1)])

        main()
    """)


def test_buffer_offsets_lengths_and_view_bounds_accept_represented_indices():
    assert_semantics("""
        from pyjs import int64, js
        from pyjs.javascript import ArrayBuffer, DataView, Uint32Array

        @js
        def main() -> None:
            buffer = ArrayBuffer(int64(16))
            view = DataView(buffer, int64(4), int64(8))
            view.setInt32(int64(0), 42, True)
            assert view.getInt32(int64(0), True) == 42
            items = Uint32Array(buffer, int64(4), int64(2))
            assert items.slice(int64(0), int64(1))[0] == 42
            assert items.subarray(int64(0), int64(1))[0] == 42
            print(buffer.slice(int64(4), int64(12)).byteLength)

        main()
    """)


def test_dynamic_typed_array_inputs_preserve_length_buffer_and_element_semantics():
    assert_semantics("""
        from pyjs import js
        from pyjs.javascript import BigInt64Array

        @js
        def make(values: object) -> BigInt64Array:
            return BigInt64Array(values)

        @js
        def main() -> None:
            data = make([3, 4])
            shared = make(data.buffer)
            shared[1] = 9
            print(data[1], make(2).length)

        main()
    """)


def test_typed_array_construction_and_set_consume_mapping_keys():
    assert_semantics("""
        from pyjs import js
        from pyjs.javascript import BigInt64Array, Uint8Array

        @js
        def copy(data: object) -> None:
            small = Uint8Array(data)
            large = BigInt64Array(data)
            print(small[0], small[1], large[0], large[1])
            small.set(data)
            large.set(data)
            print(small[0], small[1], large[0], large[1])

        @js
        def main() -> None:
            data = {3: 21, 7: 41}
            small = Uint8Array(data)
            large = BigInt64Array(data)
            print(small[0], small[1], large[0], large[1])
            small.set({1: 99, 2: 43})
            large.set({1: 99, 2: 43})
            print(small[0], small[1], large[0], large[1])
            copy(data)

        main()
    """)


def test_native_array_arguments_do_not_turn_into_an_options_object():
    with pytest.raises(CompilationError, match="parameter 'values' is positional-only"):
        compile_source("from pyjs.javascript import BigInt64Array\n"
                       "def main() -> None: BigInt64Array(values=[1, 2])")


def test_number_predicates_do_not_coerce_other_types():
    assert_semantics("""
        from pyjs import int64, js
        from pyjs.javascript import Number, uint64

        @js
        def main() -> None:
            assert Number.isSafeInteger(Number.MAX_SAFE_INTEGER)
            assert Number.isSafeInteger(Number.MIN_SAFE_INTEGER)
            assert not Number.isSafeInteger(Number.MAX_SAFE_INTEGER + 1)
            assert not Number.isInteger(1.5)
            assert Number.isInteger(2.0)
            assert not Number.isFinite(True)
            assert not Number.isInteger("1")
            assert not Number.isSafeInteger(int64(1))
            assert not Number.isFinite(uint64(1))
            assert Number.isNaN(float("nan"))
            assert not Number.isFinite(float("inf"))
            print("number")

        main()
    """)
