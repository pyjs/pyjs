"""Bounded validity of stored-field refinements within a function."""

import ast
from collections import Counter
from dataclasses import dataclass

from pyjs import python as python_builtins

from .effects import EffectSummaries, UnknownEffect, bind, fresh_class, static_declaration
from .evaluation_order import (
    DICTIONARY_STACK_ITEMS,
    dictionary_literal_groups,
    set_literal_prefix,
)
from .objects import Attribute, Class, Function, Instance, LiteralClass, LocalScope
from .type_relations import establishes_narrowing, get_type_members, is_builtin_class
from .value_representation import analyzed_value_object


def value_class(value):
    if not hasattr(value, "obj"):
        return None
    obj = analyzed_value_object(value)
    return obj.cls if isinstance(obj, Instance) else obj


def scalar_class(cls):
    return all(
        isinstance(member, LiteralClass) or (
            isinstance(member, Class) and member.container.scope.is_builtins
            and member.generic_name in {"str", "float", "int", "bool", "NoneType"}
        )
        for member in get_type_members(cls)
    )


def scalar(value):
    return scalar_class(value_class(value))


def builtin_operation(call):
    """These operations cannot reach an application protocol on these inputs."""
    func = getattr(call.func, "obj", None)
    args = call.args
    if is_builtin_class(func, "str"):
        return not call.keywords and all(map(scalar, args))
    if not isinstance(func, Function):
        return False
    if func.is_method:
        if not isinstance(call.func, ast.Attribute):
            return False
        receiver = value_class(call.func.value)
        method = func.name
    elif func.py_func in (python_builtins.get_list_item, python_builtins.get_tuple_item,
                          python_builtins.get_string_item, python_builtins.get_dict_item,
                          python_builtins.pop_list_item):
        receiver = value_class(args[0])
        method = "__getitem__"
        args = args[1:]
    elif func.container.scope.is_builtins and func.name == "len" and len(args) == 1:
        receiver = value_class(args[0])
        method = "__len__"
    else:
        return (func.container.scope.is_builtins and func.name == "print"
                and all(map(scalar, args)) and all(scalar(kw.value) for kw in call.keywords))
    if call.keywords:
        return False
    if method == "__len__":
        return any(is_builtin_class(receiver, kind) for kind in ("str", "list", "tuple", "dict", "set"))
    if is_builtin_class(receiver, "list"):
        if method in {"append", "clear", "copy", "reverse"}:
            return True
        if method == "extend":
            return len(args) == 1 and any(is_builtin_class(value_class(args[0]), kind)
                                          for kind in ("list", "tuple", "str"))
        if method == "pop":
            return all(map(scalar, args))
    if method == "__getitem__" and all(map(scalar, args)):
        if is_builtin_class(receiver, "dict"):
            return scalar_class(receiver.generic_types["K"])
        return any(is_builtin_class(receiver, kind) for kind in ("list", "str", "tuple"))
    return False


def scalar_operation(call, *, membership=False):
    if isinstance(call, ast.UnaryOp) and isinstance(call.op, ast.Not):
        call = call.operand
    if not isinstance(call, ast.Call) or call.keywords:
        return False
    if isinstance(call.func, ast.Attribute):
        return scalar(call.func.value) and all(map(scalar, call.args))
    # Membership of scalar literals cannot invoke an application comparator.
    return (membership and len(call.args) == 2 and isinstance(call.args[0], (ast.List, ast.Tuple, ast.Set))
            and scalar(call.args[1]) and all(map(scalar, call.args[0].elts)))


@dataclass(eq=False, slots=True)
class ImplicitCall:
    operand: ast.expr


@dataclass
class Region:
    start: int
    stop: int | None = None


