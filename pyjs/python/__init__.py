import ast
import builtins
from collections.abc import Callable, Iterable, Iterator
from functools import partial
from typing import Self, overload

from pyjs import JS, js
from pyjs.decorators import (
    configure_js,
    integer_index_parameters,
    js_metadata,
    preserves_numeric_format,
)
from pyjs.javascript.console import node_console, read_utf8_line
from pyjs.numeric import NumericFormat


def is_int64_format(value: NumericFormat | None) -> bool:
    return (
        value is not None
        and value.kind == "integer"
        and value.bits == 64
    )


def representation_uses_int64(representation) -> bool:
    return representation is not None and any(
        is_int64_format(value) for value in representation.numeric_formats
    )


def formats_use_int64(formats) -> bool:
    return any(is_int64_format(value) for value in formats)


def numeric_normalizer_name(value: NumericFormat | None) -> str | None:
    if value is None:
        return None
    if value.kind == "float":
        return "normalize_float32" if value.bits == 32 else None
    prefix = "int" if value.signed else "uint"
    return f"normalize_{prefix}{value.bits}"


def uses_int64_format(
    self_format: NumericFormat | None,
    arg_formats: tuple[NumericFormat | None, ...] | list[NumericFormat | None],
) -> bool:
    return is_int64_format(self_format) or any(map(is_int64_format, arg_formats))


def operation_numeric_format(self_format, arg_formats) -> NumericFormat | None:
    formats = {value for value in (self_format, *arg_formats) if value is not None}
    return next(iter(formats)) if len(formats) == 1 else None


def has_ordinary_float(arg_types, arg_formats) -> bool:
    return any(
        numeric is None
        and any(
            type_name(member) == "float"
            for member in getattr(value_type, "types", (value_type,))
        )
        for value_type, numeric in zip(arg_types, arg_formats, strict=True)
    )


def normalize_numeric_expression(value: str, numeric: NumericFormat | None) -> str:
    if numeric is None or numeric.kind == "float" and numeric.bits == 64:
        return value
    if numeric.kind == "float":
        return f"Math.fround({value})"
    if numeric.bits == 64:
        method = "asIntN" if numeric.signed else "asUintN"
        return f"BigInt.{method}(64,BigInt({value}))"
    if numeric.bits == 32:
        return f"({value}|0)" if numeric.signed else f"({value}>>>0)"
    shift = 32 - numeric.bits
    if numeric.signed:
        return f"(({value}<<{shift})>>{shift})"
    return f"({value}&{(1 << numeric.bits) - 1})"


def numeric_addition_expression(
    left: str,
    right: str,
    numeric: NumericFormat | None,
) -> str:
    if is_int64_format(numeric):
        method = "asIntN" if numeric.signed else "asUintN"
        return f"BigInt.{method}(64,BigInt({left})+BigInt({right}))"
    return normalize_numeric_expression(f"{left}+{right}", numeric)


@js
def require_unpack_count(values: list[object], expected: int) -> list[object]:
    actual = len(values)
    if actual > expected:
        raise ValueError(
            "too many values to unpack (expected "
            + str(expected)
            + ", got "
            + str(actual)
            + ")"
        )
    if actual < expected:
        raise ValueError(
            "not enough values to unpack (expected "
            + str(expected)
            + ", got "
            + str(actual)
            + ")"
        )
    return values


@js
def unpack_starred(
    values: list[object],
    before: int,
    after: int,
) -> list[object]:
    actual = len(values)
    expected = before + after
    if actual < expected:
        raise ValueError(
            "not enough values to unpack (expected at least "
            + str(expected)
            + ", got "
            + str(actual)
            + ")"
        )
    suffix_start = actual - after
    result: list[object] = values[:before]
    result.append(values[before:suffix_start])
    result.extend(values[suffix_start:])
    return result


@js.inline("({value} !== null && typeof {value} === 'object' && Object.getPrototypeOf({value}) === Object.prototype)")
def is_plain_record(value: object) -> bool: ...


@js.inline("({value} instanceof Map ? {value}.entries() : Object.entries({value}))")
def mapping_repr_items(value: object) -> Iterable[tuple[object, object]]: ...


@js.inline("(Object.hasOwn({value}, '$pyjsName') ? {value}.$pyjsName : {value}.name)")
def function_name(value: object) -> str: ...


@js.inline("typeof {value} === 'function'")
def is_function(value: object) -> bool: ...


# ES classes have a non-writable prototype; ordinary functions do not.
@js.inline("Object.getOwnPropertyDescriptor({value}, 'prototype')?.writable === false")
def is_class_constructor(value: object) -> bool: ...


@js.inline("Object.prototype.toString.call({value}) === '[object Object]' "
           "? Object.getPrototypeOf({value})?.constructor : null")
def instance_constructor(value: object) -> object: ...


@js.inline("typeof {value}?.__repr__ === 'function' ? {value}.__repr__() : null")
def custom_repr_or_none(value: object) -> str | None: ...


@js.inline("typeof {value}?.__str__ === 'function' ? {value}.__str__() : null")
def custom_str_or_none(value: object) -> str | None: ...


# Calling str() on the erased object here would retain every reachable
# __str__ override, including dependencies from unrelated classes.
@js.inline("String({value})")
def host_string(value: object) -> str: ...


@js.inline("typeof {value}?.__ne__ === 'function' ? {value}.__ne__({other}) : null")
def custom_ne_or_none(value: object, other: object) -> bool | None: ...


@js.inline("{value}.replaceAll({old}, {replacement})")
def replace_all(value: str, old: str, replacement: str) -> str:
    """Use native replaceAll internally without exposing it on Python str."""
    ...


@js
def repr_string(value: str) -> str:
    quote = "'"
    if "'" in value and '"' not in value:
        quote = '"'
    escaped = replace_all(value, "\\", "\\\\")
    escaped = replace_all(escaped, "\n", "\\n")
    escaped = replace_all(escaped, "\r", "\\r")
    escaped = replace_all(escaped, "\t", "\\t")
    escaped = replace_all(escaped, quote, "\\" + quote)
    return quote + escaped + quote


@js
def float_string(value: float) -> str: ...


float_string.source(
    r"""if (Number.isNaN(value)) return 'nan';
if (value === Infinity) return 'inf';
if (value === -Infinity) return '-inf';
if (Object.is(value, -0)) return '-0.0';
const magnitude = Math.abs(value);
let text = magnitude !== 0 && (magnitude < 1e-4 || magnitude >= 1e16)
    ? value.toExponential()
    : String(value);
if (!text.includes('e') && Number.isInteger(value)) return text + '.0';
return text.replace(/e([+-]?)(\d+)$/, (_, sign, exponent) =>
    `e${sign || '+'}${exponent.padStart(2, '0')}`
);
"""
)


# A synchronous __repr__ can call back through a different renderer.
# JS Map keys preserve identity even for mutable containers.
active_reprs: JS[dict[object, str]] = {}


@js
def repr_value(value: object) -> str:
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, str):
        return repr_string(value)

    marker = active_reprs.get(value)
    if marker is not None:
        return marker
    if isinstance(value, list):
        active_reprs[value] = "[...]"
        try:
            parts: list[str] = []
            for item in value:
                parts.append(repr_value(item))
            return "[" + ", ".join(parts) + "]"
        finally:
            del active_reprs[value]

    if isinstance(value, dict) or is_plain_record(value):
        active_reprs[value] = "{...}"
        try:
            entries: list[str] = []
            for key, item in mapping_repr_items(value):
                entries.append(repr_value(key) + ": " + repr_value(item))
            return "{" + ", ".join(entries) + "}"
        finally:
            del active_reprs[value]

    if isinstance(value, set):
        if not value:
            return "set()"
        active_reprs[value] = "set(...)"
        try:
            set_parts: list[str] = []
            for item in value:
                set_parts.append(repr_value(item))
            return "{" + ", ".join(set_parts) + "}"
        finally:
            del active_reprs[value]

    if is_function(value):
        name = function_name(value)
        if is_class_constructor(value):
            return "<class '" + name + "'>"
        return "<function " + name + ">"
    custom = custom_repr_or_none(value)
    if custom is not None:
        return custom
    constructor = instance_constructor(value)
    if constructor is not None:
        return "<" + function_name(constructor) + " object>"
    return host_string(value)


@js
def repr_tuple(values: tuple[object]) -> str:
    marker = active_reprs.get(values)
    if marker is not None:
        return marker
    active_reprs[values] = "(...)"
    try:
        parts: list[str] = []
        for value in values:
            parts.append(repr_value(value))
        suffix = "," if len(parts) == 1 else ""
        return "(" + ", ".join(parts) + suffix + ")"
    finally:
        del active_reprs[values]


@js.inline("{values}.splice({start}, {delete_count}, ...{replacement})")
def splice(
    values: list[object],
    start: int,
    delete_count: int,
    replacement: list[object],
) -> None: ...


@js.inline("{values}.splice({index}, 1)[0]")
def splice_list_item(values: list[object], index: int) -> object: ...


@js
def equal_value(left: object, right: object) -> bool:
    return left == right


# Root equality must call authored __eq__ even for aliased operands. Only
# container/member comparisons may bypass it using identity (including below).
equal_value.source(
    """\
const numeric = value => typeof value === 'number' ||
    typeof value === 'boolean' || typeof value === 'bigint';
if (numeric(left) && numeric(right)) {
    if (typeof left === 'bigint' || typeof right === 'bigint') {
        const integer = typeof left === 'bigint' ? right : left;
        if (typeof integer === 'number' && !Number.isInteger(integer)) return false;
        return BigInt(left) === BigInt(right);
    }
    return Number(left) === Number(right);
}
if (Array.isArray(left) && Array.isArray(right)) {
    if (left === right) return true;
    return left.length === right.length &&
        left.every((value, index) => value === right[index] || equal_value(value, right[index]));
}
const plainObject = value => value !== null && typeof value === 'object' &&
    Object.getPrototypeOf(value) === Object.prototype;
if (left === right && (left instanceof Map || plainObject(left))) return true;
const mappingEntries = value => value instanceof Map ? [...value] :
    plainObject(value) ? Object.entries(value) : null;
const missing = {};
const mappingValue = (mapping, key) => {
    if (mapping instanceof Map) {
        return mapping.has(key) ? mapping.get(key) : missing;
    }
    return typeof key === 'string' && Object.hasOwn(mapping, key) ?
        mapping[key] : missing;
};
const leftEntries = mappingEntries(left);
const rightEntries = mappingEntries(right);
if (leftEntries !== null && rightEntries !== null) {
    if (leftEntries.length !== rightEntries.length) return false;
    for (const [key, value] of leftEntries) {
        const exact = mappingValue(right, key);
        if (exact !== missing) {
            if (value !== exact && !equal_value(value, exact)) return false;
            continue;
        }
        let found = false;
        for (const [otherKey, otherValue] of rightEntries) {
            if (key === otherKey || equal_value(key, otherKey)) {
                if (value !== otherValue && !equal_value(value, otherValue)) return false;
                found = true;
                break;
            }
        }
        if (!found) return false;
    }
    return true;
}
if (left instanceof Set && right instanceof Set) {
    if (left === right) return true;
    if (left.size !== right.size) return false;
    for (const value of left) {
        if (right.has(value)) continue;
        let found = false;
        for (const other of right) {
            if (equal_value(value, other)) {
                found = true;
                break;
            }
        }
        if (!found) return false;
    }
    return true;
}
if (left !== null && typeof left?.__eq__ === 'function') {
    return left.__eq__(right);
}
if (right !== null && typeof right?.__eq__ === 'function') {
    return right.__eq__(left);
}
return left === right;
"""
)


@js
def contains_equal(values: set[object], item: object) -> bool:
    if item in values:
        return True
    for value in values:
        if value is item or equal_value(value, item):
            return True
    return False


@js
def not_equal_value(left: object, right: object) -> bool:
    custom = custom_ne_or_none(left, right)
    if custom is not None:
        return custom
    custom = custom_ne_or_none(right, left)
    if custom is not None:
        return custom
    return not equal_value(left, right)


@js
def truthy(value: object) -> bool: ...


truthy.source(
    """\
if (value === null || value === false) return false;
if (typeof value === 'number') return value !== 0 || Number.isNaN(value);
if (typeof value === 'string' || Array.isArray(value)) return value.length !== 0;
if (value instanceof Map || value instanceof Set) return value.size !== 0;
if (typeof value === 'object') {
    if (Object.getPrototypeOf(value) === Object.prototype) {
        return Object.keys(value).length !== 0;
    }
    if (typeof value.__bool__ === 'function') return value.__bool__();
    if (typeof value.__len__ === 'function') {
        const length = value.__len__();
        if (length < 0) throw new RangeError('__len__() should return >= 0');
        return length !== 0;
    }
}
return true;
"""
)


@js
def find_equal_sequence_item(
    values: list[object],
    item: object,
    start: int = 0,
    stop: int | None = None,
) -> int:
    bounds = slice_indices(len(values), start, stop, 1)
    for index in range(bounds[0], bounds[1]):
        if values[index] is item or equal_value(values[index], item):
            return index
    return -1


@js
def contains_equal_sequence_item(
    values: Iterable[object],
    item: object,
) -> bool:
    for value in values:
        if value is item or equal_value(value, item):
            return True
    return False


@js
def count_equal_sequence_items(
    values: list[object],
    item: object,
) -> int:
    count = 0
    for value in values:
        if value is item or equal_value(value, item):
            count += 1
    return count


@js
def title_string(value: str) -> str: ...


title_string.source(
    r"""return value.replace(/\p{L}+/gu, (word) => {
    const chars = Array.from(word);
    return chars[0].toUpperCase() + chars.slice(1).join('').toLowerCase();
});
"""
)


@js
def sequence_index(
    values: list[object],
    item: object,
    start: int = 0,
    stop: int | None = None,
) -> int:
    index = find_equal_sequence_item(values, item, start, stop)
    if index < 0:
        raise ValueError(repr(item) + " is not in list")
    return index


@js
def remove_list_item(values: list[object], item: object) -> None:
    index = find_equal_sequence_item(values, item)
    if index < 0:
        raise ValueError("list.remove(x): x not in list")
    splice_list_item(values, index)


@js.inline("{mapping}.delete({key})")
def delete_mapping_item(mapping: dict[object, object], key: object) -> None: ...


@js.inline("typeof {key} === 'string' ? \"'\" + {key} + \"'\" : String({key})")
def key_error_message(key: object) -> str: ...


@js
def slice_indices(
    length: int,
    start: int | None,
    stop: int | None,
    step: int | None,
) -> list[int]:
    actual_step = 1 if step is None else step
    if actual_step == 0:
        raise ValueError("slice step cannot be zero")
    forward = actual_step > 0

    if start is None:
        actual_start = 0 if forward else length - 1
    else:
        actual_start = start
        if actual_start < 0:
            actual_start += length
        if forward:
            if actual_start < 0:
                actual_start = 0
            elif actual_start > length:
                actual_start = length
        elif actual_start < -1:
            actual_start = -1
        elif actual_start >= length:
            actual_start = length - 1

    if stop is None:
        actual_stop = length if forward else -1
    else:
        actual_stop = stop
        if actual_stop < 0:
            actual_stop += length
        if forward:
            if actual_stop < 0:
                actual_stop = 0
            elif actual_stop > length:
                actual_stop = length
        elif actual_stop < -1:
            actual_stop = -1
        elif actual_stop >= length:
            actual_stop = length - 1

    return [actual_start, actual_stop, actual_step]


