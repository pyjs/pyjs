"""JavaScript storage boundaries shared by the typed-array bindings."""

from pyjs import js


def analyze_constructor(call):
    # The analyzer initializes its builtins by importing the JS bindings.
    from pyjs.analysis.analyzer import BUILTINS, analyzed_value_type, iterable_protocol
    from pyjs.analysis.objects import Constant
    from pyjs.analysis.type_relations import get_type_members, is_builtin_class
    from pyjs.analysis.value_representation import analyzed_representation
    from pyjs.javascript import ArrayBuffer, SharedArrayBuffer
    from pyjs.python import abstract_iterable, is_int64_format

    result = call.standard()
    if not result.args:
        return result
    values = result.args[0]
    source = analyzed_value_type(values)
    if source in (BUILTINS.search("int"), BUILTINS.search("bool")):
        result.args[0] = call.visitor.normalize_integer_index_value(call.node.args[0], values)
        return result
    protocol = iterable_protocol(source, analyzed_representation(values))
    if protocol is None and all(
        item.py_obj in (ArrayBuffer, SharedArrayBuffer) for item in get_type_members(source)
    ):
        return result
    array = result.obj.py_obj
    if array._kind in ("float", "clamped"):
        kind = "number"
    elif array._size == 8:
        kind = "bigint"
    else:
        kind = "integer"
    # Native constructors already handle homogeneous inputs of their own kind.
    may_be_mapping = abstract_iterable(source) or any(
        is_builtin_class(item, "dict") for item in get_type_members(source)
    )
    if protocol is not None and not protocol.representation_conflict and not may_be_mapping:
        formats = protocol.item_numeric_formats
        ordinary = protocol.ordinary_item_types
        if kind == "bigint":
            if not ordinary and formats and all(map(is_int64_format, formats)):
                return result
        elif ordinary <= {"int", "bool", "float"} and not any(map(is_int64_format, formats)):
            return result
    result.args[0] = call.runtime_call(
        constructor_input if protocol is None else array_input,
        "object", [values, Constant(BUILTINS.search("str"), value=kind)],
    )
    return result


@js.inline("{array}.length")
def _length(array: object) -> int: ...


@js.inline("{array}[{index}]")
def _read(array: object, index: int) -> object: ...


@js
def read_element(array: object, index: int) -> object:
    if index < 0 or index >= _length(array):
        raise IndexError("typed array index out of range")
    return _read(array, index)


@js
def storage_kind(array: object) -> str: ...


storage_kind.source("""\
if (array instanceof BigInt64Array || array instanceof BigUint64Array) return 'bigint';
if (array instanceof Uint8ClampedArray || array instanceof Float32Array ||
    array instanceof Float64Array || (typeof Float16Array !== 'undefined' && array instanceof Float16Array))
    return 'number';
return 'integer';
""")


@js
def storage_value(kind: str, value: object) -> object: ...


storage_value.source("""\
if (kind === 'bigint') {
    if (typeof value === 'number') return Number.isFinite(value) ? BigInt(Math.trunc(value)) : 0n;
    return BigInt(value);
}
if (typeof value !== 'bigint') return value;
if (kind === 'number') return Number(value);
// Avoid rounding away low bits before the destination narrows the integer.
return Number(BigInt.asUintN(32, value));
""")


@js.inline("{array}[{index}] = {value}")
def _write(array: object, index: int, value: object) -> None: ...


@js
def write_element(array: object, index: int, value: object) -> None:
    if index < 0 or index >= _length(array):
        raise IndexError("typed array index out of range")
    _write(array, index, storage_value(storage_kind(array), value))


@js.inline("{array}.set({items}, {offset})")
def _set(array: object, items: object, offset: int) -> None: ...


@js.inline("ArrayBuffer.isView({values})")
def _view(values: object) -> bool: ...


@js
def _converted(values: object, kind: str) -> object: ...


@_converted.inline(convert=storage_value)
def _converted(values, kind, convert, **kwargs):
    from pyjs.python import dynamic_iterable_source

    return f"Array.from({dynamic_iterable_source(values)}, value => {convert}({kind}, value))"


@js
def array_input(values: object, kind: str) -> object:
    if _view(values) and (storage_kind(values) == "bigint") == (kind == "bigint"):
        return values
    return _converted(values, kind)


@js.inline("typeof {value}[Symbol.iterator] === 'function'")
def _iterable(value: object) -> bool: ...


@js.inline("(typeof {value} === 'bigint' ? Number({value}) : {value})")
def _length_or_buffer(value: object) -> object: ...


@js
def constructor_input(values: object, kind: str) -> object:
    if _iterable(values):
        return array_input(values, kind)
    return _length_or_buffer(values)


@js
def set_elements(array: object, values: object, offset: int = 0) -> None:
    _set(array, array_input(values, storage_kind(array)), offset)