class FieldFlow(ast.NodeVisitor):
    """Index evaluation order on demand for field guards and dispatch.

    An effect after the guard but before the next load can invalidate it.
    Reads in a loop also see later effects via the back edge. Unvisited
    effects (e.g. the rest of a loop) are unknown, never assumed pure.
    """

    def __init__(self, func):
        self.func = func
        self.offsets = {}
        self.events = []
        self.effects = {}
        self.loops = {}
        self.active = []
        self.writes = Counter()
        self.last_write = {}
        self.sources = {}
        self.origins = {}
        self.summaries = EffectSummaries()
        self.bindings = {arg.arg: arg for arg in ast.iter_child_nodes(func.original_node.args)
                         if isinstance(arg, ast.arg)}
        self.guards = {}
        self.stores = {}
        self.invalidated = {}
        self.branches = {}
        self.iterations = {}
        self.updates = {}
        self.region = Region(0)
        self.range_counters = set()
        self.truth_tests = {}
        self.hash_tests = {}
        for statement in func.original_node.body:
            self.visit(statement)
        self.region.stop = len(self.events)

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            if node.id in self.bindings:
                self.sources[node] = self.bindings[node.id]
        else:
            self.bindings.pop(node.id, None)
            self.writes[node.id] += 1
            self.last_write[node.id] = len(self.events)
            self.events.append(node)

    def assign(self, target, value):
        self.visit(target)
        if isinstance(target, ast.Name):
            if isinstance(value, ast.Name):
                value = self.sources.get(value)
            if value is not None:
                self.bindings[target.id] = value

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        self.visit(node.target)

    def visit_Attribute(self, node):
        self.visit(node.value)
        self.events.append(node)
        self.offsets[node] = len(self.events)
        if self.active:
            self.loops[node] = tuple(self.active)

    def visit_Assign(self, node):
        self.visit(node.value)
        for target in node.targets:
            if isinstance(target, (ast.Tuple, ast.List)) and not isinstance(node.value, (ast.Tuple, ast.List)):
                self.events.append(node)  # Unpacking may advance a generator.
            self.assign(target, node.value)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)
            self.assign(node.target, node.value)

    def visit_AugAssign(self, node):
        self.visit(node.target)
        self.visit(node.value)
        self.events.append(node)
        if isinstance(node.target, ast.Attribute):
            self.updates[node.target] = node

    def condition(self, test):
        self.visit(test)
        if isinstance(test, (ast.Compare, ast.BoolOp, ast.UnaryOp)):
            return
        marker = self.truth_tests[test] = ImplicitCall(test)
        self.events.append(marker)

    def visit_BoolOp(self, node):
        for value in node.values:
            self.condition(value)

    def visit_UnaryOp(self, node):
        if isinstance(node.op, ast.Not):
            self.condition(node.operand)
        else:
            self.visit_effect(node)

    def visit_Assert(self, node):
        self.condition(node.test)
        if node.msg is not None:
            # A failed assertion evaluates its message and can reach a handler.
            start = len(self.events)
            self.visit(node.msg)
            end = len(self.events)
            if end != start:
                self.branches[start] = end, end, self.region

    def visit_If(self, node):
        self.condition(node.test)
        before = self.bindings.copy()
        start = len(self.events)
        for statement in node.body:
            self.visit(statement)
        positive, self.bindings = self.bindings, before
        middle = len(self.events)
        for statement in node.orelse:
            self.visit(statement)
        self.bindings = {key: value for key, value in positive.items() if self.bindings.get(key) is value}
        end = len(self.events)
        # A sibling arm cannot affect a read in the else suite. A call
        # before a raise may still reach an enclosing except/finally.
        if start != middle:
            exits = isinstance(node.body[-1], (ast.Return, ast.Raise))
            self.branches[start] = middle, end, self.region if exits else None
        if middle != end and isinstance(
            node.orelse[-1], (ast.Return, ast.Raise)
        ):
            self.branches[middle] = end, end, self.region

    def visit_IfExp(self, node):
        self.condition(node.test)
        start = len(self.events)
        self.visit(node.body)
        middle = len(self.events)
        self.visit(node.orelse)
        if start != middle:
            self.branches[start] = middle, len(self.events), None

    def visit_Try(self, node):
        parent = self.region
        for suite in (node.body, node.handlers, node.orelse, node.finalbody):
            self.region = Region(len(self.events))
            if suite is not node.body:
                self.bindings.clear()
            for statement in suite:
                if suite is node.handlers:
                    self.bindings.clear()
                self.visit(statement)
            self.region.stop = len(self.events)
        self.bindings.clear()
        self.region = parent

    def hash_key(self, key):
        # Evaluating a key and inserting it are distinct effects. A callback
        # at insertion may invalidate a guard before the next operand runs.
        marker = self.hash_tests[key] = ImplicitCall(key)
        self.events.append(marker)

    def visit_Dict(self, node):
        for group in dictionary_literal_groups(node):
            if group[0][0] is None:
                self.visit(group[0][1])
                self.events.append(node)
                continue
            for key, value in group:
                self.visit(key)
                self.visit(value)
                if len(group) > DICTIONARY_STACK_ITEMS:
                    self.hash_key(key)
            if len(group) <= DICTIONARY_STACK_ITEMS:
                for key, _ in group:
                    self.hash_key(key)

    def visit_Set(self, node):
        first = set_literal_prefix(node.elts)
        for item in node.elts[:first]:
            self.visit(item)
        for item in node.elts[:first]:
            self.hash_key(item)
        for item in node.elts[first:]:
            self.visit(item)
            if not isinstance(item, ast.Starred):
                self.hash_key(item)

    def visit_For(self, node):
        self.visit(node.iter)
        self.iterations[node.iter] = node
        self.visit_loop(node)

    def visit_loop(self, node):
        carried = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        for name in carried:
            self.bindings.pop(name, None)
        region = Region(len(self.events))
        self.active.append(region)
        if isinstance(node, ast.While):
            self.condition(node.test)
        else:
            self.events.append(node)
            self.visit(node.target)
        for statement in node.body:
            self.visit(statement)
        self.active.pop()
        region.stop = len(self.events)
        for name in carried:
            self.bindings.pop(name, None)
        for statement in node.orelse:
            self.visit(statement)
        for name in carried:
            self.bindings.pop(name, None)

    visit_While = visit_loop

    def capture(self, node):
        # A later iteration can rebind even a target preceding the callback.
        self.offsets[node] = self.active[0].start if self.active else len(self.events)

    def may_rebind(self, node, name):
        return self.last_write.get(name, -1) >= self.offsets.get(node, 0)

    def visit_Lambda(self, node):
        for value in (*node.args.defaults, *node.args.kw_defaults):
            if value is not None:
                self.visit(value)
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.writes[arg.arg] += 1
        self.capture(node)
        self.events.append(node)
        saved, self.bindings = self.bindings, {}
        self.visit(node.body)
        self.bindings = saved

    def visit_effect(self, node):
        self.generic_visit(node)
        self.events.append(node)

    # Ordinary JS calls can consume even a sole *source before the
    # keywords. Do not carry a field proof across that possible callback.
    visit_Call = visit_Await = visit_Yield = visit_YieldFrom = visit_effect
    visit_Subscript = visit_BinOp = visit_FormattedValue = visit_Starred = visit_effect

    def visit_Compare(self, node):
        self.visit(node.left)
        for op, operand in zip(node.ops, node.comparators, strict=True):
            self.visit(operand)
            if not isinstance(op, (ast.Is, ast.IsNot)):
                self.events.append(node)

    def visit_deferred(self, node):
        parent = self.region
        self.region = Region(len(self.events))
        self.events.append(node)
        self.bindings.clear()
        self.generic_visit(node)
        self.bindings.clear()
        self.events.append(node)
        self.region.stop = len(self.events)
        self.region = parent

    visit_With = visit_AsyncWith = visit_deferred
    visit_withitem = visit_deferred

    def visit_comprehension_expression(self, node):
        if isinstance(node, ast.GeneratorExp):
            self.capture(node)
        self.bindings.clear()
        self.events.append(node)
        for generator in node.generators:
            self.visit(generator.iter)
            self.events.append(generator)
            # Targets bind in the comprehension, never in the outer function.
            outer_writes, self.last_write = self.last_write, {}
            self.visit(generator.target)
            self.last_write = outer_writes
            for condition in generator.ifs:
                self.condition(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.events.append(node)
        self.bindings.clear()

    visit_GeneratorExp = visit_ListComp = visit_DictComp = visit_SetComp = visit_comprehension_expression

    def declaration(self, name):
        if name in self.writes:
            return None
        return static_declaration(self.func, name)

    def origin(self, value, depth=0):
        if depth >= 8:
            return None
        if isinstance(value, ast.Name):
            value = self.sources.get(value)
        if not isinstance(value, ast.Call):
            return value
        if value in self.origins:
            return self.origins[value]
        if self.exact_class(value) is not None:
            return value
        try:
            effects, args = self.call(value, depth=depth + 1)
        except UnknownEffect:
            return value
        origin = args[effects.returned] if effects.returned is not None else value
        self.origins[value] = origin
        return origin

    def exact_class(self, origin):
        if isinstance(origin, ast.Call) and isinstance(origin.func, ast.Name):
            cls = self.declaration(origin.func.id)
            if fresh_class(cls):
                return cls
        return None

    def call(self, node, expected=None, depth=0):
        if depth >= 8:
            raise UnknownEffect
        receiver = None
        if isinstance(node.func, ast.Attribute):
            receiver = self.origin(node.func.value, depth + 1)
            cls = self.exact_class(receiver)
            func = cls.find_attrs(node.func.attr) if cls else None
            if not isinstance(func, Function) or not func.is_method:
                raise UnknownEffect
        elif isinstance(node.func, ast.Name):
            func = self.declaration(node.func.id)
            if not isinstance(func, Function) or func.is_method:
                raise UnknownEffect
        else:
            raise UnknownEffect
        if expected is not None and func is not expected:
            raise UnknownEffect
        args = bind(func, node, receiver, lambda arg: self.origin(arg, depth + 1))
        return self.summaries.resolve(func, tuple(map(self.exact_class, args))), args

    def record_call(self, node, func, result):
        try:
            effects, args = self.call(node, func)
        except UnknownEffect:
            return
        result.call_effects = effects
        self.effects[node] = tuple((args[i], field) for i, field in effects.writes)

    def path(self, node):
        fields = []
        while isinstance(node, ast.Attribute):
            fields.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            # A loop target or a branch join may have no single origin. The
            # same local still identifies its fields until preserves() sees
            # a rebind. Different unknown locals never prove an alias.
            origin = self.origin(node)
            return (node.id if origin is None else origin), tuple(fields)
        return None

    def guard(self, scope, node, name):
        if (path := self.path(node)) is not None:
            self.guards[scope] = path, name, node

    def lookup(self, scope, node):
        self.invalidated.pop(node, None)
        name = ast.unparse(node)
        try:
            attr = scope.lookup(name)
        except NameError:
            pass
        else:
            if not isinstance(attr, Instance) or attr.field_guard is None:
                return attr
            if self.preserves(attr.field_guard, node, attr.cls):
                return attr
        if self.guards and isinstance(node.ctx, ast.Load):
            path = self.path(node)
            current = scope
            while isinstance(current, LocalScope):
                proof = self.guards.get(current)
                current = current.parent
                if proof is None or proof[0] != path:
                    continue
                _, alias, guard = proof
                if alias == name:
                    continue
                try:
                    attr = scope.lookup(alias)
                except NameError:
                    continue
                if getattr(attr, "field_guard", None) is guard and self.preserves(guard, node, attr.cls):
                    return attr
        raise NameError(name)

    def record(self, node, result):
        if isinstance(node, ast.For):
            return  # The iterable determines the iteration effects.
        self.effects.pop(node, None)
        for tests in (self.truth_tests, self.hash_tests):
            if node in tests:
                marker = tests[node]
                self.effects.pop(marker, None)
                if scalar(result):
                    self.effects[marker] = ()
        if isinstance(node, ast.Attribute):
            if not (getattr(result, "property_getters", ()) or getattr(result, "property_setters", ())):
                if isinstance(node.ctx, ast.Load):
                    self.effects[node] = ()
                else:
                    self.effects[node] = ((self.origin(node.value), node.attr),)
        elif isinstance(node, ast.Call) and isinstance(result, ast.Call):
            func = getattr(result.func, "obj", None)
            if (isinstance(func, Function) and func.name == "isinstance"
                    and not func.is_method and func.container.scope.is_builtins):
                self.effects[node] = ()
                if node in self.truth_tests:
                    self.effects[self.truth_tests[node]] = ()
            elif (fresh_class(func) and func.py_cls.__init__ is object.__init__
                  and (self.exact_class(node) is func
                       or isinstance(result.func, Attribute) and result.func.module_import_alias is not None)):
                self.effects[node] = ()
            elif is_builtin_class(func, "range") and all(map(scalar, result.args)):
                self.effects[node] = ()
                if node in self.iterations:
                    loop = self.iterations[node]
                    self.effects[loop] = ()
                    if isinstance(loop.target, ast.Name) and self.writes[loop.target.id] == 1:
                        self.range_counters.add(loop.target.id)
            elif (isinstance(func, Function) and func.is_method and scalar_operation(result)
                  or builtin_operation(result)):
                self.effects[node] = ()
            elif isinstance(func, Function) and (func.is_method or not func.container.scope.is_builtins):
                self.record_call(node, func, result)
        elif isinstance(node, ast.FormattedValue) and isinstance(result, ast.FormattedValue):
            if scalar_operation(result.value):
                self.effects[node] = ()
        elif isinstance(node, (ast.BinOp, ast.AugAssign, ast.Compare, ast.UnaryOp, ast.Subscript)):
            if isinstance(node, ast.AugAssign) and isinstance(result, list) and result:
                result = getattr(result[-1], "value", None)
            if (scalar_operation(result, membership=isinstance(node, ast.Compare))
                    or isinstance(node, ast.Subscript) and isinstance(result, ast.Call) and builtin_operation(result)):
                if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Attribute):
                    if node.target in self.effects:
                        self.effects[node] = ((None, node.target.attr),)
                else:
                    self.effects[node] = ()

    def preserves_integer_update(self, event, root, fields, narrowed):
        # A successful integer update cannot introduce None. Even before the
        # loop back edge has been analyzed, range counters have fixed types.
        update = self.updates.get(event, event)
        if not (isinstance(update, ast.AugAssign) and isinstance(update.target, ast.Attribute)
                and isinstance(update.target.value, ast.Name) and update.target.value.id == root.id
                and len(fields) == 1 and update.target.attr == fields[0]
                and is_builtin_class(narrowed, "int")
                and isinstance(update.op, (ast.Add, ast.Sub, ast.Mult))):
            return False
        rhs = update.value
        return (isinstance(rhs, ast.Constant) and type(rhs.value) is int
                or isinstance(rhs, ast.Name) and rhs.id in self.range_counters)

    def preserves(self, guard, read, narrowed):
        start = self.offsets.get(guard)
        end = self.offsets.get(read)
        if start is None or end is None:
            return False
        loop_carried = False
        for loop in self.loops.get(read, ()):
            if start <= loop.start:
                end = loop.stop
                loop_carried = True
                break
        fields = []
        root = guard
        while isinstance(root, ast.Attribute):
            fields.append(root.attr)
            root = root.value
        if not isinstance(root, ast.Name) or not 0 <= end - start <= 128:
            return False
        skip = start
        for index in range(start, end):
            if index < skip:
                continue
            if not loop_carried and index in self.branches:
                middle, join, exits = self.branches[index]
                if middle < end <= join or (exits and join < end <= exits.stop):
                    skip = middle
                    continue
            event = self.events[index]
            if event is read:
                continue
            if isinstance(event, ast.Name):
                if event.id == root.id:
                    return False
                continue
            if self.preserves_integer_update(event, root, fields, narrowed):
                continue
            if isinstance(event, ast.Call) and isinstance(event.func, ast.Name):
                func = self.declaration(event.func.id)
                if (isinstance(func, Function) and func.name == "isinstance"
                        and not func.is_method and func.container.scope.is_builtins):
                    if event in self.truth_tests:
                        self.effects[self.truth_tests[event]] = ()
                    continue
            effect = self.effects.get(event)
            if effect is None:
                self.invalidated[read] = event.operand if isinstance(event, ImplicitCall) else event
                return False
            if (event in self.stores and (path := self.path(guard)) is not None
                    and self.path(event) == path
                    and establishes_narrowing(self.stores[event], narrowed)):
                continue
            for writer, field in effect:
                if field not in fields:
                    continue
                owner = self.origin(root)
                if (len(fields) != 1 or owner is writer or self.exact_class(owner) is None
                        or self.exact_class(writer) is None):
                    self.invalidated[read] = event
                    return False
        return True