@js
def slice_list(
    values: list[object],
    start: int | None,
    stop: int | None,
    step: int | None,
) -> list[object]:
    bounds = slice_indices(len(values), start, stop, step)
    result: list[object] = []
    index = bounds[0]
    while index < bounds[1] if bounds[2] > 0 else index > bounds[1]:
        result.append(values[index])
        index += bounds[2]
    return result


@js
def slice_string(
    value: str,
    start: int | None,
    stop: int | None,
    step: int | None,
) -> str:
    bounds = slice_indices(len(value), start, stop, step)
    result: list[str] = []
    index = bounds[0]
    while index < bounds[1] if bounds[2] > 0 else index > bounds[1]:
        result.append(value[index])
        index += bounds[2]
    return "".join(result)


@js.inline("[...{value}]")
def string_characters(value: str) -> list[str]: ...


@js
def strip_string(
    value: str,
    chars: str | None,
    left: bool,
    right: bool,
) -> str: ...


strip_string.source(
    r"""const values = Array.from(value);
const selected = chars === null ? null : new Set(chars);
const whitespace = /[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/u;
const shouldStrip = character => selected === null ?
    whitespace.test(character) : selected.has(character);
let start = 0;
let end = values.length;
if (left) while (start < end && shouldStrip(values[start])) start++;
if (right) while (end > start && shouldStrip(values[end - 1])) end--;
return values.slice(start, end).join('');
"""
)


@js
def search_string(
    value: str,
    needle: str,
    start: int | None,
    end: int | None,
    mode: str,
) -> int: ...


search_string.source(
    """\
const values = Array.from(value);
const selected = Array.from(needle);
const length = values.length;
let first = start === null ? 0 : start;
if (first < 0) first = Math.max(length + first, 0);
else if (first > length) return mode === 'count' ? 0 : -1;
let last = end === null ? length : end;
if (last < 0) last = Math.max(length + last, 0);
else last = Math.min(last, length);
if (last < first) return mode === 'count' ? 0 : -1;
if (selected.length === 0) {
    return mode === 'count' ? last - first + 1 :
        mode === 'reverse' ? last : first;
}
const matchesAt = index => {
    for (let offset = 0; offset < selected.length; offset++) {
        if (values[index + offset] !== selected[offset]) return false;
    }
    return true;
};
if (mode === 'count') {
    let count = 0;
    for (let index = first; index + selected.length <= last;) {
        if (matchesAt(index)) {
            count++;
            index += selected.length;
        } else {
            index++;
        }
    }
    return count;
}
if (mode === 'reverse') {
    for (let index = last - selected.length; index >= first; index--) {
        if (matchesAt(index)) return index;
    }
} else {
    for (let index = first; index + selected.length <= last; index++) {
        if (matchesAt(index)) return index;
    }
}
return -1;
"""
)


def search_inline(
    self,
    sub,
    search_string,
    start="0",
    end="null",
    mode="forward",
    raising=False,
    **kwargs,
):
    found = f"{search_string}({self},{sub},{start},{end},'{mode}')"
    if not raising:
        return found
    return (
        "((index)=>{if(index<0)throw new RangeError('substring not found');"
        f"return index;}})({found})"
    )


@js
def justify_string(
    value: str,
    width: int,
    fill: str,
    mode: str,
) -> str: ...


justify_string.source(
    """\
if (Array.from(fill).length !== 1) {
    throw new TypeError('The fill character must be exactly one character long');
}
const padding = width - Array.from(value).length;
if (padding <= 0) return value;
if (mode === 'zero' && /^[+-]/.test(value)) {
    return value[0] + fill.repeat(padding) + value.slice(1);
}
const left = mode === 'left' ? 0 :
    mode === 'center' ? Math.floor(padding / 2) : padding;
return fill.repeat(left) + value + fill.repeat(padding - left);
"""
)


def justify_inline(
    self,
    width,
    justify_string,
    fillchar="' '",
    mode="left",
    **kwargs,
):
    return f"{justify_string}({self},{width},{fillchar},'{mode}')"


@js
def partition_string(
    value: str,
    separator: str,
    reverse: bool,
) -> tuple[str, str, str]: ...


partition_string.source(
    """\
if (separator === '') throw new RangeError('empty separator');
const index = reverse ? value.lastIndexOf(separator) : value.indexOf(separator);
if (index < 0) return reverse ? ['', '', value] : [value, '', ''];
return [
    value.slice(0, index),
    separator,
    value.slice(index + separator.length),
];
"""
)


def affix_inline(
    self,
    _arg_strs,
    _arg_types,
    prefix=None,
    suffix=None,
    start="0",
    end="null",
    **kwargs,
):
    is_suffix = suffix is not None
    affix = suffix if is_suffix else prefix
    if len(_arg_strs) == 1 and type_name(_arg_types[0]) == "str":
        method = "endsWith" if is_suffix else "startsWith"
        return f"{self}.{method}({affix})"
    return (
        "((value,affix,start,end,suffix)=>{const values=Array.from(value);"
        "const length=values.length;let first=start;"
        "if(first<0)first=Math.max(length+first,0);"
        "else if(first>length)return false;"
        "let last=end===null?length:end;"
        "if(last<0)last=Math.max(length+last,0);"
        "else last=Math.min(last,length);if(last<first)return false;"
        "const selected=values.slice(first,last).join('');"
        "const choices=Array.isArray(affix)?affix:[affix];"
        "return choices.some(choice=>suffix?selected.endsWith(choice):"
        "selected.startsWith(choice));})"
        f"({self},{affix},{start},{end},{str(is_suffix).lower()})"
    )


@js
def replace_string(
    value: str,
    old: str,
    replacement: str,
    count: int = -1,
) -> str:
    if old != "":
        return replacement.join(value.split(old, count))

    characters = string_characters(value)
    replacements = len(characters) + 1
    if count >= 0 and count < replacements:
        replacements = count
    result = ""
    index = 0
    while index < len(characters):
        if index < replacements:
            result += replacement
        result += characters[index]
        index += 1
    if index < replacements:
        result += replacement
    return result


@js
def split_string(
    value: str,
    separator: str | None = None,
    maxsplit: int = -1,
    reverse: bool = False,
) -> list[str]: ...


split_string.source(
    """\
if (separator === '') throw new RangeError('empty separator');
if (separator !== null) {
    if (maxsplit < 0 && !reverse) return value.split(separator);
    const parts = [];
    if (reverse) {
        let end = value.length;
        for (let count = 0; maxsplit < 0 || count < maxsplit; count++) {
            const position = end - separator.length;
            if (position < 0) break;
            const index = value.lastIndexOf(separator, position);
            if (index < 0) break;
            parts.push(value.slice(index + separator.length, end));
            end = index;
        }
        parts.push(value.slice(0, end));
        parts.reverse();
        return parts;
    }
    let start = 0;
    for (let count = 0; count < maxsplit; count++) {
        const index = value.indexOf(separator, start);
        if (index < 0) break;
        parts.push(value.slice(start, index));
        start = index + separator.length;
    }
    parts.push(value.slice(start));
    return parts;
}
const whitespace = /[\\u0009-\\u000d\\u001c-\\u0020\\u0085\\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]/u;
const parts = [];
if (reverse) {
    let end = value.length;
    while (end > 0 && whitespace.test(value[end - 1])) end--;
    while (end > 0) {
        if (maxsplit >= 0 && parts.length >= maxsplit) {
            parts.push(value.slice(0, end));
            break;
        }
        let start = end;
        while (start > 0 && !whitespace.test(value[start - 1])) start--;
        parts.push(value.slice(start, end));
        end = start;
        while (end > 0 && whitespace.test(value[end - 1])) end--;
    }
    parts.reverse();
    return parts;
}
let start = 0;
while (start < value.length && whitespace.test(value[start])) start++;
while (start < value.length) {
    if (maxsplit >= 0 && parts.length >= maxsplit) {
        parts.push(value.slice(start));
        break;
    }
    let end = start;
    while (end < value.length && !whitespace.test(value[end])) end++;
    parts.push(value.slice(start, end));
    start = end;
    while (start < value.length && whitespace.test(value[start])) start++;
}
return parts;
"""
)


@js
def split_lines(value: str, keepends: bool) -> list[str]: ...


split_lines.source(
    r"""const parts = [];
let start = 0;
let index = 0;
while (index < value.length) {
    const character = value[index];
    let lineBreak = 0;
    if (character === '\r') {
        lineBreak = value[index + 1] === '\n' ? 2 : 1;
    } else if (
        character === '\n' || character === '\v' || character === '\f' ||
        character === '\x1c' || character === '\x1d' || character === '\x1e' ||
        character === '\x85' || character === '\u2028' || character === '\u2029'
    ) {
        lineBreak = 1;
    }
    if (lineBreak === 0) {
        index++;
        continue;
    }
    parts.push(value.slice(start, keepends ? index + lineBreak : index));
    index += lineBreak;
    start = index;
}
if (start < value.length) parts.push(value.slice(start));
return parts;
"""
)


@js
def copy_set(values: Iterable[object]) -> set[object]: ...


copy_set.source("""\
if (values instanceof Map) return new Set(values.keys());
if (values != null && typeof values === 'object' && !values[Symbol.iterator])
    return new Set(Object.keys(values));
return new Set(values);
""")


@js
def update_set(target: set[object], *iterables: Iterable[object]) -> None:
    for values in iterables:
        for value in copy_set(values):
            target.add(value)
    return None


@js
def union_set(
    left: set[object],
    *iterables: Iterable[object],
) -> set[object]:
    result = left.copy()
    update_set(result, *iterables)
    return result


@js
def intersection_set(
    left: set[object],
    *iterables: Iterable[object],
) -> set[object]:
    result = left.copy()
    for values in iterables:
        selected = copy_set(values)
        for value in result.copy():
            if value not in selected:
                result.discard(value)
    return result


@js
def difference_set(
    left: set[object],
    *iterables: Iterable[object],
) -> set[object]:
    result = left.copy()
    for values in iterables:
        for value in copy_set(values):
            result.discard(value)
    return result


@js
def symmetric_difference_set(left: set[object], right: Iterable[object]) -> set[object]:
    result = left.copy()
    for value in copy_set(right):
        if value in result:
            result.discard(value)
        else:
            result.add(value)
    return result


@js
def intersection_update_set(
    target: set[object],
    *iterables: Iterable[object],
) -> None:
    for values in iterables:
        selected = copy_set(values)
        for value in target.copy():
            if value not in selected:
                target.discard(value)


@js
def difference_update_set(
    target: set[object],
    *iterables: Iterable[object],
) -> None:
    for values in iterables:
        for value in copy_set(values):
            target.discard(value)


@js
def symmetric_difference_update_set(
    target: set[object],
    other: Iterable[object],
) -> None:
    for value in copy_set(other):
        if value in target:
            target.discard(value)
        else:
            target.add(value)


@js
def subset_set(left: set[object], right: Iterable[object]) -> bool:
    right_set = copy_set(right)
    for value in left:
        if contains_equal(right_set, value):
            continue
        return False
    return True


@js
def superset_set(left: set[object], right: Iterable[object]) -> bool:
    return subset_set(copy_set(right), left)


@js
def disjoint_set(left: set[object], right: Iterable[object]) -> bool:
    right_set = copy_set(right)
    for value in left:
        if contains_equal(right_set, value):
            return False
    return True


@js
def set_list_slice(
    target: list[object],
    values: list[object],
    start: int | None = None,
    stop: int | None = None,
    step: int | None = None,
) -> None:
    copied: list[object] = []
    for value in values:
        copied.append(value)

    bounds = slice_indices(len(target), start, stop, step)
    actual_start = bounds[0]
    actual_stop = bounds[1]
    actual_step = bounds[2]
    if actual_step == 1:
        delete_count = actual_stop - actual_start
        if delete_count < 0:
            delete_count = 0
        splice(target, actual_start, delete_count, copied)
        return

    indexes: list[int] = []
    index = actual_start
    while index < actual_stop if actual_step > 0 else index > actual_stop:
        indexes.append(index)
        index += actual_step
    if len(indexes) != len(copied):
        raise ValueError(
            f"attempt to assign sequence of size {len(copied)} "
            f"to extended slice of size {len(indexes)}"
        )
    offset = 0
    while offset < len(indexes):
        target[indexes[offset]] = copied[offset]
        offset += 1


@js
def delete_list_slice(
    target: list[object],
    start: int | None = None,
    stop: int | None = None,
    step: int | None = None,
) -> None:
    bounds = slice_indices(len(target), start, stop, step)
    actual_start = bounds[0]
    actual_stop = bounds[1]
    actual_step = bounds[2]
    if actual_step == 1:
        delete_count = actual_stop - actual_start
        if delete_count < 0:
            delete_count = 0
        splice(target, actual_start, delete_count, [])
        return

    indexes: list[int] = []
    index = actual_start
    while index < actual_stop if actual_step > 0 else index > actual_stop:
        indexes.append(index)
        index += actual_step
    offset = len(indexes) - 1 if actual_step > 0 else 0
    while 0 <= offset and offset < len(indexes):
        target.pop(indexes[offset])
        offset += -1 if actual_step > 0 else 1


@js
def delete_list_item(target: list[object], index: int) -> None:
    actual_index = index + len(target) if index < 0 else index
    if actual_index < 0 or actual_index >= len(target):
        raise IndexError("list assignment index out of range")
    splice_list_item(target, actual_index)


@js.inline("{target}[Number({index})]")
def sequence_item_value(target: object, index: int) -> object: ...


@js.inline("{target}[Number({index})]")
def character_value(target: list[str], index: int) -> str: ...


@js.inline("({target}[Number({index})] = {value}, null)")
def assign_list_item(target: list[object], index: int, value: object) -> None: ...


@js
def get_list_item(target: list[object], index: int) -> object:
    actual_index = index + len(target) if index < 0 else index
    if actual_index < 0 or actual_index >= len(target):
        raise IndexError("list index out of range")
    return sequence_item_value(target, actual_index)


@js
def get_tuple_item(target: tuple[object], index: int) -> object:
    actual_index = index + len(target) if index < 0 else index
    if actual_index < 0 or actual_index >= len(target):
        raise IndexError("tuple index out of range")
    return sequence_item_value(target, actual_index)


@js
def get_string_item(target: str, index: int) -> str:
    characters = list(target)
    actual_index = index + len(characters) if index < 0 else index
    if actual_index < 0 or actual_index >= len(characters):
        raise IndexError("string index out of range")
    return character_value(characters, actual_index)


@js
def set_list_item(target: list[object], index: int, value: object) -> None:
    actual_index = index + len(target) if index < 0 else index
    if actual_index < 0 or actual_index >= len(target):
        raise IndexError("list assignment index out of range")
    assign_list_item(target, actual_index, value)


@js
def pop_list_item(target: list[object], index: int = -1) -> object:
    actual_index = index + len(target) if index < 0 else index
    if actual_index < 0 or actual_index >= len(target):
        raise IndexError("pop index out of range")
    return splice_list_item(target, actual_index)


@js
def delete_dict_item(mapping: dict[object, object], key: object) -> None:
    if key not in mapping:
        raise KeyError(key_error_message(key))
    delete_mapping_item(mapping, key)


@js.inline("{mapping}.get({key})")
def mapping_value(mapping: dict[object, object], key: object) -> object: ...


@js
def get_dict_item(mapping: dict[object, object], key: object) -> object:
    if key not in mapping:
        raise KeyError(key_error_message(key))
    return mapping_value(mapping, key)


