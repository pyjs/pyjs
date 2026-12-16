"""Small, source-based call summaries available before IR construction."""

import ast
from dataclasses import dataclass

from pyjs.decorators import is_declaration, is_native_for

from .objects import Class, Function, Instance, ModuleScope
from .type_relations import is_builtin_class


def static_declaration(function, name):
    # Local bindings can look like class declarations. In particular super()
    # selects a parent on the existing receiver and cls() can build a subclass.
    scope = function.scope
    while not isinstance(scope, ModuleScope):
        if name in scope.names:
            return None
        scope = scope.parent
    try:
        return scope.search(name)
    except NameError:
        return None


def fresh_class(cls):
    return (isinstance(cls, Class) and type(cls.py_cls) is type
            and cls.py_cls.__new__ is object.__new__
            and cls.py_cls.__getattribute__ is object.__getattribute__
            and cls.py_cls.__setattr__ is object.__setattr__
            and not is_declaration(cls.py_cls, cls.container.backend)
            and not is_native_for(cls.py_cls, cls.container.backend)
            and not cls.container.scope.is_builtins and cls.library_info is None)


@dataclass(frozen=True, slots=True)
class CallEffects:
    """Indices refer to formal parameters, including a bound receiver."""

    writes: tuple[tuple[int, str], ...]
    retained: tuple[tuple[int, int], ...]
    returned: int | None


class UnknownEffect(Exception):
    pass


def bind(function, call, receiver, argument):
    source = function.original_node
    if (source is None or source.args.vararg or source.args.kwarg or source.args.kwonlyargs
            or len(call.args) + len(call.keywords) > 16
            or any(isinstance(arg, ast.Starred) for arg in call.args)):
        raise UnknownEffect
    parameters = (*source.args.posonlyargs, *source.args.args)
    values = [receiver] if function.is_method else []
    values.extend(argument(arg) for arg in call.args)
    if len(values) + len(call.keywords) != len(parameters):
        raise UnknownEffect
    if call.keywords:
        keywords = {kw.arg: argument(kw.value) for kw in call.keywords}
        for parameter in parameters[len(values):]:
            if parameter.arg not in keywords:
                raise UnknownEffect
            values.append(keywords[parameter.arg])
    return tuple(values)


class EffectSummaries:
    """Specialize only for exact argument classes. Unknown is never pure."""

    def __init__(self):
        self.cache = {}

    def resolve(self, function, classes, depth=0):
        key = function, classes
        if depth >= 6:
            raise UnknownEffect
        if key not in self.cache:
            if len(self.cache) >= 64:
                raise UnknownEffect
            # A recursive edge cannot justify its own summary.
            self.cache[key] = None
            self.cache[key] = self.analyze(function, classes, depth)
        result = self.cache[key]
        if result is None:
            raise UnknownEffect
        return result

    def analyze(self, function, classes, depth):
        source = function.original_node
        module = function.cls.container if function.is_method else function.container
        if (source is None or not source.body or len(source.body) > 12
                or function.has_source_decorator or function.inline_decorator
                or function.inline_call or function.analysis or function.is_property
                or function.is_async or function.is_generator or function.is_static
                or function.is_runtime_implementation or function.has_synthetic_source
                or is_native_for(function.py_func, module.backend)
                or is_declaration(function.py_func, module.backend)):
            raise UnknownEffect
        params = (*source.args.posonlyargs, *source.args.args)
        locals_ = {arg.arg: i for i, arg in enumerate(params)}
        # The analyzed parameter list omits self. Keep the source positions
        # used by bind() and local aliases, even for operator operands.
        numeric_params = {
            param.arg for param in function.params
            if any(is_builtin_class(getattr(param.annotation, "obj", None), kind)
                   for kind in ("int", "float", "bool"))
        }
        writes = []
        retained = []
        budget = 48

        def member(node):
            position = expression(node.value)
            if position is None or (cls := classes[position]) is None:
                raise UnknownEffect
            return position, cls.find_attrs(node.attr)

        def field(node):
            position, attr = member(node)
            if attr is not None or not isinstance(classes[position]._self.find_attrs(node.attr), Instance):
                raise UnknownEffect
            return position

        def numeric(node):
            nonlocal budget
            budget -= 1
            if budget < 0:
                raise UnknownEffect
            if isinstance(node, ast.Constant):
                return type(node.value) in (int, float, bool)
            if isinstance(node, ast.Name):
                index = locals_.get(node.id)
                return index is not None and params[index].arg in numeric_params
            if isinstance(node, ast.BinOp):
                return numeric(node.left) and numeric(node.right)
            if isinstance(node, ast.Compare):
                return numeric(node.left) and all(map(numeric, node.comparators))
            return False

        def expression(node):
            nonlocal budget
            budget -= 1
            if budget < 0:
                raise UnknownEffect
            if isinstance(node, ast.Name) and node.id in locals_:
                return locals_[node.id]
            if node is None or isinstance(node, ast.Constant):
                return None
            if isinstance(node, (ast.BinOp, ast.Compare)) and numeric(node):
                return None
            if isinstance(node, ast.Attribute):
                field(node)
                return None
            if not isinstance(node, ast.Call):
                raise UnknownEffect
            if isinstance(node.func, ast.Attribute):
                receiver, target = member(node.func)
                if not isinstance(target, Function) or not target.is_method:
                    raise UnknownEffect
            elif isinstance(node.func, ast.Name) and node.func.id not in locals_:
                receiver = None
                target = static_declaration(function, node.func.id)
                if (not node.args and not node.keywords and fresh_class(target)
                        and target.py_cls.__init__ is object.__init__):
                    return None
                if not isinstance(target, Function) or target.is_method:
                    raise UnknownEffect
            else:
                raise UnknownEffect
            args = bind(target, node, receiver, expression)
            child = self.resolve(target, tuple(classes[i] if i is not None else None for i in args), depth + 1)
            writes.extend((args[i], name) for i, name in child.writes)
            retained.extend((args[i], args[j]) for i, j in child.retained if args[j] is not None)
            if len(writes) + len(retained) > 48:
                raise UnknownEffect
            return args[child.returned] if child.returned is not None else None

        returned = None
        for statement in source.body:
            if isinstance(statement, ast.Return):
                returned = expression(statement.value)
                break
            if isinstance(statement, ast.Expr):
                expression(statement.value)
            elif isinstance(statement, ast.Assign):
                value = expression(statement.value)
                for target in statement.targets:
                    if isinstance(target, ast.Name):
                        locals_[target.id] = value
                    elif isinstance(target, ast.Attribute):
                        position = field(target)
                        writes.append((position, target.attr))
                        if value is not None:
                            retained.append((position, value))
                    else:
                        raise UnknownEffect
            elif not isinstance(statement, ast.Pass):
                raise UnknownEffect
        return CallEffects(tuple(writes), tuple(retained), returned)
