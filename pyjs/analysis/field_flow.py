"""Bounded validity of stored-field refinements within a function."""

import ast
from collections import Counter
from dataclasses import dataclass

from pyjs.decorators import is_declaration, is_native_for

from .objects import Class, Function, Instance, LiteralClass
from .type_relations import get_type_members, is_builtin_class
from .value_representation import analyzed_value_object


def scalar(value):
    if not hasattr(value, "obj"):
        return False
    obj = analyzed_value_object(value)
    cls = obj.cls if isinstance(obj, Instance) else obj
    return all(
        isinstance(member, LiteralClass) or (
            isinstance(member, Class) and member.container.scope.is_builtins
            and member.generic_name in {"str", "float", "int", "bool", "NoneType"}
        )
        for member in get_type_members(cls)
    )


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


def fresh_class(cls):
    return (isinstance(cls, Class) and type(cls.py_cls) is type
            and cls.py_cls.__new__ is object.__new__
            and cls.py_cls.__getattribute__ is object.__getattribute__
            and cls.py_cls.__setattr__ is object.__setattr__
            and not is_declaration(cls.py_cls, cls.container.backend)
            and not is_native_for(cls.py_cls, cls.container.backend)
            and not cls.container.scope.is_builtins and cls.library_info is None)


def direct_effects(function):
    """Summarize simple bodies without depending on inference order or IR."""
    source = function.original_node
    module = function.cls.container if function.is_method else function.container
    if (source is None or not source.body or len(source.body) > 12
            or function.has_source_decorator or function.inline_decorator
            or function.is_async or function.is_generator or function.is_static
            or function.is_runtime_implementation or function.has_synthetic_source
            or is_native_for(function.py_func, module.backend)
            or is_declaration(function.py_func, module.backend)
            or source.args.vararg or source.args.kwarg or source.args.kwonlyargs):
        return None
    positions = {arg.arg: i for i, arg in enumerate((*source.args.posonlyargs, *source.args.args))}
    fields = []
    budget = 48
    for statement in source.body:
        for node in ast.walk(statement):
            budget -= 1
            if budget < 0:
                return None
            if isinstance(node, ast.Attribute):
                if not isinstance(node.value, ast.Name) or node.value.id not in positions:
                    return None
                fields.append((positions[node.value.id], node.attr, isinstance(node.ctx, ast.Store)))
            elif isinstance(node, ast.Call):
                if (not isinstance(node.func, ast.Name) or node.func.id in positions
                        or node.args or node.keywords):
                    return None
                try:
                    target = function.scope.search(node.func.id)
                except NameError:
                    return None
                if not fresh_class(target) or target.py_cls.__init__ is not object.__init__:
                    return None
            elif isinstance(node, ast.Name):
                if not isinstance(node.ctx, ast.Load):
                    return None
            elif not isinstance(node, (ast.Return, ast.Assign, ast.Constant, ast.Load, ast.Store, ast.Pass)):
                return None
    return tuple(fields)


@dataclass
class Region:
    start: int
    stop: int | None = None