@js
def pop_dict_item(
    mapping: dict[object, object],
    key: object,
    has_default: bool,
    default: object,
) -> object:
    if key not in mapping:
        if has_default:
            return default
        raise KeyError(key_error_message(key))
    value = mapping_value(mapping, key)
    delete_mapping_item(mapping, key)
    return value


@js
def update_dict(
    target: dict[object, object],
    values: dict[object, object] | Iterable[tuple[object, object]],
) -> None:
    if isinstance(values, dict):
        for key, value in values.items():
            target[key] = value
    else:
        for key, value in values:
            target[key] = value


@js
def pop_dict_pair(mapping: dict[object, object]) -> tuple[object, object]: ...


pop_dict_pair.source(
    """\
let pair;
for (const entry of mapping) pair = entry;
if (pair === undefined) {
    throw new KeyError("'popitem(): dictionary is empty'");
}
mapping.delete(pair[0]);
return pair;
"""
)


@js
def remove_set_item(values: set[object], item: object) -> None:
    if item not in values:
        raise KeyError(key_error_message(item))
    values.discard(item)


@js.inline("{values}.values().next().value")
def first_set_item(values: set[object]) -> object: ...


@js
def pop_set_item(values: set[object]) -> object:
    if len(values) == 0:
        raise KeyError(key_error_message("pop from an empty set"))
    item = first_set_item(values)
    values.discard(item)
    return item


def type_name(value_type):
    return getattr(value_type, "generic_name", None) or value_type.name


def inherits_type(value_type, expected_name):
    while value_type is not None:
        if value_type.name == expected_name and value_type.container.scope.is_builtins:
            return True
        value_type = getattr(value_type, "super", None)
    return False


def runtime_repr(function):
    return js.inline(call=function)


def identity_op(default_op: str, none_op: str):
    def inline(self, other, _arg_types, **kwargs):
        other_type = _arg_types[0]
        compares_with_none = (
            self == "null" or getattr(other_type, "name", None) == "NoneType"
        )
        operator = none_op if compares_with_none else default_op
        return f"{self} {operator} {other}"

    return inline


def sequence_repeat(self, times, **kwargs):
    return (
        "((values,times)=>{const result=[];for(let index=0;index<times;index++)"
        f"result.push(...values);return result;}})({self},{times})"
    )


def string_repeat(self, times, **kwargs):
    try:
        count = int(times)
    except ValueError:
        return f"({times} <= 0 ? '' : {self}.repeat({times}))"
    return f"{self}.repeat({times})" if count > 0 else "''"


def sequence_equality(
    self,
    other,
    equal_value,
    _arg_types,
    sequence_type,
    negate=False,
    **kwargs,
):
    other_type = type_name(_arg_types[0])
    if other_type in {"list", "tuple"} and other_type != sequence_type:
        comparison = "false"
    else:
        comparison = f"{equal_value}({self},{other})"
    return f"!{comparison}" if negate else comparison


@js
def compare_strings(left: str, right: str) -> int: ...


compare_strings.source(
    r"""if (left === right) return 0;
if (!/[\uD800-\uDFFF]/.test(left) && !/[\uD800-\uDFFF]/.test(right)) {
    return left < right ? -1 : 1;
}
const leftChars = Array.from(left);
const rightChars = Array.from(right);
const length = Math.min(leftChars.length, rightChars.length);
for (let index = 0; index < length; index++) {
    const leftCode = leftChars[index].codePointAt(0);
    const rightCode = rightChars[index].codePointAt(0);
    if (leftCode !== rightCode) return leftCode < rightCode ? -1 : 1;
}
return leftChars.length < rightChars.length ? -1 :
    leftChars.length > rightChars.length ? 1 : 0;
"""
)


@js
def compare_values(left: object, right: object) -> int: ...


compare_values.source(
    """\
if (typeof left === 'string' && typeof right === 'string') {
    return compare_strings(left, right);
}
if (Array.isArray(left) && Array.isArray(right)) {
    const length = Math.min(left.length, right.length);
    for (let index = 0; index < length; index++) {
        const order = compare_values(left[index], right[index]);
        if (order !== 0) return order;
    }
    return left.length < right.length ? -1 : left.length > right.length ? 1 : 0;
}
if (typeof left?.__lt__ === 'function') {
    if (left.__lt__(right)) return -1;
    if (right.__lt__(left)) return 1;
    return 0;
}
const numeric = value => typeof value === 'number' ||
    typeof value === 'boolean' || typeof value === 'bigint';
if (numeric(left) && numeric(right)) {
    return left < right ? -1 : left > right ? 1 : 0;
}
throw new TypeError('values do not define a portable ordering');
"""
)
js.references(compare_strings)(compare_values)


@js
def sort_values(
    values: list[object],
    key: callable,
    reverse: bool,
) -> list[object]: ...


sort_values.source(
    """\
const decorated = values.map((value, index) => ({
    value,
    key: key === null ? value : key(value),
    index,
}));
decorated.sort((left, right) => {
    const order = compare_values(left.key, right.key);
    return order === 0 ? left.index - right.index : reverse ? -order : order;
});
for (let index = 0; index < values.length; index++) {
    values[index] = decorated[index].value;
}
return values;
"""
)
js.references(compare_values)(sort_values)


class _object:
    def __init__(self):
        pass

    # ast.Compare

    @js.inline(identity_op("===", "=="))
    def __is__(self, other: object) -> bool: ...

    @js.inline(identity_op("!==", "!="))
    def __is_not__(self, other: object) -> bool: ...

    @js.inline("{self} === {other}")
    def __eq__(self, other: object) -> bool: ...

    @js.inline("{self} !== {other}")
    def __ne__(self, other: object) -> bool: ...

    @js.inline(call=equal_value)
    def __dynamic_eq__(self, other: object) -> bool: ...

    @js.inline(call=not_equal_value)
    def __dynamic_ne__(self, other: object) -> bool: ...

    @js.inline(call=truthy)
    def __dynamic_bool__(self) -> bool: ...

    @js.inline("String({self})")
    def __str__(self) -> str: ...

    @runtime_repr(repr_value)
    def __repr__(self) -> str: ...


@js.inline("undefined")
def _dataclass_missing() -> object: ...


@js.inline("{left}.constructor === {right}.constructor")
def _same_dataclass_type(left: object, right: object) -> bool: ...


def slice_value(self, slice=None, start="null", stop="null", step="null", **kwargs):
    if step in {"null", "1"}:
        if start == "null" and stop == "null":
            return f"{self}.slice()"
        if start == "null":
            start = "0"
        if stop == "null":
            return f"{self}.slice({start})"
        return f"{self}.slice({start},{stop})"
    return f"{slice}({self},{start},{stop},{step})"


def slice_string_value(self, slice=None, start="null", stop="null", step="null", **kwargs):
    if step in {"null", "1"}:
        # JavaScript's string.slice counts UTF-16 units. Python indices count
        # code points, as do our string length and item operations.
        selected = slice_value(f"[...{self}]", start=start, stop=stop, step=step)
        return f"{selected}.join('')"
    return f"{slice}({self},{start},{stop},{step})"


class _type[T](_object): ...


class _tuple[T](_object):
    @js
    def __init__(self, values: Iterable[object] | None = None, /): ...

    @__init__.inline
    def __init__(values=None, _arg_strs=(), _arg_types=(), **kwargs):
        if not _arg_strs:
            return "[]"
        return f"Array.from({iterable_source(values, _arg_types[0])})"

    @js.inline("{self}.length")
    def __len__(self) -> int: ...

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[object]: ...

    @integer_index_parameters("idx")
    @js.inline(call=get_tuple_item)
    def __getitem__(self, idx: int) -> object: ...

    @integer_index_parameters("start", "stop", "step")
    @js.inline(slice_value, slice=slice_list)
    def __slice__(
        self,
        start: int | None = None,
        stop: int | None = None,
        step: int | None = None,
    ) -> Self: ...

    @integer_index_parameters("times")
    @js.inline(sequence_repeat)
    def __mul__(self, times: int, /) -> Self: ...

    @__mul__.analyze
    def __mul__(call):
        return call.sequence_repeat()

    @integer_index_parameters("times")
    @js.inline(sequence_repeat)
    def __rmul__(self, times: int, /) -> Self: ...

    @__rmul__.analyze
    def __rmul__(call):
        return call.sequence_repeat()

    @integer_index_parameters("start", "stop")
    @js.inline(call=sequence_index)
    @js.runtime_dunders("__eq__", item_of="self")
    def index(
        self,
        item: object,
        start: int = 0,
        stop: int | None = None,
        /,
    ) -> int: ...

    @index.analyze
    def index(call):
        return call.compare_collection_item()

    @js.inline(call=count_equal_sequence_items)
    @js.runtime_dunders("__eq__", item_of="self")
    def count(self, item: object, /) -> int: ...

    @count.analyze
    def count(call):
        return call.compare_collection_item()

    @js.inline(call=contains_equal_sequence_item)
    @js.runtime_dunders("__eq__", item_of="self")
    def __contains__(self, item: object, /) -> bool: ...

    @__contains__.analyze
    def __contains__(call):
        return call.compare_collection_item()

    @js.inline(
        partial(sequence_equality, sequence_type="tuple"),
        equal_value=equal_value,
    )
    def __eq__(self, other: object, /) -> bool: ...

    @__eq__.analyze
    def __eq__(call):
        return call.compare_collection()

    @js.inline(
        partial(sequence_equality, sequence_type="tuple", negate=True),
        equal_value=equal_value,
    )
    def __ne__(self, other: object, /) -> bool: ...

    @__ne__.analyze
    def __ne__(call):
        return call.compare_collection()

    @runtime_repr(repr_tuple)
    def __str__(self) -> str: ...

    @runtime_repr(repr_tuple)
    def __repr__(self) -> str: ...


class _Generic(_object): ...


class _Iterable[V](_object):
    @js
    def __iter__(self) -> Iterator[V]: ...

    @__iter__.inline
    def __iter__(self, **kwargs):
        return f"({dynamic_iterable_source(self)})[Symbol.iterator]()"


class _Iterator[V](_Iterable[V]): ...


class _Awaitable[T](_object): ...


def none_text(self, **kwargs):
    return "'None'" if self == "null" else f"({self}, 'None')"


class _NoneType(_object):
    @js.inline(none_text)
    def __str__(self) -> str: ...

    @js.inline(none_text)
    def __repr__(self) -> str: ...


class _Exception(_object):
    def __init__(self, message: str = ""):
        self.message = message
        self.stack: str | None = None

    @js.inline("{self}.message")
    def __str__(self) -> str: ...


class _ValueError(_Exception):
    pass


class _TypeError(_Exception):
    pass


@js
class AttributeError(Exception):
    pass


@js.runtime(AttributeError)
class _AttributeError(_Exception):
    pass


@js
def require_receiver(value: object, name: str) -> object:
    if value is None:
        raise AttributeError("'NoneType' object has no attribute '" + name + "'")
    return value


@js
class NameError(Exception):
    pass


@js
class UnboundLocalError(NameError):
    pass


@js.runtime(NameError)
class _NameError(_Exception):
    pass


@js.runtime(UnboundLocalError)
class _UnboundLocalError(_NameError):
    pass


@js
def read_comprehension_target(value: object, missing: object, name: str, captured: bool) -> object:
    if value is missing:
        if captured:
            raise NameError(
                "cannot access free variable '" + name + "' where it is not associated with a value in enclosing scope"
            )
        raise UnboundLocalError(
            "cannot access local variable '" + name + "' where it is not associated with a value"
        )
    return value


@js
class EOFError(Exception):
    pass


@js.runtime(EOFError)
class _EOFError(_Exception):
    pass


@js
def read_line(prompt: str = "", /) -> str:
    line = read_utf8_line(prompt)
    if line is None:
        raise EOFError("EOF when reading a line")
    return line


@js.inline(call=read_line)
def _input(prompt: str = "", /) -> str: ...


@_input.value
def _input(*prompts: str) -> str:
    return input(prompts[0] if prompts else "")


configure_js(_input, host="node")


@js
class RuntimeError(Exception):
    pass


@js
class NotImplementedError(RuntimeError):
    pass


@js
class LookupError(Exception):
    pass


@js
class KeyError(LookupError):
    pass


# The generated popitem helper refers to PyJS's KeyError declaration, which is
# intentionally defined after the collection helpers. Attach the dependency
# here so the decorator receives this class rather than Python's builtin.
js.references(KeyError)(pop_dict_pair)


@js
class IndexError(LookupError):
    pass


@js
class AssertionError(Exception):
    pass


@js
class StopIteration(Exception):
    pass


@js.runtime(RuntimeError)
class _RuntimeError(_Exception):
    pass


@js.runtime(NotImplementedError)
class _NotImplementedError(_RuntimeError):
    pass


@js.runtime(LookupError)
class _LookupError(_Exception):
    pass


@js.runtime(KeyError)
class _KeyError(_LookupError):
    pass


@js.runtime(IndexError)
class _IndexError(_LookupError):
    pass


@js.runtime(AssertionError)
class _AssertionError(_Exception):
    pass


@js.runtime(StopIteration)
class _StopIteration(_Exception):
    pass


@js
def raise_stop_iteration() -> None:
    raise StopIteration()


def normalize_bigint(value, _arg_formats, _result_format, **kwargs):
    method = "asIntN" if _result_format.signed else "asUintN"
    if not is_int64_format(_arg_formats[0]):
        value = f"BigInt({value})"
    return f"BigInt.{method}(64, {value})"


@js.inline(normalize_bigint)
def _normalize_int64(value: int | str) -> int: ...


@js.inline(normalize_bigint)
def _normalize_uint64(value: int | str) -> int: ...


@js.inline("BigInt({value})")
def _int64_operand(value: int | str) -> int: ...


@js.inline("Number({value})")
def _float_operand(value: int) -> float: ...


@js.inline("Number({value})")
def _bool_to_int(value: bool) -> int: ...


@js
def integer_index(value: int | None) -> int | None: ...


integer_index.source(
    """\
if (value === null) return null;
const number = Number(value);
if (!Number.isSafeInteger(number)) {
    throw new RangeError('integer index exceeds JavaScript safe integer range');
}
return number;
"""
)


@js
def int64_divide(left: int, right: int) -> float: ...


# Round one exact integer ratio; converting both operands to Number first can
# double-round the result.
int64_divide.source(
    """\
if (right === 0n) throw new Error('division by zero');
if (left === 0n) return 0;
const negative = (left < 0n) !== (right < 0n);
let numerator = left < 0n ? -left : left;
let denominator = right < 0n ? -right : right;
let exponent = numerator.toString(2).length - denominator.toString(2).length;
const below = exponent >= 0
    ? numerator < (denominator << BigInt(exponent))
    : (numerator << BigInt(-exponent)) < denominator;
if (below) exponent--;
if (exponent > 1023) return negative ? -Infinity : Infinity;
let scaledNumerator;
let scaledDenominator;
if (exponent < -1022) {
    scaledNumerator = numerator << 1074n;
    scaledDenominator = denominator;
} else {
    const shift = 52 - exponent;
    scaledNumerator = shift >= 0
        ? numerator << BigInt(shift)
        : numerator;
    scaledDenominator = shift >= 0
        ? denominator
        : denominator << BigInt(-shift);
}
let significand = scaledNumerator / scaledDenominator;
const remainder = scaledNumerator % scaledDenominator;
const twice = remainder * 2n;
if (twice > scaledDenominator ||
        (twice === scaledDenominator && significand % 2n !== 0n)) {
    significand++;
}
let result;
if (exponent < -1022) {
    result = Number(significand) * 5e-324;
} else {
    if (significand === 9007199254740992n) {
        significand >>= 1n;
        exponent++;
    }
    result = exponent > 1023
        ? Infinity
        : Number(significand) * 2 ** (exponent - 52);
}
return negative ? -result : result;
"""
)


