"""Typed ECMAScript APIs shared by JavaScript targets."""

import json
import math
import struct
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Self, TypedDict, overload
from urllib.parse import quote, unquote

from pyjs import int64, js
from pyjs.decorators import configure_js, integer_index_parameters
from pyjs.numeric import NumericFormat, _FixedInteger

from .typed_arrays import analyze_constructor, read_element, set_elements, write_element

__all__ = [
    "ArrayBuffer",
    "BigInt64Array",
    "BigUint64Array",
    "DataView",
    "Date",
    "Float16Array",
    "Float32Array",
    "Float64Array",
    "Int8Array",
    "Int16Array",
    "Int32Array",
    "JSON",
    "JSONObject",
    "Math",
    "Number",
    "Promise",
    "PromiseResolvers",
    "PromiseSettledResult",
    "SharedArrayBuffer",
    "TypedArray",
    "Uint8Array",
    "Uint8ClampedArray",
    "Uint16Array",
    "Uint32Array",
    "WebAssembly",
    "WebAssemblyInstance",
    "WebAssemblyInstantiatedSource",
    "WebAssemblyMemory",
    "WebAssemblyModule",
    "encodeURIComponent",
    "decodeURIComponent",
    "typeof",
    "uint64",
]


@js.inline("typeof {value}")
def typeof(value: object) -> str:
    """JavaScript's native typeof operator, without Python type emulation."""
    raise NotImplementedError("typeof requires the JavaScript runtime")