class FieldFlow(ast.NodeVisitor):
    """Index evaluation order once, only for functions with field guards.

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
        self.origins = {}
        self.summaries = {}
        self.bindings = {}
        self.branches = {}
        self.iterations = {}
        self.updates = {}
        self.region = Region(0)
        self.range_counters = set()
        self.truth_tests = {}
        for statement in func.original_node.body:
            self.visit(statement)
        self.region.stop = len(self.events)
        for name, value in self.bindings.items():
            if self.writes[name] == 1:
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                    self.origins[name] = value
                elif isinstance(value, ast.Name):
                    self.origins[name] = value.id
        for arg in ast.iter_child_nodes(func.original_node.args):
            if isinstance(arg, ast.arg):
                self.origins.pop(arg.arg, None)

    def visit_Name(self, node):
        if not isinstance(node.ctx, ast.Load):
            self.writes[node.id] += 1
            self.events.append(node)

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
            if isinstance(target, ast.Name):
                self.bindings[target.id] = node.value
            self.visit(target)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)
            if isinstance(node.target, ast.Name):
                self.bindings[node.target.id] = node.value
            self.visit(node.target)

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
        marker = self.truth_tests[test] = object()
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
        start = len(self.events)
        for statement in node.body:
            self.visit(statement)
        middle = len(self.events)
        for statement in node.orelse:
            self.visit(statement)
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
            for statement in suite:
                self.visit(statement)
            self.region.stop = len(self.events)
        self.region = parent

    def visit_Dict(self, node):
        for key, value in zip(node.keys, node.values, strict=True):
            if key is not None:
                self.visit(key)
            self.visit(value)
            if key is None:
                self.events.append(node)  # Expansion may call an application mapping.

    def visit_For(self, node):
        self.visit(node.iter)
        self.iterations[node.iter] = node
        self.visit_loop(node)

    def visit_loop(self, node):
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
        for statement in node.orelse:
            self.visit(statement)

    visit_While = visit_loop

    def visit_Lambda(self, node):
        for value in (*node.args.defaults, *node.args.kw_defaults):
            if value is not None:
                self.visit(value)
        for arg in ast.iter_child_nodes(node.args):
            if isinstance(arg, ast.arg):
                self.writes[arg.arg] += 1
        self.events.append(node)
        self.visit(node.body)

    def visit_effect(self, node):
        self.generic_visit(node)
        self.events.append(node)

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
        self.generic_visit(node)
        self.events.append(node)
        self.region.stop = len(self.events)
        self.region = parent

    visit_With = visit_AsyncWith = visit_deferred
    visit_withitem = visit_deferred

    def visit_comprehension_expression(self, node):
        self.events.append(node)
        for generator in node.generators:
            self.visit(generator.iter)
            self.events.append(generator)
            self.visit(generator.target)
            for condition in generator.ifs:
                self.condition(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.events.append(node)

    visit_GeneratorExp = visit_ListComp = visit_DictComp = visit_SetComp = visit_comprehension_expression

    def declaration(self, name):
        try:
            return self.func.scope.search(name)
        except NameError:
            return None

    def origin(self, name):
        for _ in range(16):
            value = self.origins.get(name)
            if not isinstance(value, str):
                if value is not None and fresh_class(self.declaration(value.func.id)):
                    return value
                return None
            name = value
        return None

    def record_call(self, node, func):
        arguments = node.args
        if func.is_method:
            if not isinstance(node.func, ast.Attribute) or not isinstance(node.func.value, ast.Name):
                return
            receiver = node.func.value
            origin = self.origin(receiver.id)
            if origin is None or func.cls is not self.declaration(origin.func.id):
                return
            arguments = [receiver, *arguments]
        elif not isinstance(node.func, ast.Name) or self.declaration(node.func.id) is not func:
            return
        if func not in self.summaries:
            self.summaries[func] = direct_effects(func)
        fields = self.summaries[func]
        if fields is None or any(isinstance(arg, ast.Starred) for arg in arguments):
            return
        writes = []
        for position, field, store in fields:
            if position >= len(arguments) or not isinstance(arguments[position], ast.Name):
                return
            name = arguments[position].id
            origin = self.origin(name)
            if origin is None:
                return
            cls = self.declaration(origin.func.id)
            if cls.find_attrs(field) or not isinstance(cls._self.find_attrs(field), Instance):
                return
            if store:
                writes.append((name, field))
        self.effects[node] = tuple(writes)

    def record(self, node, result):
        if isinstance(node, ast.For):
            return  # The iterable determines the iteration effects.
        self.effects.pop(node, None)
        if node in self.truth_tests:
            self.effects.pop(self.truth_tests[node], None)
        if node in self.truth_tests and scalar(result):
            self.effects[self.truth_tests[node]] = ()
        if isinstance(node, ast.Attribute):
            if not (getattr(result, "property_getters", ()) or getattr(result, "property_setters", ())):
                if isinstance(node.ctx, ast.Load):
                    self.effects[node] = ()
                else:
                    self.effects[node] = ((getattr(node.value, "id", None), node.attr),)
        elif isinstance(node, ast.Call) and isinstance(result, ast.Call):
            func = getattr(result.func, "obj", None)
            if (isinstance(func, Function) and func.name == "isinstance"
                    and not func.is_method and func.container.scope.is_builtins):
                self.effects[node] = ()
                if node in self.truth_tests:
                    self.effects[self.truth_tests[node]] = ()
            elif fresh_class(func) and func.py_cls.__init__ is object.__init__:
                self.effects[node] = ()
            elif is_builtin_class(func, "range") and all(map(scalar, result.args)):
                self.effects[node] = ()
                if node in self.iterations:
                    loop = self.iterations[node]
                    self.effects[loop] = ()
                    if isinstance(loop.target, ast.Name) and self.writes[loop.target.id] == 1:
                        self.range_counters.add(loop.target.id)
            elif isinstance(func, Function) and func.is_method and scalar_operation(result):
                self.effects[node] = ()
            elif isinstance(func, Function):
                self.record_call(node, func)
        elif isinstance(node, ast.FormattedValue) and isinstance(result, ast.FormattedValue):
            if scalar_operation(result.value):
                self.effects[node] = ()
        elif isinstance(node, (ast.BinOp, ast.AugAssign, ast.Compare, ast.UnaryOp, ast.Subscript)):
            if isinstance(node, ast.AugAssign) and isinstance(result, list) and result:
                result = getattr(result[-1], "value", None)
            if scalar_operation(result, membership=isinstance(node, ast.Compare)):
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
                return False
            for name, field in effect:
                if field not in fields:
                    continue
                owner = self.origin(root.id)
                writer = self.origin(name)
                if len(fields) != 1 or owner is None or writer is None or owner is writer:
                    return False
        return True