@js.inline("(({value} << 24) >> 24)")
def _normalize_int8(value: int) -> int: ...


@js.inline("({value} & 255)")
def _normalize_uint8(value: int) -> int: ...


@js.inline("(({value} << 16) >> 16)")
def _normalize_int16(value: int) -> int: ...


@js.inline("({value} & 65535)")
def _normalize_uint16(value: int) -> int: ...


@js.inline("({value} | 0)")
def _normalize_int32(value: int) -> int: ...


@js.inline("({value} >>> 0)")
def _normalize_uint32(value: int) -> int: ...


@js.inline("Math.fround({value})")
def _normalize_float32(value: float) -> float: ...


def int_op(op, r=False, wrap=""):
    def inline(self, other, _arg_types, **kwargs):
        arg_type = _arg_types[0].name
        if arg_type in ("int", "bool"):
            src = []
            if wrap:
                src.append(f"{wrap}(")
            if r:
                src.append(f"{other} {op} {self}")
            else:
                src.append(f"{self} {op} {other}")
            if wrap:
                src.append(")")
            return "".join(src)
        return NotImplemented

    return inline


def bitwise_op(
    self,
    other,
    operator,
    reverse=False,
    _self_format=None,
    _arg_formats=(),
    **kwargs,
):
    left, right = (other, self) if reverse else (self, other)
    if uses_int64_format(_self_format, _arg_formats):
        return f"{left} {operator} {right}"
    return f"Number(BigInt({left}) {operator} BigInt({right}))"


def shift_op(
    self,
    other,
    reverse=False,
    left=False,
    _self_format=None,
    _arg_formats=(),
    _result_format=None,
    **kwargs,
):
    value, count = (other, self) if reverse else (self, other)
    direction = "left" if left else "right"
    operation = "<<" if left else ">>"
    if uses_int64_format(_self_format, _arg_formats):
        return (
            "((value,count)=>{if(count<0n)throw new RangeError("
            "'negative shift count');return value"
            f"{operation}count;}})({value},{count})"
        )
    formats = (
        (_result_format,)
        if _result_format is not None and _result_format.kind == "integer"
        else ()
    )
    if formats:
        numeric = formats[0]
        if reverse or _self_format is None:
            method = "asIntN" if numeric.signed else "asUintN"
            return (
                "((value,count)=>{if(count<0)throw new RangeError("
                "'negative shift count');"
                f"return Number(BigInt.{method}({numeric.bits},"
                f"BigInt(value){operation}BigInt(count)));}})"
                f"({value},{count})"
            )
        signed = numeric.signed or reverse or _self_format is None
        operation = "<<" if left else ">>" if signed else ">>>"
        large_result = "0" if left or not signed else "value<0?-1:0"
        return (
            "((value,count)=>{if(count<0)throw new RangeError("
            "'negative shift count');"
            f"if(count>={numeric.bits})return {large_result};"
            f"return value{operation}count;}})({value},{count})"
        )
    large_count = (
        "if(value===0)return 0;throw new RangeError("
        "'integer result exceeds JavaScript safe integer range');"
        if left
        else "return value<0?-1:0;"
    )
    return (
        f"((value,count)=>{{if(count<0)throw new RangeError('negative shift count');"
        f"if(count>52){{{large_count}}}"
        f"const result=Number(BigInt(value){operation}BigInt(count));"
        "if(!Number.isSafeInteger(result))throw new RangeError("
        f"'integer {direction} shift exceeds JavaScript safe integer range');"
        f"return result;}})({value},{count})"
    )


def number_op(op, r=False):
    def inline(self, other, _arg_types, **kwargs):
        if _arg_types[0].name not in ("int", "float", "bool"):
            return NotImplemented
        return f"{other} {op} {self}" if r else f"{self} {op} {other}"

    return inline


def multiply_op(
    self,
    other,
    reverse=False,
    _self_format=None,
    _arg_formats=(),
    _result_format=None,
    **kwargs,
):
    left, right = (other, self) if reverse else (self, other)
    formats = tuple(
        value
        for value in (_self_format, *_arg_formats)
        if value is not None and value.kind == "integer"
    )
    if (
        formats
        and _result_format is not None
        and _result_format.kind == "integer"
        and all(value.bits <= 32 for value in formats)
    ):
        return f"Math.imul({left},{right})"
    return f"{left} * {right}"


def power_op(
    self,
    other,
    reverse=False,
    _self_format=None,
    _arg_formats=(),
    _result_format=None,
    **kwargs,
):
    base, exponent = (other, self) if reverse else (self, other)
    formats = (
        (_result_format,)
        if _result_format is not None and _result_format.kind == "integer"
        else ()
    )
    if not formats or formats[0].bits == 64:
        return f"{base} ** {exponent}"
    numeric = formats[0]
    normalizer = "asIntN" if numeric.signed else "asUintN"
    return (
        "((base,exponent)=>{if(exponent<0)throw new RangeError("
        "'negative exponent is not supported for fixed-width integers');"
        f"return Number(BigInt.{normalizer}({numeric.bits},"
        f"BigInt(base)**BigInt(exponent)));}})({base},{exponent})"
    )


number_multiply_inline = multiply_op
number_reverse_multiply_inline = partial(multiply_op, reverse=True)
number_add_inline = number_op("+")
number_reverse_add_inline = number_op("+", True)
number_subtract_inline = number_op("-")
number_reverse_subtract_inline = number_op("-", True)


def modulo_op(
    self,
    other,
    reverse=False,
    _self_format=None,
    _arg_formats=(),
    **kwargs,
):
    left, right = (other, self) if reverse else (self, other)
    numeric = operation_numeric_format(_self_format, _arg_formats)
    if numeric is not None and numeric.domain == "wgsl":
        if numeric.kind == "float":
            return f"({left} % {right})"
        return f"((left,right)=>right===0?0:left%right)({left},{right})"
    zero = "0n" if uses_int64_format(_self_format, _arg_formats) else "0"
    return (
        f"((left,right)=>{{if(right==={zero})throw new Error('division by zero');"
        f"return ((left%right)+right)%right;}})({left},{right})"
    )


def division_op(
    self,
    other,
    reverse=False,
    floor=False,
    _self_format=None,
    _arg_formats=(),
    **kwargs,
):
    left, right = (other, self) if reverse else (self, other)
    numeric = operation_numeric_format(_self_format, _arg_formats)
    if numeric is not None and numeric.domain == "wgsl":
        if numeric.kind == "float":
            return f"({left} / {right})"
        return f"((left,right)=>right===0?left:Math.trunc(left/right))({left},{right})"
    int64 = uses_int64_format(_self_format, _arg_formats)
    if int64 and floor:
        return (
            "((left,right)=>{if(right===0n)throw new Error('division by zero');"
            "const quotient=left/right;const remainder=left%right;"
            "return remainder!==0n&&((remainder<0n)!==(right<0n))"
            f"?quotient-1n:quotient;}})({left},{right})"
        )
    result = "Math.floor(left/right)" if floor else "left/right"
    return (
        "((left,right)=>{if(right===0)throw new Error('division by zero');"
        f"return {result};}})({left},{right})"
    )


reverse_division_inline = partial(division_op, reverse=True)
floor_division_inline = partial(division_op, floor=True)
reverse_floor_division_inline = partial(division_op, reverse=True, floor=True)
reverse_modulo_inline = partial(modulo_op, reverse=True)


@js
def float_divmod(left: float, right: float) -> tuple[float, float]: ...


float_divmod.source(
    """\
if (right === 0) throw new Error('division by zero');
let remainder = left % right;
let quotient = (left - remainder) / right;
if (remainder !== 0) {
    if ((right < 0) !== (remainder < 0)) {
        remainder += right;
        quotient -= 1;
    }
} else {
    remainder = right < 0 || Object.is(right, -0) ? -0 : 0;
}
let floor;
if (quotient !== 0) {
    floor = Math.floor(quotient);
    if (quotient - floor > 0.5) floor += 1;
} else {
    const divided = left / right;
    floor = divided < 0 || Object.is(divided, -0) ? -0 : 0;
}
return [floor, remainder];
"""
)


def float_divmod_inline(
    self,
    other,
    float_divmod,
    result,
    reverse=False,
    **kwargs,
):
    left, right = (other, self) if reverse else (self, other)
    return f"{float_divmod}({left},{right})[{result}]"


float_floor_division_inline = partial(float_divmod_inline, result=0)
reverse_float_floor_division_inline = partial(
    float_divmod_inline,
    result=0,
    reverse=True,
)
float_modulo_inline = partial(float_divmod_inline, result=1)
reverse_float_modulo_inline = partial(
    float_divmod_inline,
    result=1,
    reverse=True,
)


@overload
def _divmod(
    left: int | bool,
    right: int | bool,
    /,
) -> tuple[int, int]: ...


@overload
def _divmod(
    left: int | float | bool,
    right: int | float | bool,
    /,
) -> tuple[float, float]: ...


@js
def _divmod(
    left: object,
    right: object,
    /,
) -> tuple[object, object]: ...


@_divmod.inline(float_divmod=float_divmod, integer_index=integer_index)
def _divmod(
    left,
    right,
    float_divmod,
    integer_index,
    _arg_types,
    _arg_formats,
    _arg_representations,
    **kwargs,
):
    numeric = operation_numeric_format(None, _arg_formats)
    ordinary_float = has_ordinary_float(_arg_types, _arg_formats)
    ordinary_bool = _arg_types[0].name == "bool"
    if ordinary_bool and numeric is not None and numeric.kind == "integer":
        numeric = None
        if representation_uses_int64(_arg_representations[1]):
            right = f"{integer_index}({right})"
    if ordinary_float:
        numeric = None
    if numeric is None or numeric.kind != "integer":
        if ordinary_float:
            if representation_uses_int64(_arg_representations[0]):
                left = f"Number({left})"
            if representation_uses_int64(_arg_representations[1]):
                right = f"Number({right})"
        return f"{float_divmod}({left},{right})"
    if numeric.bits == 64:
        method = "asIntN" if numeric.signed else "asUintN"
        return (
            "((left,right)=>{if(right===0n)throw new Error('division by zero');"
            "let remainder=left%right;let quotient=left/right;"
            "if(remainder!==0n&&((right<0n)!==(remainder<0n))){"
            "remainder+=right;quotient-=1n;}"
            f"return [BigInt.{method}(64,quotient),"
            f"BigInt.{method}(64,remainder)];}})(BigInt({left}),BigInt({right}))"
        )
    result = f"{float_divmod}({left},{right})"
    quotient = normalize_numeric_expression("values[0]", numeric)
    remainder = normalize_numeric_expression("values[1]", numeric)
    return f"((values)=>[{quotient},{remainder}])({result})"


@_divmod.analyze
def _divmod(call):
    return call.represented_divmod()


@js
def round_ndigits(
    value: int | float | bool,
    ndigits: int,
    preserve_negative_zero: bool,
) -> int | float: ...


round_ndigits.value.source(
    """\
if (typeof value === 'bigint') {
    if (ndigits === null) return value;
    const digits = typeof ndigits === 'bigint' ? ndigits : BigInt(ndigits);
    if (digits >= 0n) return value;
    if (digits < -19n) return 0n;
    const factor = 10n ** -digits;
    let quotient = value / factor;
    const remainder = value % factor;
    const magnitude = remainder < 0n ? -remainder : remainder;
    const doubled = magnitude * 2n;
    if (doubled > factor ||
        (doubled === factor && quotient % 2n !== 0n)) {
        quotient += value < 0n ? -1n : 1n;
    }
    return quotient * factor;
}
if (ndigits === null) {
    if (!Number.isFinite(value)) {
        throw new RangeError(Number.isNaN(value)
            ? 'cannot convert float NaN to integer'
            : 'cannot convert float infinity to integer');
    }
    const floor = Math.floor(value);
    return value - floor === 0.5
        ? (floor % 2 === 0 ? floor : floor + 1)
        : Math.round(value);
}
if (!Number.isFinite(value)) return value;
if (typeof ndigits === 'bigint') {
    if (ndigits > 324n) return value;
    if (ndigits < -324n) {
        const negative = value < 0 || Object.is(value, -0);
        return negative && preserve_negative_zero ? -0 : 0;
    }
    ndigits = Number(ndigits);
}
if (ndigits > 324) return value;
if (ndigits < -324) {
    const negative = value < 0 || Object.is(value, -0);
    return negative && preserve_negative_zero ? -0 : 0;
}
const view = round_ndigits.view
    ?? (round_ndigits.view = new DataView(new ArrayBuffer(8)));
view.setFloat64(0, value, false);
const high = view.getUint32(0, false);
const low = view.getUint32(4, false);
const negative = (high >>> 31) !== 0;
const encoded_exponent = (high >>> 20) & 0x7ff;
let numerator = (BigInt(high & 0xfffff) << 32n) | BigInt(low);
let exponent;
if (encoded_exponent === 0) {
    exponent = -1074;
} else {
    numerator |= 1n << 52n;
    exponent = encoded_exponent - 1075;
}
let denominator = 1n;
if (exponent >= 0) numerator <<= BigInt(exponent);
else denominator <<= BigInt(-exponent);
if (ndigits >= 0) numerator *= 10n ** BigInt(ndigits);
else denominator *= 10n ** BigInt(-ndigits);
let rounded = numerator / denominator;
const remainder = numerator % denominator;
const doubled = remainder * 2n;
if (doubled > denominator ||
    (doubled === denominator && rounded % 2n === 1n)) rounded += 1n;
let text = rounded.toString();
if (ndigits > 0) {
    if (text.length <= ndigits) {
        text = '0.' + '0'.repeat(ndigits - text.length) + text;
    } else {
        text = text.slice(0, -ndigits) + '.' + text.slice(-ndigits);
    }
} else if (ndigits < 0) {
    text += '0'.repeat(-ndigits);
}
let result = Number(text);
if (negative) result = -result;
if (!preserve_negative_zero && result === 0) return 0;
return result;
"""
)


@js
def number_to_integer(value: object) -> int: ...


number_to_integer.source(
    """\
const number = Math.trunc(Number(value));
if (!Number.isSafeInteger(number)) {
    throw new RangeError('integer result exceeds JavaScript safe integer range');
}
return number === 0 ? 0 : number;
"""
)


@js
def numeric_text(value: str) -> str: ...


numeric_text.source(
    r"""
// Python accepts Unicode decimal digits (including in a base prefix).
// Decimal blocks consist of one or more consecutive runs of ten digits.
let text = value;
if (/[^\x00-\x7f]/.test(text)) {
    text = text.replace(/\p{Nd}/gu, digit => {
        const code = digit.codePointAt(0);
        if (code < 128) return digit;
        let first = code;
        while (/\p{Nd}/u.test(String.fromCodePoint(first - 1))) first--;
        return String((code - first) % 10);
    });
}
const space = /[\t-\r \x85\p{Z}]/u;
let start = 0, end = text.length;
while (start < end && space.test(text[start])) start++;
while (end > start && space.test(text[end - 1])) end--;
return text.slice(start, end);
"""
)


@js
def is_numeric_value(value: object) -> bool: ...


is_numeric_value.source("""\
const type = typeof value;
return type === 'number' || type === 'boolean' || type === 'bigint';
""")