@js.native
class Promise[T](Awaitable[T]):
    """Native JavaScript promise with resolved value type T.

    Executors run immediately; reactions run in microtasks. Resolution adopts
    other promises, and there is no asyncio-style cancellation. This binding
    requires a JavaScript runtime, not CPython's event loop.
    """

    def __init__(
        self,
        executor: Callable[[Callable[[T | Awaitable[T]], None], Callable[[object], None]], None],
        /,
    ):
        raise NotImplementedError("Promise requires the JavaScript runtime")

    def __await__(self) -> Iterator[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @overload
    def then(self) -> Promise[T]: ...

    @overload
    def then[U](
        self, onfulfilled: None, onrejected: Callable[[object], U | Awaitable[U]], /,
    ) -> Promise[T | U]: ...

    @overload
    def then[U](
        self,
        onfulfilled: Callable[[T], U | Awaitable[U]],
        onrejected: Callable[[object], U | Awaitable[U]] | None = None,
        /,
    ) -> Promise[U]: ...

    def then[U](
        self,
        onfulfilled: Callable[[T], U | Awaitable[U]] | None = None,
        onrejected: Callable[[object], U | Awaitable[U]] | None = None,
        /,
    ) -> Promise[T | U]: ...

    def catch[U](self, onrejected: Callable[[object], U | Awaitable[U]], /) -> Promise[T | U]: ...

    @js.inline("{self}.finally({_args_joined})")
    def finally_(self, onfinally: Callable[[], None | Awaitable[None]], /) -> Promise[T]: ...

    @classmethod
    def resolve(cls, value: T | Awaitable[T], /) -> Promise[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def reject(cls, reason: object, /) -> Promise[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def all[U](cls, values: Iterable[U | Awaitable[U]], /) -> Promise[list[U]]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def allSettled[U](cls, values: Iterable[U | Awaitable[U]], /) -> Promise[list[PromiseSettledResult[U]]]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def race(cls, values: Iterable[T | Awaitable[T]], /) -> Promise[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def any(cls, values: Iterable[T | Awaitable[T]], /) -> Promise[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    def withResolvers(cls) -> PromiseResolvers[T]:
        raise NotImplementedError("Promise requires the JavaScript runtime")

    @classmethod
    @js.inline("globalThis.Promise.try({callback})")
    def try_(cls, callback: Callable[[], T | Awaitable[T]], /) -> Promise[T]:
        """Invoke a zero-argument callback immediately, capturing its failure."""
        raise NotImplementedError("Promise requires the JavaScript runtime")


@js.native
class PromiseResolvers[T]:
    promise: Promise[T]
    resolve: Callable[[T | Awaitable[T]], None]
    reject: Callable[[object], None]


@js.native
class PromiseSettledResult[T]:
    status: str
    value: T | None
    reason: object


@js.native
class ArrayBuffer:
    """Fixed-length or resizable raw binary data buffer."""
    @integer_index_parameters("length")
    def __init__(self, length: int, /):
        if length < 0:
            raise ValueError("ArrayBuffer length cannot be negative")
        self.byteLength: int = length
        self.maxByteLength: int = length
        self.resizable: bool = False
        allocate_buffer(self, length)

    @staticmethod
    def isView(value: object) -> bool:
        return isinstance(value, (DataView, TypedArray))

    @integer_index_parameters("begin", "end")
    def slice(self, begin: int = 0, end: int | None = None, /) -> ArrayBuffer:
        start, stop, _step = slice(begin, end).indices(self.byteLength)
        result = ArrayBuffer(max(0, stop - start))
        result._bytes[:] = self._bytes[start:stop]
        return result


@js.native
class SharedArrayBuffer:
    """Raw binary data buffer shared between JavaScript agents."""
    @integer_index_parameters("length")
    def __init__(self, length: int, /):
        if length < 0:
            raise ValueError("SharedArrayBuffer length cannot be negative")
        self.byteLength: int = length
        self.growable: bool = False
        self.maxByteLength: int = length
        allocate_buffer(self, length)

    @integer_index_parameters("newLength")
    def grow(self, newLength: int, /) -> None: ...

    @integer_index_parameters("begin", "end")
    def slice(self, begin: int = 0, end: int | None = None, /) -> SharedArrayBuffer:
        start, stop, _step = slice(begin, end).indices(self.byteLength)
        result = SharedArrayBuffer(max(0, stop - start))
        result._bytes[:] = self._bytes[start:stop]
        return result


@js.native
class DataView:
    """Low-level view over an array buffer."""
    @integer_index_parameters("byteOffset", "byteLength")
    def __init__(
        self,
        buffer: ArrayBuffer | SharedArrayBuffer,
        byteOffset: int = 0,
        byteLength: int | None = None,
        /,
    ):
        if byteOffset < 0 or byteOffset > buffer.byteLength or (
            byteLength is not None
            and (byteLength < 0 or byteOffset + byteLength > buffer.byteLength)
        ):
            raise ValueError("DataView range is outside its buffer")
        self.buffer: ArrayBuffer | SharedArrayBuffer = buffer
        self.byteLength: int = (
            buffer.byteLength - byteOffset if byteLength is None else byteLength
        )
        self.byteOffset: int = byteOffset

    @integer_index_parameters("byteOffset")
    def getFloat32(self, byteOffset: int, littleEndian: bool = False, /) -> float:
        return float(read_data_view(self, "f", byteOffset, littleEndian))

    @integer_index_parameters("byteOffset")
    def getInt32(self, byteOffset: int, littleEndian: bool = False, /) -> int:
        return int(read_data_view(self, "i", byteOffset, littleEndian))

    @integer_index_parameters("byteOffset")
    def setFloat32(
        self,
        byteOffset: int,
        value: float,
        littleEndian: bool = False,
        /,
    ) -> None:
        write_data_view(self, "f", byteOffset, value, littleEndian)

    @integer_index_parameters("byteOffset")
    def setInt32(
        self,
        byteOffset: int,
        value: int,
        littleEndian: bool = False,
        /,
    ) -> None:
        write_data_view(self, "i", byteOffset, value, littleEndian)


@js.native
def read_data_view(
    view: DataView,
    format_code: str,
    byte_offset: int,
    little_endian: bool,
) -> int | float:
    if byte_offset < 0 or byte_offset + 4 > view.byteLength:
        raise ValueError("DataView read is outside its range")
    byte_order = "<" if little_endian else ">"
    return struct.unpack_from(
        byte_order + format_code,
        view.buffer._bytes,
        view.byteOffset + byte_offset,
    )[0]


@js.native
def write_data_view(
    view: DataView,
    format_code: str,
    byte_offset: int,
    value: int | float,
    little_endian: bool,
) -> None:
    if byte_offset < 0 or byte_offset + 4 > view.byteLength:
        raise ValueError("DataView write is outside its range")
    if format_code == "i":
        if isinstance(value, float) and not math.isfinite(value):
            value = 0
        converted = int(value) & 0xFFFFFFFF
        value = converted - 0x100000000 if converted >= 0x80000000 else converted
    else:
        value = float(value)
        if math.isfinite(value):
            try:
                struct.pack("f", value)
            except OverflowError:
                value = math.copysign(math.inf, value)
    struct.pack_into(
        ("<" if little_endian else ">") + format_code,
        view.buffer._bytes,
        view.byteOffset + byte_offset,
        value,
    )


class uint64(_FixedInteger):
    """Unsigned JavaScript BigInt storage for BigUint64Array."""

    __slots__ = ()
    __pyjs_numeric_format__ = NumericFormat("integer", 64, False, "javascript")


@js.native
class TypedArray:
    """Shared buffer and view API. Use a concrete array type for element reads.

    JavaScript uses different arithmetic for Number and BigInt elements.
    A concrete type preserves this distinction through indexing and iteration.
    """

    _format = "f"
    _kind = "float"
    _size = 4
    BYTES_PER_ELEMENT = 4

    @integer_index_parameters("byteOffset", "length")
    @js.native
    def __init__(
        self,
        values: object = 0,
        byteOffset: int = 0,
        length: int | None = None,
        /,
    ):
        self.buffer: ArrayBuffer | SharedArrayBuffer = ArrayBuffer(0)
        self.byteLength: int = 0
        self.byteOffset: int = 0
        self.length: int = 0
        fill_typed_array(self, values, byteOffset, length)

    @__init__.analyze
    def __init__(call):
        return analyze_constructor(call)

    @integer_index_parameters("index")
    @js.inline(call=write_element)
    def __setitem__(self, index: int, value: int | float) -> None:
        write_typed_array_item(self, index, value)

    @js.inline("{self}.length")
    def __len__(self) -> int:
        return self.length

    @integer_index_parameters("offset")
    @js.inline(call=set_elements)
    def set(self, values: object, offset: int = 0, /) -> None:
        items = typed_array_values(values)
        if offset < 0 or offset + len(items) > self.length:
            raise ValueError("typed array set range is outside the destination")
        for index, value in enumerate(items, offset):
            write_typed_array_item(self, index, value)

    @integer_index_parameters("start", "end")
    def slice(self, start: int = 0, end: int | None = None, /) -> Self:
        first, stop, _step = slice(start, end).indices(self.length)
        return type(self)([
            read_typed_array_item(self, index) for index in range(first, stop)
        ])

    @integer_index_parameters("begin", "end")
    def subarray(self, begin: int = 0, end: int | None = None, /) -> Self:
        first, stop, _step = slice(begin, end).indices(self.length)
        return type(self)(
            self.buffer,
            self.byteOffset + first * self._size,
            max(0, stop - first),
        )


@js.native
class BigInt64Array(TypedArray):
    _format = "q"
    _kind = "signed"
    _size = 8
    BYTES_PER_ELEMENT = 8

    @integer_index_parameters("index")
    @js.inline(call=read_element)
    def __getitem__(self, index: int) -> int64:
        return int64(read_typed_array_item(self, index))

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[int64]:
        for index in range(self.length):
            yield self[index]


@js.native
class BigUint64Array(TypedArray):
    _format = "Q"
    _kind = "unsigned"
    _size = 8
    BYTES_PER_ELEMENT = 8

    @integer_index_parameters("index")
    @js.inline(call=read_element)
    def __getitem__(self, index: int) -> uint64:
        return uint64(read_typed_array_item(self, index))

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[uint64]:
        for index in range(self.length):
            yield self[index]


@js.native
class _NumberArray[T](TypedArray):
    @integer_index_parameters("index")
    @js.inline(call=read_element)
    def __getitem__(self, index: int) -> T:
        return read_typed_array_item(self, index)

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[T]:
        for index in range(self.length):
            yield self[index]


@js.native
class Float16Array(_NumberArray[float]):
    _format = "e"
    _kind = "float"
    _size = 2
    BYTES_PER_ELEMENT = 2


@js.native
class Float32Array(_NumberArray[float]):
    _format = "f"
    _kind = "float"
    _size = 4
    BYTES_PER_ELEMENT = 4


@js.native
class Float64Array(_NumberArray[float]):
    _format = "d"
    _kind = "float"
    _size = 8
    BYTES_PER_ELEMENT = 8


@js.native
class Int8Array(_NumberArray[int]):
    _format = "b"
    _kind = "signed"
    _size = 1
    BYTES_PER_ELEMENT = 1


@js.native
class Int16Array(_NumberArray[int]):
    _format = "h"
    _kind = "signed"
    _size = 2
    BYTES_PER_ELEMENT = 2


@js.native
class Int32Array(_NumberArray[int]):
    _format = "i"
    _kind = "signed"
    _size = 4
    BYTES_PER_ELEMENT = 4


@js.native
class Uint8Array(_NumberArray[int]):
    _format = "B"
    _kind = "unsigned"
    _size = 1
    BYTES_PER_ELEMENT = 1


@js.native
class Uint8ClampedArray(_NumberArray[int]):
    _format = "B"
    _kind = "clamped"
    _size = 1
    BYTES_PER_ELEMENT = 1


@js.native
class Uint16Array(_NumberArray[int]):
    _format = "H"
    _kind = "unsigned"
    _size = 2
    BYTES_PER_ELEMENT = 2


@js.native
class Uint32Array(_NumberArray[int]):
    _format = "I"
    _kind = "unsigned"
    _size = 4
    BYTES_PER_ELEMENT = 4


@js.native
class WebAssemblyMemory:
    """Linear memory exported by an ECMAScript WebAssembly instance."""
    buffer: ArrayBuffer


@js.native
class WebAssemblyModule:
    """Compiled ECMAScript WebAssembly module."""
    pass


@js.native
class WebAssemblyInstance:
    """Instantiated ECMAScript WebAssembly module and its exports."""
    exports: object


@js.native
class WebAssemblyInstantiatedSource:
    """Result of compiling and instantiating WebAssembly bytes."""
    module: WebAssemblyModule
    instance: WebAssemblyInstance


@js.native
class WebAssembly:
    """ECMAScript WebAssembly namespace."""
    @staticmethod
    @js.inline(lambda source, imports="undefined", **_: (
        f"WebAssembly.instantiate({source}, ({imports}) ?? undefined)"
    ))
    async def instantiate(
        source: ArrayBuffer | TypedArray,
        imports: object | None = None,
    ) -> WebAssemblyInstantiatedSource:
        """Instantiate bytes; use a TypedDict for the JavaScript import object."""
        ...


@js.native
def allocate_buffer(buffer: object, length: int) -> None:
    buffer._bytes = bytearray(length)


@js.native
def fill_typed_array(
    array: object,
    values: object,
    byte_offset: int,
    length: int | None,
) -> None:
    if isinstance(values, int):
        if values < 0:
            raise ValueError("typed array length cannot be negative")
        if byte_offset != 0 or length is not None:
            raise TypeError("byteOffset and length require an array buffer")
        array.length = values
        array.buffer = ArrayBuffer(values * array._size)
    elif isinstance(values, (ArrayBuffer, SharedArrayBuffer)):
        if byte_offset < 0 or byte_offset % array._size:
            raise ValueError("typed array byteOffset is not aligned")
        if byte_offset > values.byteLength:
            raise ValueError("typed array byteOffset is outside its buffer")
        remaining = values.byteLength - byte_offset
        if length is None:
            if remaining % array._size:
                raise ValueError("buffer byte length is not aligned for this typed array")
            array.length = remaining // array._size
        else:
            if length < 0 or length * array._size > remaining:
                raise ValueError("typed array length is outside its buffer")
            array.length = length
        array.buffer = values
        array.byteOffset = byte_offset
    else:
        if byte_offset != 0 or length is not None:
            raise TypeError("byteOffset and length require an array buffer")
        items = typed_array_values(values)
        array.length = len(items)
        array.buffer = ArrayBuffer(array.length * array._size)
        converted = [coerce_typed_array_item(array, item) for item in items]
        struct.pack_into(
            f"<{array.length}{array._format}",
            array.buffer._bytes,
            0,
            *converted,
        )
    array.byteLength = array.length * array._size


@js.native
def coerce_typed_array_item(array: object, value: object) -> object:
    kind = array._kind
    if kind == "float":
        number = float(value)
        if array._size < 8 and math.isfinite(number):
            try:
                struct.pack(f"<{array._format}", number)
            except OverflowError:
                return math.copysign(math.inf, number)
        return number
    if kind == "clamped":
        number = float(value)
        if math.isnan(number) or number <= 0:
            return 0
        if number >= 255:
            return 255
        return round(number)
    if isinstance(value, float) and not math.isfinite(value):
        converted = 0
    else:
        converted = int(value)
    bits = array._size * 8
    converted &= (1 << bits) - 1
    if kind == "signed" and converted >= 1 << (bits - 1):
        converted -= 1 << bits
    return converted


@js.native
def typed_array_values(values: object) -> list[object]:
    if isinstance(values, TypedArray):
        return [read_typed_array_item(values, index) for index in range(values.length)]
    return list(values)


@js.native
def read_typed_array_item(array: object, index: int) -> object:
    if index < 0 or index >= array.length:
        raise IndexError("typed array index out of range")
    offset = array.byteOffset + index * array._size
    return struct.unpack_from(f"<{array._format}", array.buffer._bytes, offset)[0]


@js.native
def write_typed_array_item(array: object, index: int, value: object) -> None:
    if index < 0 or index >= array.length:
        raise IndexError("typed array index out of range")
    offset = array.byteOffset + index * array._size
    struct.pack_into(
        f"<{array._format}",
        array.buffer._bytes,
        offset,
        coerce_typed_array_item(array, value),
    )


@js.native
def typed_array_bytes(array: object) -> object:
    start = array.byteOffset
    return bytes(array.buffer._bytes[start:start + array.byteLength])


@js.native
class Date:
    """JavaScript date with a CPython implementation for SSR and tests."""
    def __init__(self, value: int | str | None = None):
        if value is None:
            self._datetime = datetime.now(UTC)
        elif isinstance(value, str):
            self._datetime = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            self._datetime = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=value)

    @staticmethod
    def now() -> int:
        return time.time_ns() // 1_000_000

    def getTime(self) -> float:
        """Return epoch milliseconds; native JavaScript returns NaN for invalid dates."""
        delta = self._datetime.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
        return float((delta.days * 86_400 + delta.seconds) * 1_000
                     + delta.microseconds // 1_000)

    def toISOString(self) -> str:
        return self._datetime.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def getMonth(self) -> int:
        return self._datetime.astimezone().month - 1

    def getDate(self) -> int:
        return self._datetime.astimezone().day

    def getFullYear(self) -> int:
        return self._datetime.astimezone().year

    def getHours(self) -> int:
        return self._datetime.astimezone().hour

    def getMinutes(self) -> int:
        return self._datetime.astimezone().minute

    def toLocaleDateString(self) -> str:
        return self._datetime.astimezone().strftime("%x")

    def toLocaleString(self) -> str:
        return self._datetime.astimezone().strftime("%x %X")

    def toLocaleTimeString(self) -> str:
        return self._datetime.astimezone().strftime("%X")


@js.native
class Number:
    """ECMAScript Number predicates do not coerce non-number inputs."""

    MAX_SAFE_INTEGER = 2**53 - 1
    MIN_SAFE_INTEGER = -MAX_SAFE_INTEGER

    @staticmethod
    def isFinite(value: object, /) -> bool:
        if isinstance(value, int):
            return not isinstance(value, (bool, int64, uint64))
        return isinstance(value, float) and math.isfinite(value)

    @staticmethod
    def isInteger(value: object, /) -> bool:
        return Number.isFinite(value) and int(value) == value

    @staticmethod
    def isSafeInteger(value: object, /) -> bool:
        return Number.isInteger(value) and abs(value) <= Number.MAX_SAFE_INTEGER

    @staticmethod
    def isNaN(value: object, /) -> bool:
        return isinstance(value, float) and math.isnan(value)


@js.native
class Math:
    """JavaScript mathematical APIs not supplied by Python modules."""
    @staticmethod
    def random() -> float:
        # The JS random module itself imports the typed-array bindings.
        import random

        return random.random()


class JSONObject(TypedDict):
    """Statically declared plain object accepted by JSON operations."""
    pass


type JSONScalar = str | bool | int | float | None


@js.inline("JSON.stringify({value})")
def _stringify_unchecked(value: object) -> str:
    return json.dumps(value, default=vars, separators=(",", ":"))


@js.native
class JSON:
    """Parse typed JSON values and serialize JSON-compatible values."""
    @staticmethod
    def parse[T: JSONObject | list[JSONObject] | JSONScalar | list[JSONScalar]](value: str) -> T:
        return json.loads(value)

    @staticmethod
    @js.inline("JSON.stringify(({value}) ?? null)")
    def stringify(value: JSONObject | list[JSONObject] | JSONScalar | list[JSONScalar]) -> str:
        return _stringify_unchecked(value)


def _analyze_stringify(call):
    import ast

    from pyjs.analysis.diagnostics import DiagnosticCode
    from pyjs.analysis.value_representation import analyzed_representation

    call.visitor.validate_call_shape(call.node, call.function)
    if any(isinstance(value, ast.Starred) for value in call.node.args):
        call.visitor.fail(
            call.node, DiagnosticCode.INCOMPATIBLE_ARGUMENT,
            "JSON.stringify requires one explicit value argument",
        )
    result = call.standard()
    value = result.args[0] if result.args else result.keywords[0].value
    representation = analyzed_representation(value)
    if representation is not None and any(
        numeric.kind == "integer" and numeric.bits == 64
        for numeric in representation.numeric_formats
    ):
        call.visitor.fail(
            call.node,
            DiagnosticCode.INCOMPATIBLE_ARGUMENT,
            "JSON.stringify cannot serialize int64 values as JavaScript BigInt",
            help="Convert int64 values to strings, or explicitly to int within the safe integer range.",
        )
    # Native keyword calls normally build an options object; JSON takes a value.
    result.args = [value]
    result.keywords = []
    return result


def _stringify_value(value: JSONObject | list[JSONObject] | JSONScalar | list[JSONScalar]) -> str:
    return JSON.stringify(value)


JSON.stringify.value(_stringify_value)
configure_js(JSON.stringify, analysis=_analyze_stringify)


@js.native
def encodeURIComponent(value: str) -> str:
    return quote(value, safe="-_.!~*'()")


@js.inline("""((value) => {{
    try {{ return decodeURIComponent(value); }}
    catch (error) {{ throw new RangeError('Malformed URI component', {{cause: error}}); }}
}})({value})""")
def decodeURIComponent(value: str) -> str:
    """Decode UTF-8 URI escapes, raising ValueError for malformed input."""
    for part in value.split('%')[1:]:
        if len(part) < 2 or any(c not in '0123456789abcdefABCDEF' for c in part[:2]):
            raise ValueError('Malformed URI component')
    return unquote(value, errors='strict')
