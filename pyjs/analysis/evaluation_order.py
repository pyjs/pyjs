"""Observable iteration and insertion boundaries in Python expressions."""

import ast

# CPython 3.14 evaluates small groups before hashing, but inserts large
# literals incrementally. Dictionary groups of 16+ insert one pair at a time;
# full chunks end at 17 pairs. These callback boundaries are observable at yield.
COLLECTION_STACK_ITEMS = 30
DICTIONARY_STACK_ITEMS = COLLECTION_STACK_ITEMS // 2


def deferred_star(call):
    # CALL_FUNCTION_EX consumes a lone *source after keyword merging.
    # With other positional arguments, LIST_EXTEND consumes it in place.
    return len(call.args) == 1 and isinstance(call.args[0], ast.Starred)


def set_literal_prefix(elements):
    if len(elements) > COLLECTION_STACK_ITEMS:
        return 0
    return next((index for index, value in enumerate(elements) if isinstance(value, ast.Starred)), len(elements))


def dictionary_literal_groups(node):
    pending = []
    for key, value in zip(node.keys, node.values, strict=True):
        if key is None:
            if pending:
                yield pending
                pending = []
            yield [(key, value)]
        else:
            pending.append((key, value))
            if len(pending) == DICTIONARY_STACK_ITEMS + 2:
                yield pending
                pending = []
    if pending:
        yield pending