@js
def parse_integer(value: object, base: int | None) -> int:
    if isinstance(value, str):
        return integer_digits(numeric_text(value), value, 10 if base is None else base)
    if base is not None:
        raise TypeError("int() can't convert non-string with explicit base")
    if not is_numeric_value(value):
        raise TypeError("int() argument must be a string or a number")
    return number_to_integer(value)


@js
def integer_digits(text: str, original: str, base: int) -> int: ...


integer_digits.source(
    r"""
const requestedBase = base;
if (!Number.isInteger(base) || (base !== 0 && (base < 2 || base > 36))) {
    throw new RangeError('int() base must be >= 2 and <= 36, or 0');
}
let sign = 1;
if (text[0] === '+' || text[0] === '-') {
    if (text[0] === '-') sign = -1;
    text = text.slice(1);
}
let prefix = 0;
if (/^0[bB]/.test(text)) prefix = 2;
else if (/^0[oO]/.test(text)) prefix = 8;
else if (/^0[xX]/.test(text)) prefix = 16;
if (prefix && (base === 0 || base === prefix)) {
    base = prefix;
    text = text.slice(2);
    if (text[0] === '_') text = text.slice(1);
} else if (base === 0) {
    base = 10;
}
const compact = text.replaceAll('_', '');
const valid = text.length > 0 &&
    !text.startsWith('_') &&
    !text.endsWith('_') &&
    !text.includes('__') &&
    compact.length > 0 &&
    [...compact].every(char => {
        const code = char.codePointAt(0);
        const digit = code >= 48 && code <= 57 ? code - 48 :
            code >= 65 && code <= 90 ? code - 55 :
            code >= 97 && code <= 122 ? code - 87 : -1;
        return digit >= 0 && digit < base;
    });
const leadingZero = requestedBase === 0 &&
    prefix === 0 &&
    compact.length > 1 &&
    compact[0] === '0' &&
    [...compact].some(char => char !== '0');
if (!valid || leadingZero) {
    throw new RangeError(
        `invalid literal for int() with base ${requestedBase}: '${original}'`
    );
}
const number = sign * Number.parseInt(compact, base);
if (!Number.isSafeInteger(number)) {
    throw new RangeError('integer result exceeds JavaScript safe integer range');
}
return number === 0 ? 0 : number;
"""
)


class _int(_object):
    @integer_index_parameters("base")
    @js
    def __init__(self, other: object = 0, base: int = 10): ...

    @__init__.inline(parse_integer=parse_integer)
    def __init__(parse_integer, other="0", base="null", **kwargs):
        return f"{parse_integer}({other},{base})"

    @__init__.analyze
    def __init__(call):
        return call.integer_conversion(number_to_integer)

    @js.inline("{self}")
    def __bool__(self) -> bool: ...

    @js.inline("String({self})")
    def __str__(self) -> str: ...

    @js.inline("String({self})")
    def __repr__(self) -> str: ...

    @preserves_numeric_format
    @js
    def __abs__(self) -> int: ...

    @__abs__.inline
    def __abs__(self, _self_format=None, **kwargs):
        if is_int64_format(_self_format):
            return f"((value)=>value<0n?-value:value)({self})"
        return f"Math.abs({self})"

    @preserves_numeric_format
    @js
    def __round__(self) -> int: ...

    @__round__.inline
    def __round__(self, _self_format=None, **kwargs):
        return self if is_int64_format(_self_format) else f"Math.round({self})"

    @js
    def __invert__(self) -> int: ...

    @__invert__.inline
    def __invert__(self, _self_format=None, **kwargs):
        return f"~{self}" if is_int64_format(_self_format) else f"(-({self})-1)"

    # ast.Compare

    @js.inline(int_op("<"))
    def __lt__(self, other: int) -> bool: ...

    @js.inline(int_op("<="))
    def __le__(self, other: int) -> bool: ...

    @js.inline(int_op(">"))
    def __gt__(self, other: int) -> bool: ...

    @js.inline(int_op(">="))
    def __ge__(self, other: int) -> bool: ...

    @js.inline(int_op("=="))
    def __eq__(self, other: int) -> bool: ...

    @js.inline(int_op("!="))
    def __ne__(self, other: int) -> bool: ...

    # ast.BinOp

    @js.inline(number_add_inline)
    def __add__(self, other: int) -> int: ...
    @js.inline(number_reverse_add_inline)
    def __radd__(self, other: int) -> int: ...

    @js.inline(number_subtract_inline)
    def __sub__(self, other: int) -> int: ...
    @js.inline(number_reverse_subtract_inline)
    def __rsub__(self, other: int) -> int: ...

    @js.inline(number_multiply_inline)
    def __mul__(self, other: int) -> int: ...
    @js.inline(number_reverse_multiply_inline)
    def __rmul__(self, other: int) -> int: ...

    @js.inline(division_op)
    def __truediv__(self, other: int) -> float: ...
    @js.inline(reverse_division_inline)
    def __rtruediv__(self, other: int) -> float: ...

    @js.inline(floor_division_inline)
    def __floordiv__(self, other: int) -> int: ...
    @js.inline(reverse_floor_division_inline)
    def __rfloordiv__(self, other: int) -> int: ...

    @js.inline(modulo_op)
    def __mod__(self, other: int) -> int: ...
    @js.inline(reverse_modulo_inline)
    def __rmod__(self, other: int) -> int: ...

    @js.inline(power_op)
    def __pow__(self, other: int) -> int: ...
    @js.inline(partial(power_op, reverse=True))
    def __rpow__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="|"))
    def __or__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="|", reverse=True))
    def __ror__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="&"))
    def __and__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="&", reverse=True))
    def __rand__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="^"))
    def __xor__(self, other: int) -> int: ...

    @js.inline(partial(bitwise_op, operator="^", reverse=True))
    def __rxor__(self, other: int) -> int: ...

    @js.inline(partial(shift_op, left=True))
    def __lshift__(self, other: int) -> int: ...

    @js.inline(partial(shift_op, left=True, reverse=True))
    def __rlshift__(self, other: int) -> int: ...

    @js.inline(shift_op)
    def __rshift__(self, other: int) -> int: ...

    @js.inline(partial(shift_op, reverse=True))
    def __rrshift__(self, other: int) -> int: ...


class _bool(_int):
    @js
    def __init__(self, arg: object = False): ...

    @__init__.inline
    def __init__(arg="false", _arg_types=(), **kwargs):
        if not _arg_types:
            return "false"
        arg_type = _arg_types[0]
        arg_type_name = type_name(arg_type)
        if arg_type_name in {"list", "str", "tuple"}:
            return f"(({arg}).length!==0)"
        if arg_type_name in {"dict", "set"}:
            return f"(({arg}).size!==0)"
        if arg_type_name == "float":
            return f"(({arg})!==0)"
        if inherits_type(arg_type, "typed_dict"):
            return f"(Object.keys({arg}).length!==0)"
        return f"Boolean({arg})"

    @js.inline("({self}?'True':'False')")
    def __str__(self) -> str: ...

    @js.inline("({self}?'True':'False')")
    def __repr__(self) -> str: ...

    @js.inline("Boolean({self} | {other})")
    def __or__(self, other: bool) -> bool: ...

    @js.inline("Boolean({other} | {self})")
    def __ror__(self, other: bool) -> bool: ...

    @js.inline("Boolean({self} & {other})")
    def __and__(self, other: bool) -> bool: ...

    @js.inline("Boolean({other} & {self})")
    def __rand__(self, other: bool) -> bool: ...

    @js.inline("Boolean({self} ^ {other})")
    def __xor__(self, other: bool) -> bool: ...

    @js.inline("Boolean({other} ^ {self})")
    def __rxor__(self, other: bool) -> bool: ...


@js
def float_digits(text: str, original: str) -> float: ...


float_digits.source(
    r"""
if (/^[+-]?nan$/i.test(text)) return NaN;
if (/^[+-]?inf(?:inity)?$/i.test(text)) return text[0] === '-' ? -Infinity : Infinity;
if (text.includes('_') && !/(?:^|[^\d])_|_(?:[^\d]|$)/.test(text)) {
    text = text.replaceAll('_', '');
}
if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(text)) {
    throw new RangeError("could not convert string to float: '" + original + "'");
}
return Number(text);
"""
)


@js
def parse_float(value: object) -> float:
    if isinstance(value, str):
        return float_digits(numeric_text(value), value)
    if not is_numeric_value(value):
        raise TypeError("float() argument must be a string or a real number")
    return float_value(value)


@js.inline("Number({value})")
def float_value(value: object) -> float: ...


class _float(_object):
    @js
    def __init__(self, other: object = 0): ...

    @__init__.inline
    def __init__(other=None, **kwargs):
        return "0" if other is None else f"Number({other})"

    @__init__.analyze
    def __init__(call):
        return call.float_conversion(parse_float)

    @js.inline("{self} !== 0")
    def __bool__(self) -> bool: ...

    @js.inline(call=float_string)
    def __str__(self) -> str: ...

    @js.inline(call=float_string)
    def __repr__(self) -> str: ...

    @js.inline("Math.abs({self})")
    def __abs__(self) -> float: ...

    @js
    def __round__(self) -> int: ...

    @__round__.inline
    def __round__(self, **kwargs):
        return (
            "((value)=>{if(!Number.isFinite(value))"
            "throw new RangeError(Number.isNaN(value)"
            "?'cannot convert float NaN to integer'"
            ":'cannot convert float infinity to integer');"
            "const floor=Math.floor(value);return value-floor===0.5"
            "?(floor%2===0?floor:floor+1):Math.round(value);})"
            f"({self})"
        )

    @js.inline(number_op("<"))
    def __lt__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_op("<="))
    def __le__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_op(">"))
    def __gt__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_op(">="))
    def __ge__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_op("=="))
    def __eq__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_op("!="))
    def __ne__(self, other: int | float | bool) -> bool: ...

    @js.inline(number_add_inline)
    def __add__(self, other: int | float | bool) -> float: ...

    @js.inline(number_reverse_add_inline)
    def __radd__(self, other: int | float | bool) -> float: ...

    @js.inline(number_subtract_inline)
    def __sub__(self, other: int | float | bool) -> float: ...

    @js.inline(number_reverse_subtract_inline)
    def __rsub__(self, other: int | float | bool) -> float: ...

    @js.inline(number_multiply_inline)
    def __mul__(self, other: int | float | bool) -> float: ...

    @js.inline(number_reverse_multiply_inline)
    def __rmul__(self, other: int | float | bool) -> float: ...

    @js.inline(division_op)
    def __truediv__(self, other: int | float | bool) -> float: ...

    @js.inline(reverse_division_inline)
    def __rtruediv__(self, other: int | float | bool) -> float: ...

    @js.inline(
        float_floor_division_inline,
        float_divmod=float_divmod,
    )
    def __floordiv__(self, other: int | float | bool) -> float: ...

    @__floordiv__.analyze
    def __floordiv__(call):
        return call.reject_portable_float_operation("//")

    @js.inline(
        reverse_float_floor_division_inline,
        float_divmod=float_divmod,
    )
    def __rfloordiv__(self, other: int | float | bool) -> float: ...

    @__rfloordiv__.analyze
    def __rfloordiv__(call):
        return call.reject_portable_float_operation("//")

    @js.inline(
        float_modulo_inline,
        float_divmod=float_divmod,
    )
    def __mod__(self, other: int | float | bool) -> float: ...

    @__mod__.analyze
    def __mod__(call):
        return call.reject_portable_float_operation("%")

    @js.inline(
        reverse_float_modulo_inline,
        float_divmod=float_divmod,
    )
    def __rmod__(self, other: int | float | bool) -> float: ...

    @__rmod__.analyze
    def __rmod__(call):
        return call.reject_portable_float_operation("%")


@js.dispatch("__str__")
class _str(_object):
    @js.inline("''")
    def __init__(self, other: object = ""): ...

    @js.inline("{self}")
    def __bool__(self) -> bool: ...

    @js.inline("{self}")
    def __str__(self) -> str: ...

    @runtime_repr(repr_value)
    def __repr__(self) -> str: ...

    @js.inline(
        "{compare_strings}({self},{other}) < 0",
        compare_strings=compare_strings,
    )
    def __lt__(self, other: str) -> bool: ...

    @js.inline(
        "{compare_strings}({self},{other}) <= 0",
        compare_strings=compare_strings,
    )
    def __le__(self, other: str) -> bool: ...

    @js.inline(
        "{compare_strings}({self},{other}) > 0",
        compare_strings=compare_strings,
    )
    def __gt__(self, other: str) -> bool: ...

    @js.inline(
        "{compare_strings}({self},{other}) >= 0",
        compare_strings=compare_strings,
    )
    def __ge__(self, other: str) -> bool: ...

    @js.inline("[...{self}].length")
    def __len__(self) -> int: ...

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[str]: ...

    @js.inline("{self} + {other}")
    def __add__(self, other: str) -> str: ...

    @integer_index_parameters("times")
    @js.inline(string_repeat)
    def __mul__(self, times: int) -> str: ...

    @integer_index_parameters("times")
    @js.inline(string_repeat)
    def __rmul__(self, times: int) -> str: ...

    @js
    def strip(self, chars: str | None = None) -> str: ...

    @strip.inline(strip_string=strip_string)
    def strip(self, strip_string, chars="null", **kwargs):
        return f"{strip_string}({self},{chars},true,true)"

    @js
    def lstrip(self, chars: str | None = None) -> str: ...

    @lstrip.inline(strip_string=strip_string)
    def lstrip(self, strip_string, chars="null", **kwargs):
        return f"{strip_string}({self},{chars},true,false)"

    @js
    def rstrip(self, chars: str | None = None) -> str: ...

    @rstrip.inline(strip_string=strip_string)
    def rstrip(self, strip_string, chars="null", **kwargs):
        return f"{strip_string}({self},{chars},false,true)"

    @js.inline("{self}.toLowerCase()")
    def lower(self) -> str: ...

    @js.inline("{self}.toUpperCase()")
    def upper(self) -> str: ...

    @js.inline(
        "((value)=>value.length?"
        "value.charAt(0).toUpperCase()+value.slice(1).toLowerCase():value)({self})"
    )
    def capitalize(self) -> str: ...

    @js.inline(call=title_string)
    def title(self) -> str: ...

    @integer_index_parameters("width")
    @js.inline("{justify}({self},{width},'0','zero')", justify=justify_string)
    def zfill(self, width: int, /) -> str: ...

    @integer_index_parameters("width")
    @js.inline(
        justify_inline,
        justify_string=justify_string,
    )
    def ljust(self, width: int, fillchar: str = " ", /) -> str: ...

    @integer_index_parameters("width")
    @js.inline(
        partial(justify_inline, mode="right"),
        justify_string=justify_string,
    )
    def rjust(self, width: int, fillchar: str = " ", /) -> str: ...

    @integer_index_parameters("width")
    @js.inline(
        partial(justify_inline, mode="center"),
        justify_string=justify_string,
    )
    def center(self, width: int, fillchar: str = " ", /) -> str: ...

    @integer_index_parameters("start", "end")
    @js.inline(affix_inline)
    def startswith(
        self,
        prefix: str | tuple[str, ...],
        start: int = 0,
        end: int | None = None,
        /,
    ) -> bool: ...

    @integer_index_parameters("start", "end")
    @js.inline(affix_inline)
    def endswith(
        self,
        suffix: str | tuple[str, ...],
        start: int = 0,
        end: int | None = None,
        /,
    ) -> bool: ...

    @js.inline(r"/^\p{{L}}+$/u.test({self})")
    def isalpha(self) -> bool: ...

    @js.inline(r"/^[\p{{L}}\p{{N}}]+$/u.test({self})")
    def isalnum(self) -> bool: ...

    @js.inline(r"/^[\x00-\x7f]*$/.test({self})")
    def isascii(self) -> bool: ...

    @js.inline(
        r"/^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680"
        r"\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/u.test({self})"
    )
    def isspace(self) -> bool: ...

    @js.inline(
        "((value,prefix)=>value.startsWith(prefix)?"
        "value.slice(prefix.length):value)({self},{prefix})"
    )
    def removeprefix(self, prefix: str) -> str: ...

    @js.inline(
        "((value,suffix)=>suffix.length&&value.endsWith(suffix)?"
        "value.slice(0,-suffix.length):value)({self},{suffix})"
    )
    def removesuffix(self, suffix: str) -> str: ...

    @integer_index_parameters("count")
    @js.inline(call=replace_string)
    def replace(self, old: str, new: str, count: int = -1) -> str: ...

    @integer_index_parameters("maxsplit")
    @js.inline(call=split_string)
    def split(self, sep: str | None = None, maxsplit: int = -1) -> list[str]: ...

    @integer_index_parameters("maxsplit")
    @js
    def rsplit(self, sep: str | None = None, maxsplit: int = -1) -> list[str]: ...

    @rsplit.inline(split_string=split_string)
    def rsplit(self, split_string, sep="null", maxsplit="-1", **kwargs):
        return (
            f"{split_string}({self},{{separator:{sep},maxsplit:{maxsplit},reverse:true}})"
        )

    @js
    def splitlines(self, /, keepends: bool = False) -> list[str]: ...

    @splitlines.inline(split_lines=split_lines)
    def splitlines(self, split_lines, keepends="false", **kwargs):
        return f"{split_lines}({self},{keepends})"

    @integer_index_parameters("start", "end")
    @js.inline(
        partial(search_inline, mode="count"),
        search_string=search_string,
    )
    def count(
        self,
        sub: str,
        start: int = 0,
        end: int | None = None,
        /,
    ) -> int: ...

    @integer_index_parameters("start", "end")
    @js.inline(search_inline, search_string=search_string)
    def find(
        self,
        sub: str,
        start: int = 0,
        end: int | None = None,
        /,
    ) -> int: ...

    @integer_index_parameters("start", "end")
    @js.inline(
        partial(search_inline, mode="reverse"),
        search_string=search_string,
    )
    def rfind(
        self,
        sub: str,
        start: int = 0,
        end: int | None = None,
        /,
    ) -> int: ...

    @integer_index_parameters("start", "end")
    @js.inline(
        partial(search_inline, raising=True),
        search_string=search_string,
    )
    def index(
        self,
        sub: str,
        start: int = 0,
        end: int | None = None,
        /,
    ) -> int: ...

    @integer_index_parameters("start", "end")
    @js.inline(
        partial(search_inline, mode="reverse", raising=True),
        search_string=search_string,
    )
    def rindex(
        self,
        sub: str,
        start: int = 0,
        end: int | None = None,
        /,
    ) -> int: ...

    @js.inline(
        "{partition_string}({self},{sep},false)",
        partition_string=partition_string,
    )
    def partition(self, sep: str, /) -> tuple[str, str, str]: ...

    @js.inline(
        "{partition_string}({self},{sep},true)",
        partition_string=partition_string,
    )
    def rpartition(self, sep: str, /) -> tuple[str, str, str]: ...

    @js
    def join(self, values: Iterable[str]) -> str: ...

    @join.inline
    def join(self, values, _arg_types, **kwargs):
        source = iterable_source(values, _arg_types[0])
        if type_name(_arg_types[0]) in {"list", "tuple"}:
            return f"{source}.join({self})"
        return f"Array.from({source}).join({self})"

    @js.inline("{self}.includes({item})")
    def __contains__(self, item: str) -> bool: ...

    @integer_index_parameters("idx")
    @js.inline(call=get_string_item)
    def __getitem__(self, idx: int) -> str: ...

    @integer_index_parameters("start", "stop", "step")
    @js.inline(slice_string_value, slice=slice_string)
    def __slice__(
        self,
        start: int | None = None,
        stop: int | None = None,
        step: int | None = None,
    ) -> str: ...


class _list[V](_object):
    @js
    def __init__(self, values: Iterable[V] | None = None, /): ...

    @__init__.inline
    def __init__(values=None, _arg_strs=(), _arg_types=(), **kwargs):
        if not _arg_strs:
            return "[]"
        return f"Array.from({iterable_source(values, _arg_types[0])})"

    @js.inline("{self}.length")
    def __len__(self) -> int: ...

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[V]: ...

    @js.inline("({self}.push({item}), null)")
    def append(self, item: V) -> None: ...

    @js
    def extend(self, item: Iterable[V]) -> None: ...

    @extend.inline
    def extend(self, item, _arg_types, **kwargs):
        source = iterable_source(item, _arg_types[0])
        return f"({self}.push(...{source}), null)"

    @integer_index_parameters("index")
    @js.inline("({self}.splice({index}, 0, {item}), null)")
    def insert(self, index: int, item: V, /) -> None: ...

    @js.inline(call=remove_list_item)
    @js.runtime_dunders("__eq__", item_of="self")
    def remove(self, item: V, /) -> None: ...

    @remove.analyze
    def remove(call):
        return call.compare_collection_item()

    @integer_index_parameters("start", "stop")
    @js.inline(call=sequence_index)
    @js.runtime_dunders("__eq__", item_of="self")
    def index(
        self,
        item: V,
        start: int = 0,
        stop: int | None = None,
        /,
    ) -> int: ...

    @index.analyze
    def index(call):
        return call.compare_collection_item()

    @js.inline(call=count_equal_sequence_items)
    @js.runtime_dunders("__eq__", item_of="self")
    def count(self, item: object, /) -> int: ...

    @count.analyze
    def count(call):
        return call.compare_collection_item()

    @integer_index_parameters("index")
    @js.inline(call=pop_list_item)
    def pop(self, index: int = -1, /) -> V: ...

    @pop.analyze
    def pop(call):
        return call.collection_item()

    @js.inline("({self}.length = 0, null)")
    def clear(self) -> None: ...

    @js.inline("({self}.reverse(), null)")
    def reverse(self) -> None: ...

    @js.inline("[...{self}]")
    def copy(self) -> list[V]: ...

    @copy.analyze
    def copy(call):
        return call.collection_copy()

    @js
    def sort[K](
        self,
        *,
        key: Callable[[V], K] | None = None,
        reverse: bool = False,
    ) -> None: ...

    @sort.analyze
    def sort(call):
        return call.sortable(method=True)

    @sort.inline(sort_values=sort_values)
    def sort(self, sort_values, _keyword_strs, **kwargs):
        key = _keyword_strs.get("key", "null")
        reverse = _keyword_strs.get("reverse", "false")
        return f"({sort_values}({self},{key},{reverse}), null)"

    @js.inline("{self}.length")
    def __bool__(self) -> bool: ...

    @runtime_repr(repr_value)
    def __str__(self) -> str: ...

    @runtime_repr(repr_value)
    def __repr__(self) -> str: ...

    @js.inline(
        partial(sequence_equality, sequence_type="list"),
        equal_value=equal_value,
    )
    def __eq__(self, other: object, /) -> bool: ...

    @__eq__.analyze
    def __eq__(call):
        return call.compare_collection()

    @js.inline(
        partial(sequence_equality, sequence_type="list", negate=True),
        equal_value=equal_value,
    )
    def __ne__(self, other: object, /) -> bool: ...

    @__ne__.analyze
    def __ne__(call):
        return call.compare_collection()

    @js
    def __add__(self, other: list[V]) -> list[V]: ...
    @__add__.inline
    def __add__(self, other, _arg_types, **kwargs):
        if type_name(_arg_types[0]) == "list":
            return f"{self}.concat({other})"
        return NotImplemented

    @integer_index_parameters("times")
    @js.inline(sequence_repeat)
    def __mul__(self, times: int, /) -> Self: ...

    @__mul__.analyze
    def __mul__(call):
        return call.sequence_repeat()

    @integer_index_parameters("times")
    @js.inline(sequence_repeat)
    def __rmul__(self, times: int, /) -> Self: ...

    @__rmul__.analyze
    def __rmul__(call):
        return call.sequence_repeat()

    @integer_index_parameters("idx")
    @js.inline(call=get_list_item)
    def __getitem__(self, idx: int) -> V: ...

    @integer_index_parameters("start", "stop", "step")
    @js.inline(slice_value, slice=slice_list)
    def __slice__(
        self,
        start: int | None = None,
        stop: int | None = None,
        step: int | None = None,
    ) -> list[V]: ...

    @integer_index_parameters("idx")
    @js.inline(call=set_list_item)
    def __setitem__(self, idx: int, value: V) -> None: ...

    @integer_index_parameters("start", "stop", "step")
    @js.inline(call=set_list_slice)
    def __setslice__(
        self,
        values: list[V],
        start: int | None = None,
        stop: int | None = None,
        step: int | None = None,
    ) -> None: ...

    @integer_index_parameters("idx")
    @js.inline(call=delete_list_item)
    def __delitem__(self, idx: int) -> None: ...

    @integer_index_parameters("start", "stop", "step")
    @js.inline(call=delete_list_slice)
    def __delslice__(
        self,
        start: int | None = None,
        stop: int | None = None,
        step: int | None = None,
    ) -> None: ...

    @js.inline(call=contains_equal_sequence_item)
    @js.runtime_dunders("__eq__", item_of="self")
    def __contains__(self, item: V, /) -> bool: ...

    @__contains__.analyze
    def __contains__(call):
        return call.compare_collection_item()


class _dict[K, V](_object):
    @js
    def __init__(
        self,
        values: Iterable[tuple[K, V]] | None = None,
        /,
        **fields: V,
    ): ...

    @__init__.inline
    def __init__(
        values=None,
        _arg_strs=(),
        _arg_types=(),
        _keyword_strs=(),
        **kwargs,
    ):
        entries = [f"[{key!r}, {value}]" for key, value in _keyword_strs.items()]
        if not _arg_strs:
            return f"new Map([{', '.join(entries)}])" if entries else "new Map()"
        value_type = _arg_types[0]
        if inherits_type(value_type, "typed_dict"):
            source = f"Object.entries({values})"
        else:
            source = values
        if entries:
            return f"new Map([...{source}, {', '.join(entries)}])"
        return f"new Map({source})"

    @js.inline("{self}.size")
    def __len__(self) -> int: ...

    @js.inline("{self}.keys()")
    def __iter__(self) -> Iterator[K]: ...

    @js
    def keys(self) -> Iterable[K]: ...

    @keys.analyze
    def keys(call):
        return call.mapping_view(0)

    @js
    def values(self) -> Iterable[V]: ...

    @values.analyze
    def values(call):
        return call.mapping_view(1)

    @js.inline("{self}.entries()")
    def items(self) -> Iterable[tuple[K, V]]: ...

    @items.analyze
    def items(call):
        return call.mapping_view(0, 1)

    @js.inline("{self}.size")
    def __bool__(self) -> bool: ...

    @runtime_repr(repr_value)
    def __str__(self) -> str: ...

    @runtime_repr(repr_value)
    def __repr__(self) -> str: ...

    @js.inline(call=equal_value)
    def __eq__(self, other: object, /) -> bool: ...

    @__eq__.analyze
    def __eq__(call):
        return call.compare_collection()

    @js.inline(call=not_equal_value)
    def __ne__(self, other: object, /) -> bool: ...

    @__ne__.analyze
    def __ne__(call):
        return call.compare_collection()

    @js.inline(call=get_dict_item)
    def __getitem__(self, key: K, /) -> V: ...

    @overload
    def get(self, key: K, /) -> V | None: ...

    @overload
    def get[D](self, key: K, default: V | D, /) -> V | D: ...

    @js
    def get(self, key: K, default: object = None, /) -> V | object: ...

    @get.inline
    def get(self, key, default="null", **kwargs):
        return (
            "((mapping,key,fallback)=>mapping.has(key)"
            f"?mapping.get(key):fallback)({self},{key},{default})"
        )

    @get.analyze
    def get(call):
        return call.mapping_value()

    @overload
    def setdefault(self, key: K, /) -> V | None: ...

    @overload
    def setdefault[D](self, key: K, default: V | D, /) -> V | D: ...

    @js
    def setdefault(self, key: K, default: object = None, /) -> V | object: ...

    @setdefault.inline
    def setdefault(self, key, default="null", **kwargs):
        return (
            "((mapping,key,value)=>{if(!mapping.has(key))"
            "mapping.set(key,value);return mapping.get(key);})"
            f"({self},{key},{default})"
        )

    @setdefault.analyze
    def setdefault(call):
        return call.mapping_value()

    @overload
    def pop(self, key: K, /) -> V: ...

    @overload
    def pop[D](self, key: K, default: V | D, /) -> V | D: ...

    @js
    def pop(self, key: K, default: object = None, /) -> V | object: ...

    @pop.inline(pop_dict_item=pop_dict_item)
    def pop(self, key, _arg_strs, pop_dict_item, **kwargs):
        if _arg_strs[1:]:
            return f"{pop_dict_item}({self},{key},true,{_arg_strs[1]})"
        return f"{pop_dict_item}({self},{key},false,null)"

    @pop.analyze
    def pop(call):
        return call.mapping_value()

    @js.inline(call=pop_dict_pair)
    def popitem(self) -> tuple[K, V]: ...

    @js.inline("({self}.clear(), null)")
    def clear(self) -> None: ...

    @js.inline("new Map({self})")
    def copy(self) -> dict[K, V]: ...

    @copy.analyze
    def copy(call):
        return call.collection_copy()

    @overload
    def update(self, /, **fields: V) -> None: ...

    @overload
    def update(
        self,
        values: dict[K, V] | Iterable[tuple[K, V]],
        /,
        **fields: V,
    ) -> None: ...

    @js
    def update(
        self,
        values: object = None,
        /,
        **fields: V,
    ) -> None: ...

    @update.inline(update_dict=update_dict)
    def update(self, update_dict, _arg_strs, _keyword_strs, **kwargs):
        operations = []
        if _arg_strs:
            operations.append(f"{update_dict}({self},{_arg_strs[0]})")
        operations.extend(
            f"{self}.set({key!r},{value})" for key, value in _keyword_strs.items()
        )
        return "(" + ",".join((*operations, "null")) + ")"

    @js.inline("({self}.set({key}, {value}), null)")
    def __setitem__(self, key: K, value: V, /) -> None: ...

    @js.inline(call=delete_dict_item)
    def __delitem__(self, key: K, /) -> None: ...

    @__delitem__.analyze
    def __delitem__(call):
        return call.mapping_key()

    @js.inline("{self}.has({key})")
    def __contains__(self, key: K, /) -> bool: ...

    @__contains__.analyze
    def __contains__(call):
        return call.mapping_key()


class _set[V](_object):
    @js
    def __init__(self, values: Iterable[V] | None = None, /): ...

    @__init__.inline
    def __init__(values=None, _arg_strs=(), _arg_types=(), **kwargs):
        if not _arg_strs:
            return "new Set()"
        return f"new Set({iterable_source(values, _arg_types[0])})"

    @js.inline("{self}.size")
    def __len__(self) -> int: ...

    @js.inline("{self}[Symbol.iterator]()")
    def __iter__(self) -> Iterator[V]: ...

    @js.inline("{self}.size")
    def __bool__(self) -> bool: ...

    @runtime_repr(repr_value)
    def __str__(self) -> str: ...

    @runtime_repr(repr_value)
    def __repr__(self) -> str: ...

    @js.inline("{self}.has({item})")
    def __contains__(self, item: V, /) -> bool: ...

    @__contains__.analyze
    def __contains__(call):
        return call.compare_collection_item()

    @js.inline("({self}.add({item}), null)")
    def add(self, item: V) -> None: ...

    @js.inline("({self}.delete({item}), null)")
    def discard(self, item: V, /) -> None: ...

    @discard.analyze
    def discard(call):
        return call.compare_collection_item()

    @js.inline(call=remove_set_item)
    def remove(self, item: V, /) -> None: ...

    @remove.analyze
    def remove(call):
        return call.compare_collection_item()

    @js.inline(call=pop_set_item)
    def pop(self) -> V: ...

    @pop.analyze
    def pop(call):
        return call.collection_item()

    @js.inline("({self}.clear(), null)")
    def clear(self) -> None: ...

    @js.inline("new Set({self})")
    def copy(self) -> set[V]: ...

    @copy.analyze
    def copy(call):
        return call.collection_copy()

    @js.inline(call=update_set)
    def update(self, *iterables: Iterable[V]) -> None: ...

    @js.inline(call=union_set)
    def union(self, *iterables: Iterable[V]) -> set[V]: ...

    @js.inline(call=intersection_set)
    def intersection(self, *iterables: Iterable[V]) -> set[V]: ...

    @js.inline(call=difference_set)
    def difference(self, *iterables: Iterable[V]) -> set[V]: ...

    @js.inline(call=intersection_update_set)
    def intersection_update(self, *iterables: Iterable[V]) -> None: ...

    @js.inline(call=difference_update_set)
    def difference_update(self, *iterables: Iterable[V]) -> None: ...

    @js.inline(call=symmetric_difference_set)
    def symmetric_difference(self, other: Iterable[V]) -> set[V]: ...

    @js.inline(call=symmetric_difference_update_set)
    def symmetric_difference_update(self, other: Iterable[V]) -> None: ...

    @js.inline(call=disjoint_set)
    def isdisjoint(self, other: Iterable[V], /) -> bool: ...

    @isdisjoint.analyze
    def isdisjoint(call):
        return call.compare_collection_iterable()

    @js.inline(call=subset_set)
    def issubset(self, other: Iterable[V], /) -> bool: ...

    @issubset.analyze
    def issubset(call):
        return call.compare_collection_iterable()

    @js.inline(call=superset_set)
    def issuperset(self, other: Iterable[V], /) -> bool: ...

    @issuperset.analyze
    def issuperset(call):
        return call.compare_collection_iterable()

    @js.inline(
        "{other} instanceof Set && {equal_value}({self}, {other})",
        equal_value=equal_value,
    )
    def __eq__(self, other: set[V], /) -> bool: ...

    @__eq__.analyze
    def __eq__(call):
        return call.compare_collection()

    @js.inline(
        "!({other} instanceof Set && {equal_value}({self}, {other}))",
        equal_value=equal_value,
    )
    def __ne__(self, other: set[V], /) -> bool: ...

    @__ne__.analyze
    def __ne__(call):
        return call.compare_collection()

    @js.inline(call=subset_set)
    def __le__(self, other: set[V], /) -> bool: ...

    @__le__.analyze
    def __le__(call):
        return call.compare_collection()

    @js.inline(
        "{subset_set}({self}, {other}) && {self}.size < {other}.size",
        subset_set=subset_set,
    )
    def __lt__(self, other: set[V], /) -> bool: ...

    @__lt__.analyze
    def __lt__(call):
        return call.compare_collection()

    @js.inline(
        "{subset_set}({other}, {self})",
        subset_set=subset_set,
    )
    def __ge__(self, other: set[V], /) -> bool: ...

    @__ge__.analyze
    def __ge__(call):
        return call.compare_collection()

    @js.inline(
        "{subset_set}({other}, {self}) && {other}.size < {self}.size",
        subset_set=subset_set,
    )
    def __gt__(self, other: set[V], /) -> bool: ...

    @__gt__.analyze
    def __gt__(call):
        return call.compare_collection()

    @js.inline(
        "{union_set}({self}, {other})",
        union_set=union_set,
    )
    def __or__(self, other: set[V]) -> set[V]: ...

    @js.inline(
        "{intersection_set}({self}, {other})",
        intersection_set=intersection_set,
    )
    def __and__(self, other: set[V]) -> set[V]: ...

    @js.inline(
        "{difference_set}({self}, {other})",
        difference_set=difference_set,
    )
    def __sub__(self, other: set[V]) -> set[V]: ...

    @js.inline(call=symmetric_difference_set)
    def __xor__(self, other: set[V]) -> set[V]: ...


class _typed_dict(_object):
    @js
    def __init__(self, values: object | None = None, **fields: object): ...

    @__init__.inline
    def __init__(_arg_strs, _arg_types, _keyword_strs, **kwargs):
        if _arg_strs[1:]:
            raise TypeError("TypedDict accepts at most one positional mapping")
        entries = []
        if _arg_strs:
            value = _arg_strs[0]
            arg_type = _arg_types[0]
            arg_type_name = type_name(arg_type)
            if arg_type_name == "dict":
                value = f"Object.fromEntries({value})"
            elif not inherits_type(arg_type, "typed_dict"):
                value = f"({value} instanceof Map?Object.fromEntries({value}):{value})"
            entries.append(f"...{value}")
        entries.extend(f"{key}: {value}" for key, value in _keyword_strs.items())
        return "({" + ", ".join(entries) + "})"

    @js.inline("{self}[{key}]")
    def __getitem__(self, key: str) -> object: ...

    @js.inline("({self}[{key}] = {value}, null)")
    def __setitem__(self, key: str, value: object) -> None: ...

    @js
    def get(self, key: str, default: object = None) -> object: ...

    @get.analyze
    def get(call):
        return call.typed_dict_get()

    @get.inline
    def get(self, key, default="null", **kwargs):
        return (
            "((mapping,key,fallback)=>Object.hasOwn(mapping,key)"
            f"?mapping[key]:fallback)({self},{key},{default})"
        )

    @js.inline("Object.keys({self})")
    def keys(self) -> Iterable[str]: ...

    @js.inline("Object.values({self})")
    def values(self) -> Iterable[object]: ...

    @js.inline("Object.entries({self})")
    def items(self) -> Iterable[tuple[str, object]]: ...

    @js.inline("Object.keys({self}).length")
    def __len__(self) -> int: ...

    @js.inline("Object.keys({self}).length > 0")
    def __bool__(self) -> bool: ...

    @js.inline("Object.hasOwn({self}, {key})")
    def __contains__(self, key: str) -> bool: ...


@js.dispatch("__len__")
def _len(value: object) -> int: ...


_len.value.source(
    """\
if (typeof value === 'string') return Array.from(value).length;
if (Array.isArray(value)) return value.length;
if (value instanceof Map || value instanceof Set) return value.size;
if (value !== null && typeof value === 'object') {
    if (Object.getPrototypeOf(value) === Object.prototype) {
        return Object.keys(value).length;
    }
    if (typeof value.__len__ === 'function') return value.__len__();
    if (typeof value.length === 'number') return value.length;
}
throw new TypeError(`object of type '${typeof value}' has no len()`);
"""
)


@preserves_numeric_format
@js.dispatch("__abs__")
def _abs(value: int | float | bool) -> int | float: ...


_abs.value.source(
    """\
if (value !== null && typeof value === 'object' &&
    typeof value.__abs__ === 'function') return value.__abs__();
return Math.abs(value);
"""
)


@integer_index_parameters("start", "stop", "step")
@js
def _range(start: int, stop: int | None = None, step: int = 1) -> Iterable[int]: ...


@_range.inline
def _range(_arg_strs, **kwargs):
    if not _arg_strs[1:]:
        start, stop, step = "0", _arg_strs[0], "1"
    elif not _arg_strs[2:]:
        start, stop, step = _arg_strs[0], _arg_strs[1], "1"
    else:
        start, stop, step = _arg_strs
    generated = (
        "(function*(start,stop,step){for(let i=start;"
        "step>0?i<stop:i>stop;i+=step)yield i})"
        f"({start},{stop},{step})"
    )
    try:
        known_step = int(step)
    except ValueError:
        known_step = None
    if known_step is not None and known_step != 0:
        return generated
    return (
        "((start,stop,step)=>{if(step===0)throw new RangeError("
        "'range() arg 3 must not be zero');return "
        "(function*(){for(let i=start;step>0?i<stop:i>stop;i+=step)"
        f"yield i}})()}})({start},{stop},{step})"
    )


@overload
def _map[T, R](
    function: Callable[[T], R],
    iterable: Iterable[T],
    /,
) -> Iterator[R]: ...


@overload
def _map[T1, T2, R](
    function: Callable[[T1, T2], R],
    first: Iterable[T1],
    second: Iterable[T2],
    /,
) -> Iterator[R]: ...


@overload
def _map[T1, T2, T3, R](
    function: Callable[[T1, T2, T3], R],
    first: Iterable[T1],
    second: Iterable[T2],
    third: Iterable[T3],
    /,
) -> Iterator[R]: ...


@overload
def _map[T1, T2, T3, T4, R](
    function: Callable[[T1, T2, T3, T4], R],
    first: Iterable[T1],
    second: Iterable[T2],
    third: Iterable[T3],
    fourth: Iterable[T4],
    /,
) -> Iterator[R]: ...


@overload
def _map[T1, T2, T3, T4, T5, R](
    function: Callable[[T1, T2, T3, T4, T5], R],
    first: Iterable[T1],
    second: Iterable[T2],
    third: Iterable[T3],
    fourth: Iterable[T4],
    fifth: Iterable[T5],
    /,
) -> Iterator[R]: ...


@js
def _map(
    function: Callable[..., object],
    *iterables: Iterable[object],
) -> Iterator[object]: ...


@_map.analyze
def _map(call):
    return call.mapped(max_iterables=5)


@_map.inline
def _map(function, _arg_strs, _arg_types, **kwargs):
    if len(_arg_strs) == 2:
        values = iterable_source(_arg_strs[1], _arg_types[1])
        return (
            "(function*($function,values){for(const value of values)"
            f"yield $function(value)}})({function},{values})"
        )
    iterables = ",".join(
        iterable_source(value, value_type)
        for value, value_type in zip(
            _arg_strs[1:],
            _arg_types[1:],
            strict=True,
        )
    )
    return (
        "(function*($function,iterables){const iterators=iterables.map("
        "value=>value[Symbol.iterator]());while(true){const values=[];"
        "for(const iterator of iterators){const result=iterator.next();"
        "if(result.done)return;values.push(result.value);}yield "
        "$function(...values);}})"
        f"({function},[{iterables}])"
    )


@js.runtime_dunders("__bool__", "__len__", item_of=1)
@js
def _filter[T](
    function: Callable[[T], bool] | None,
    iterable: Iterable[T],
    /,
) -> Iterator[T]: ...


@_filter.analyze
def _filter(call):
    return call.preserving_iterator("filter()", 1)


@_filter.inline(truthy=truthy)
def _filter(function, iterable, truthy, _arg_types, **kwargs):
    values = iterable_source(iterable, _arg_types[1])
    return (
        "(function*($function,values){for(const value of values)if("
        f"$function===null?{truthy}(value):$function(value))yield value;}})"
        f"({function},{values})"
    )


@integer_index_parameters("start")
@js
def _enumerate[T](
    values: Iterable[T],
    start: int = 0,
) -> Iterator[tuple[int, T]]: ...


@_enumerate.analyze
def _enumerate(call):
    return call.enumerated()


@_enumerate.inline
def _enumerate(values, _arg_types, start="0", **kwargs):
    return (
        "(function*(values,start){let index=start;for(const value of values)"
        f"yield [index++,value]}})({iterable_source(values, _arg_types[0])},{start})"
    )


@js
def _zip(
    *iterables: Iterable[object],
    strict: bool = False,
) -> Iterator[tuple[object]]: ...


@_zip.analyze
def _zip(call):
    return call.zipped()


@_zip.inline
def _zip(_arg_strs, _arg_types, _keyword_strs, **kwargs):
    iterables = ", ".join(
        iterable_source(value, value_type)
        for value, value_type in zip(_arg_strs, _arg_types, strict=True)
    )
    strict = _keyword_strs.get("strict", "false")
    if strict != "false":
        return (
            "(function*(iterables,strict){const iterators=iterables.map("
            "value=>value[Symbol.iterator]());while(iterators.length){"
            "const values=[];const first=iterators[0].next();"
            "if(first.done){if(!strict)return;for(let index=1;"
            "index<iterators.length;index++){if(!iterators[index].next().done){"
            "const previous=index===1?'argument 1':`arguments 1-${index}`;"
            "throw new RangeError(`zip() argument ${index+1} is longer than "
            "${previous}`);}}return;}values.push(first.value);"
            "for(let index=1;index<iterators.length;index++){"
            "const result=iterators[index].next();if(result.done){if(!strict)"
            "return;const previous=index===1?'argument 1':"
            "`arguments 1-${index}`;throw new RangeError(`zip() argument "
            "${index+1} is shorter than ${previous}`);}"
            "values.push(result.value);}yield values;}})(["
            f"{iterables}],{strict})"
        )
    return (
        "(function*(iterables){const iterators=iterables.map("
        "value=>value[Symbol.iterator]());while(iterators.length){"
        "const values=iterators.map(iterator=>iterator.next());"
        "if(values.some(value=>value.done))return;"
        "yield values.map(value=>value.value)}})(["
        f"{iterables}])"
    )


@js
def _iter[T](values: Iterable[T]) -> Iterator[T]: ...


@_iter.analyze
def _iter(call):
    return call.preserving_iterator("iter()", 0)


@_iter.inline
def _iter(values, _arg_types, **kwargs):
    return f"{iterable_source(values, _arg_types[0])}[Symbol.iterator]()"


@overload
def _next[T](iterator: Iterator[T]) -> T: ...


@overload
def _next[T, D](iterator: Iterator[T], default: D) -> T | D: ...


@js
def _next(iterator: Iterator[object], default: object = None) -> object: ...


@_next.analyze
def _next(call):
    return call.iterator_item()


@_next.inline(raise_stop_iteration=raise_stop_iteration)
def _next(iterator, raise_stop_iteration, _arg_strs, **kwargs):
    if _arg_strs[1:]:
        fallback = _arg_strs[1]
        exhausted = f"return {fallback};"
    else:
        exhausted = f"return {raise_stop_iteration}();"
    return (
        "((result)=>{if(result.done){"
        f"{exhausted}}}return result.value;}})({iterator}.next())"
    )


@overload
def _sum(values: Iterable[int], start: int = 0) -> int: ...


@overload
def _sum(
    values: Iterable[int | float],
    start: int | float = 0,
) -> float: ...


@js
def _sum(
    values: Iterable[int | float],
    start: int | float = 0,
) -> int | float: ...


@_sum.inline
def _sum(
    values,
    _arg_types,
    _arg_item_representations,
    _arg_item_formats,
    _result_format=None,
    start="0",
    **kwargs,
):
    value_type = _arg_types[0]
    value = "value"
    item_representation = _arg_item_representations[0]
    if (
        _result_format is None
        and (
            representation_uses_int64(item_representation)
            or formats_use_int64(_arg_item_formats[0])
        )
    ):
        value = "Number(value)"
    addition = numeric_addition_expression("total", value, _result_format)
    if type_name(value_type) in {"list", "tuple"}:
        return f"({values}).reduce((total,value)=>{addition},{start})"
    return (
        "((values,total)=>{for(const value of values)total="
        f"{addition};return total;}})"
        f"({iterable_source(values, value_type)},{start})"
    )


@_sum.analyze
def _sum(call):
    return call.represented_sum()


def abstract_iterable(value_type):
    return any(type_name(member) == "Iterable" and member.container.scope.is_builtins
               for member in getattr(value_type, "types", (value_type,)))


def dynamic_iterable_source(value, *, allow_none=False):
    # Optional host arguments may accept None without actually iterating it.
    absent = "value==null?value:" if allow_none else ""
    return (
        f"((value)=>{absent}value instanceof Map?value.keys():"
        "Object.getPrototypeOf(value)===Object.prototype?"
        f"Object.keys(value):value)({value})"
    )


def iterable_source(value, value_type, *, allow_none=False):
    value_types = getattr(value_type, "types", (value_type,))
    mappings = [type_name(type_) == "dict" and type_.container.scope.is_builtins for type_ in value_types]
    typed_mappings = [inherits_type(type_, "typed_dict") for type_ in value_types]
    if all(mappings):
        return f"{value}.keys()"
    if all(typed_mappings):
        return f"Object.keys({value})"
    if any(mappings) or any(typed_mappings) or abstract_iterable(value_type):
        return dynamic_iterable_source(value, allow_none=allow_none)
    # Native Web APIs normally expose Symbol.iterator themselves. An inline
    # __iter__ may instead adapt a non-iterable native object, as DOMStringMap
    # does, so iterable consumers must use that colocated lowering.
    py_cls = getattr(value_type, "py_cls", None)
    implementation = js_metadata(py_cls, "implementation") if py_cls is not None else None
    if (
        len(value_types) == 1
        and implementation is not None
        and implementation.kind == "native"
    ):
        try:
            iterator = value_type.find("__iter__")
        except builtins.NameError:
            pass
        else:
            if iterator.inline_decorator is not None:
                return iterator.rewrite_call([], [], [], self_=value)
    return value


def truth_test_inline(values, truthy, stop_on_truthy, _arg_types, **kwargs):
    comparison = "===" if stop_on_truthy else "!=="
    result = str(stop_on_truthy).lower()
    fallback = str(not stop_on_truthy).lower()
    return (
        "((values)=>{for(const value of values){"
        f"if({truthy}(value){comparison}true)return {result};"
        f"}}return {fallback};}})({iterable_source(values, _arg_types[0])})"
    )


@js.runtime_dunders("__bool__", "__len__", item_of=0)
@js.inline(
    partial(truth_test_inline, stop_on_truthy=False),
    truthy=truthy,
)
def _all(values: Iterable[object]) -> bool: ...


@js.runtime_dunders("__bool__", "__len__", item_of=0)
@js.inline(
    partial(truth_test_inline, stop_on_truthy=True),
    truthy=truthy,
)
def _any(values: Iterable[object]) -> bool: ...


@js
def _sorted[T, K](
    values: Iterable[T],
    *,
    key: Callable[[T], K] | None = None,
    reverse: bool = False,
) -> list[T]: ...


@_sorted.analyze
def _sorted(call):
    return call.sortable()


@_sorted.inline(sort_values=sort_values)
def _sorted(values, sort_values, _arg_types, _keyword_strs, **kwargs):
    key = _keyword_strs.get("key", "null")
    reverse = _keyword_strs.get("reverse", "false")
    source = iterable_source(values, _arg_types[0])
    return f"{sort_values}(Array.from({source}),{key},{reverse})"


@js
def _reversed[T](values: Iterable[T]) -> Iterator[T]: ...


@_reversed.analyze
def _reversed(call):
    return call.reversible()


@_reversed.inline
def _reversed(values, _arg_types, **kwargs):
    return (
        "(function(values){const items=Array.isArray(values)?values:Array.from(values);"
        "let index=items.length-1;return(function*(){"
        "while(index>=0&&index<items.length)yield items[index--];})();})"
        f"({iterable_source(values, _arg_types[0])})"
    )


@js.inline(call=require_unpack_count)
def _unpack_exact(values: list[object], expected: int) -> list[object]: ...


@js.inline(call=unpack_starred)
def _unpack_starred(
    values: list[object],
    before: int,
    after: int,
) -> list[object]: ...


def extreme_inline(
    _arg_strs,
    _arg_types,
    _keyword_strs,
    name,
    comparison,
    compare_values,
    **kwargs,
):
    values = _arg_strs[:]
    key = _keyword_strs.get("key", "null")
    has_default = "default" in _keyword_strs
    default = _keyword_strs.get("default", "null")
    if not values:
        return f"(()=>{{throw new TypeError('{name} expected at least 1 argument, got 0');}})()"
    if values[1:] and has_default:
        return (
            "(()=>{throw new TypeError('Cannot specify a default for "
            f"{name}() with multiple positional arguments');}})()"
        )
    if not values[1:]:
        iterable = values[0]
        source = iterable_source(iterable, _arg_types[0])
    else:
        source = "[" + ",".join(values) + "]"
    has_default_literal = "true" if has_default else "false"
    return (
        "((values,key,hasDefault,defaultValue)=>{"
        "let found=false;let best;let bestKey;"
        "for(const value of values){const valueKey=key===null?value:key(value);"
        f"if(!found||{compare_values}(valueKey,bestKey){comparison}0){{"
        "found=true;best=value;bestKey=valueKey;}}"
        f"if(!found){{if(hasDefault)return defaultValue;"
        f"throw new RangeError('{name}() iterable argument is empty');}}"
        "return best;})"
        f"({source},{key},{has_default_literal},{default})"
    )


@overload
def _min[T, K](
    values: Iterable[T],
    *,
    key: Callable[[T], K] | None = None,
) -> T: ...


@overload
def _min[T, K, D](
    values: Iterable[T],
    *,
    key: Callable[[T], K] | None = None,
    default: D,
) -> T | D: ...


@overload
def _min[T, K](
    first: T,
    second: T,
    *values: T,
    key: Callable[[T], K] | None = None,
) -> T: ...


@js.inline(
    partial(extreme_inline, name="min", comparison="<"),
    compare_values=compare_values,
)
def _min(
    *values: object,
    key: Callable[..., object] | None = None,
    default: object = None,
) -> object: ...


@_min.analyze
def _min(call):
    return call.extreme()


@overload
def _max[T, K](
    values: Iterable[T],
    *,
    key: Callable[[T], K] | None = None,
) -> T: ...


@overload
def _max[T, K, D](
    values: Iterable[T],
    *,
    key: Callable[[T], K] | None = None,
    default: D,
) -> T | D: ...


@overload
def _max[T, K](
    first: T,
    second: T,
    *values: T,
    key: Callable[[T], K] | None = None,
) -> T: ...


@js.inline(
    partial(extreme_inline, name="max", comparison=">"),
    compare_values=compare_values,
)
def _max(
    *values: object,
    key: Callable[..., object] | None = None,
    default: object = None,
) -> object: ...


@_max.analyze
def _max(call):
    return call.extreme()


@overload
def _round(number: int | bool, ndigits: int | None = None) -> int: ...


@overload
def _round(number: float) -> int: ...


@overload
def _round(number: float, ndigits: None) -> int: ...


@overload
def _round(number: float, ndigits: int) -> float: ...


@js.dispatch("__round__")
def _round(
    number: int | float | bool,
    ndigits: int | None = None,
) -> int | float: ...


@_round.analyze
def _round(call):
    return call.round(round_ndigits)


@js.dispatch("__repr__")
@js.inline(call=repr_value)
def _repr(obj: object) -> str: ...


@js
def _isinstance(obj: object, obj_type: type[object]) -> bool: ...


@_isinstance.inline
def _isinstance(obj, obj_type, _arg_types, **kwargs):
    target = _arg_types[1]
    if not target.container.scope.is_builtins:
        return f"({obj} instanceof {obj_type})"
    if obj_type == "object":
        return f"({obj},true)"  # Every Python value is an object; still evaluate it.
    actual_types = tuple(getattr(_arg_types[0], "types", (_arg_types[0],)))
    has_int = any(inherits_type(actual, "int") for actual in actual_types)
    has_float = any(inherits_type(actual, "float") for actual in actual_types)
    if obj_type == "list":
        return f"Array.isArray({obj})"
    elif obj_type == "tuple":
        return NotImplemented
    elif obj_type == "dict":
        return f"({obj} instanceof Map)"
    elif obj_type == "set":
        return f"({obj} instanceof Set)"
    elif obj_type == "int":
        if has_float and not has_int:
            return f"({obj},false)"
        return f"((value)=>typeof value==='boolean'||Number.isInteger(value))({obj})"
    elif obj_type == "float":
        if has_int and not has_float:
            return f"({obj},false)"
        if has_float:
            return f"(typeof {obj} === 'number')"
        return f"((value)=>typeof value==='number'&&!Number.isInteger(value))({obj})"
    elif obj_type == "str":
        return f"(typeof {obj} === 'string')"
    elif obj_type == "bool":
        return f"(typeof {obj} === 'boolean')"
    elif obj_type == "Exception":
        return f"({obj} instanceof Error)"
    else:
        return f"({obj} instanceof {obj_type})"


@_isinstance.analyze
def _isinstance(call):
    return call.isinstance()


@js.inline("{attr} in {obj}")
def _hasattr(obj: object, attr: str) -> bool: ...


@js
def _getattr(obj: object, name: str, default: object = None) -> object: ...


@_getattr.analyze
def _getattr(call):
    return call.literal_attribute()


@_getattr.inline
def _getattr(obj, name, default="undefined", **kwargs):
    return (
        "((obj,name,fallback)=>{if(!(name in Object(obj)))return fallback;"
        "const value=obj[name];return typeof value==='function'?"
        "value.bind(obj):value;})"
        f"({obj},{name},{default})"
    )


@js.inline("callable")
class _callable:
    def __call__(self, *args: object) -> object: ...


def _classmethod():
    pass


@js
def print_value(value: object) -> str:
    if isinstance(value, str):
        return value
    # Neither static methods on a constructor nor keys on a TypedDict
    # define how to display the class or record itself.
    if not is_function(value) and not is_plain_record(value):
        custom = custom_str_or_none(value)
        if custom is not None:
            return custom
    return repr_value(value)


@js
def _print(*objects: object, sep: str = " ", end: str = "\n", flush: bool = False) -> None:
    pass


def dynamic_print_renderer(arg_type):
    # A class alias can carry the same inferred type as an instance.
    # Only the runtime renderer can safely decide to call __str__.
    members = getattr(arg_type, "types", (arg_type,))
    if any(
        not member.container.scope.is_builtins
        or type_name(member) in {"object", "type", "list", "dict", "set"}
        or (len(members) > 1 and type_name(member) in {"bool", "tuple"})
        for member in members
    ):
        return print_value
    return None


@js
def write_print(groups: list[object], options: object, stream: object | None = None) -> None: ...


write_print.source("""\
const {sep = " ", end = "\\n"} = options;
const stdout = stream ?? globalThis.process?.stdout;
let text = "";
let first = true;
function write(part) {
    if (stdout) stdout.write(part);
    else text += part;
}
function item(value, render) {
    if (!first) write(sep);
    first = false;
    write(String(render ? render(value) : value));
}
for (const [value, render, spread] of groups) {
    if (spread) {
        for (const element of value) item(element, render);
    } else {
        item(value, render);
    }
}
if (stdout) write(end);
else console.log(text + (end === "\\n" ? "" : end));
""")


@_print.analyze
def _print(call):
    call.stringify_arguments("float")
    args = call.node.args
    joined = bool(call.node.keywords) or len(args) > 1 or any(isinstance(arg, ast.Starred) for arg in args)
    return call.print_arguments(joined=joined, fallback=dynamic_print_renderer, writer=write_print)


def print_scalar(obj, arg_type, arg_format):
    if arg_type.name == "NoneType":
        return none_text(obj)
    if any(member.name == "NoneType" for member in getattr(arg_type, "types", ())):
        return f"((value)=>value===null?'None':value)({obj})"
    if arg_type.name == "bool":
        return f"({obj} ? 'True' : 'False')"
    if is_int64_format(arg_format):
        return f"String({obj})"
    return obj


@_print.inline
def _print(_arg_strs, _arg_types, _arg_formats, _keyword_strs, _starred_sources, **kwargs):
    objects = []
    writer = kwargs.get("_writer")
    for index, (obj, arg_type, arg_format) in enumerate(zip(_arg_strs, _arg_types, _arg_formats, strict=True)):
        renderer = kwargs.get(f"_stringify{index}")
        starred = index in _starred_sources
        if not renderer and arg_type.name == "iter" and not starred:
            obj = f"...{obj}"
            starred = True
        if writer:
            if starred:
                obj = _starred_sources.get(index, f"[{obj}]")
            if not renderer:
                scalar = print_scalar("$item", arg_type, arg_format)
                renderer = "null" if scalar == "$item" else f"$item=>{scalar}"
            obj = f"[{obj}, {renderer}{', true' if starred else ''}]"
        elif renderer:
            obj = f"{renderer}({obj})"
        else:
            obj = print_scalar(obj, arg_type, arg_format)
        objects.append(obj)

    args = ", ".join(objects)
    host = node_console.get()
    terminal = host is not None and host.terminal_input
    if writer:
        options = ", ".join(f"{name}: {value}" for name, value in _keyword_strs.items())
        stream = ", {stream: __pyjs$console}" if terminal else ""
        return f"{writer}([{args}], {{{options}}}{stream})"

    # Node treats a leading string as a format template with multiple arguments.
    leading_string = len(objects) > 1 and any(
        type_name(member) in {"str", "object"}
        for member in getattr(_arg_types[0], "types", (_arg_types[0],))
    )
    console = "__pyjs$console" if terminal else "console"
    if not _keyword_strs and not leading_string:
        return f"{console}.log({args})"
    sep = _keyword_strs.get("sep", "' '")
    return f"{console}.log([{args}].join({sep}))"


def base_string(num, _arg_types, prefix, base, **kwargs):
    if _arg_types[0].name == "bool":
        num = f"Number({num})"
    return (
        f"((value)=>value<0?'-{prefix}'+(-value).toString({base}):"
        f"'{prefix}'+value.toString({base}))({num})"
    )


@js.inline(partial(base_string, prefix="0b", base=2))
def _bin(num: int) -> str: ...


@js.inline(partial(base_string, prefix="0o", base=8))
def _oct(num: int) -> str: ...


@js.inline(partial(base_string, prefix="0x", base=16))
def _hex(num: int) -> str: ...


@js
def character_code(value: str) -> int: ...


character_code.source("""\
const length = Array.from(value).length;
if (length !== 1) {
    throw new TypeError(`ord() expected a character, but string of length ${length} found`);
}
return value.codePointAt(0);
""")


@js.inline(call=character_code)
def _ord(value: str, /) -> int: ...


@js.inline("String.fromCodePoint({value})")
def from_code_point(value: int) -> str: ...


@js
def character_from_code(value: int) -> str:
    if value < 0 or value > 0x10ffff:
        raise ValueError("chr() arg not in range(0x110000)")
    return from_code_point(value)


@integer_index_parameters("value")
@js.inline(call=character_from_code)
def _chr(value: int, /) -> str: ...


# pre-generate tuple[object] and dict[object,object] concrete
# classes as these are used as types for *args, **kwargs in
# functions parameters
def _cache_tuple_object() -> tuple[object]: ...
def _cache_dict_object_object() -> dict[object, object]: ...
