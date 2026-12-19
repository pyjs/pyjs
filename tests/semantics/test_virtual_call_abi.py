import pytest

from pyjs.analysis.diagnostics import CompilationError
from pyjs.javascript.source import compile_source
from pyjs.tooling.node import Node

from .helpers import assert_semantics, run_python


@pytest.mark.parametrize("expression", [
    "instance.read()", "cls().read()", "cls.read_class()", "cls.number", "cls().default",
])
def test_inherited_class_method_preserves_the_requested_subclass(expression):
    assert_semantics(f'''
        from typing import ClassVar
        from pyjs import js

        @js
        class Base:
            number: ClassVar[int] = 8
            default: int = 8

            @classmethod
            def check(cls) -> int:
                instance = cls()
                return {expression}

            @classmethod
            def read_class(cls) -> int:
                return 8

            def read(self) -> int:
                return 8

        @js
        class Child(Base):
            number: ClassVar[int] = 17
            default: int = 17

            @classmethod
            def read_class(cls) -> int:
                return 17

            def read(self) -> int:
                return 17

        def main():
            print(Base.check(), Child.check())
        main()
    ''')


@pytest.mark.parametrize("method", [
    "def compute(self, ",
    "@staticmethod\n            def compute(",
    "@classmethod\n            def compute(cls, ",
])
@pytest.mark.parametrize("receiver", ["alias", "Base()", "parameter"])
@pytest.mark.parametrize("default", ["", " = 4"])
def test_fixed_lookup_preserves_keyword_effects(method, receiver, default):
    assert_semantics(f'''
        from pyjs import js

        @js
        class Box:
            def __init__(self):
                self.item: int | None = 8

            def clear(self) -> int:
                self.item = None
                return 1

        @js
        def stop() -> int:
            raise ValueError("stop")

        @js
        class Base:
            {method}x: int, y: int{default}) -> int:
                return x + y

        @js
        class Child(Base):
            {method}x: int, y: int{default}, z: int = 3) -> int:
                return x + y + z

        @js
        def check(parameter: Base):
            parent = Base()
            alias = parent
            box = Box()
            try:
                {receiver}.compute(y=stop(), x=box.clear())
            except ValueError:
                print(box.item is None)
            try:
                {receiver}.compute(x=box.clear(), y=stop())
            except ValueError:
                print(box.item is None)

        def main():
            check(Base())
            print(Child().compute(1, 4))
        main()
    ''')


@pytest.mark.parametrize("receiver", ["cls", "Base", "super()"])
def test_unbound_instance_method_requires_instance(receiver):
    source = f'''
        from pyjs import js
        @js
        class Parent:
            def compute(self, n: int) -> int:
                return n

        @js
        class Base(Parent):
            @classmethod
            def check(cls, flag: bool) -> int:
                if flag:
                    return {receiver}.compute(2)
                return cls().compute(2)
        @js
        class Child(Base):
            def compute(self, n: int = 5) -> int:
                return n * 3
        def main():
            print(Base.check(False), Child.check(False))
        main()
    '''
    with pytest.raises(CompilationError, match="requires an instance") as error:
        with compile_source(source):
            pass
    assert error.value.diagnostic.code == "PYJS2001"
    assert error.value.text.strip() == f"return {receiver}.compute(2)"


@pytest.mark.parametrize("descriptor,parameters", [
    ("@staticmethod", ""),
    ("@classmethod", "cls, "),
])
@pytest.mark.parametrize("setup,call,default", [
    ("", "receiver.clear(alias, True)", " = False"),
    ("", "receiver.clear(alias, enabled=True)", " = False"),
    ("", "receiver.clear(alias, True)", ""),
    ("callback = receiver.clear", "callback(alias, True)", ""),
])
def test_dynamic_method_cannot_switch_lookup_location(descriptor, parameters, setup, call, default):
    source = f'''
        from pyjs import js

        @js
        class Box:
            def __init__(self):
                self.item: int | None = 8

        @js
        class Base:
            def clear(self, box: Box, enabled: bool) -> None:
                pass

        @js
        class Child(Base):
            {descriptor}
            def clear({parameters}box: Box, enabled: bool{default}) -> None:
                if enabled:
                    box.item = None

        @js
        def check(receiver: Base) -> int:
            box = Box()
            alias = box
            if box.item is not None:
                {setup}
                {call}
                if box.item is None:
                    return 17
            return 8

        def main():
            print(check(Base()), check(Child()))
        main()
    '''
    with pytest.raises(CompilationError, match="cannot mix instance and class lookup") as error:
        with compile_source(source):
            pass
    assert error.value.diagnostic.code == "PYJS2001"
    assert error.value.text.strip() == (setup or call)


@pytest.mark.parametrize("descriptor,parameters", [("staticmethod", ""), ("classmethod", "cls, ")])
def test_class_override_by_instance_requires_known_receiver(descriptor, parameters):
    source = f'''
        from pyjs import js

        @js
        class Base:
            @{descriptor}
            def compute({parameters}n: int) -> int:
                return n

        @js
        class Child(Base):
            def compute(self, n: int) -> int:
                return n * 3

        @js
        def update(value: Base) -> int:
            return value.compute(2)

        def main():
            parent = Base()
            child = Child()
            print(parent.compute(2), child.compute(2))
        main()
    '''
    assert_semantics(source)
    with pytest.raises(CompilationError, match="cannot mix instance and class lookup"):
        with compile_source(source.replace("parent.compute(2), child.compute(2)", "update(parent), update(child)")):
            pass


@pytest.mark.parametrize("method,receiver,parent", [
    ("classmethod", "cls, ", "super()"),
    ("staticmethod", "", "Base"),
])
@pytest.mark.parametrize("call", ["cls.clear(alias, True)", "cls.clear(alias, enabled=True)",
                                  "cls().clear(alias, True)"])
def test_inherited_override_receives_supplied_argument(method, receiver, parent, call):
    assert_semantics(f'''
        from pyjs import js

        @js
        class Box:
            def __init__(self):
                self.item: int | None = 8

        @js
        class Base:
            @classmethod
            def check(cls, box: Box) -> int:
                alias = box
                if box.item is not None:
                    {call}
                    if box.item is None:
                        return 17
                return 8

            @{method}
            def clear({receiver}box: Box, enabled: bool) -> None:
                if enabled:
                    box.item = None

        @js
        class Child(Base):
            @{method}
            def clear({receiver}box: Box, enabled: bool = False) -> None:
                {parent}.clear(box, enabled)

        def main():
            print(Base.check(Box()), Child.check(Box()))
        main()
    ''')


@pytest.mark.parametrize("method,receiver", [("classmethod", "cls, "), ("staticmethod", "")])
def test_saved_class_override_requires_compatible_calling_conventions(method, receiver):
    source = f'''
        from pyjs import js
        @js
        class Base:
            @classmethod
            def check(cls) -> int:
                callback = cls.compute
                return callback(2)
            @{method}
            def compute({receiver}n: int) -> int:
                return n
        @js
        class Child(Base):
            @{method}
            def compute({receiver}n: int = 5) -> int:
                return n * 3
        def main():
            print(Base.check(), Child.check())
        main()
    '''
    assert_semantics(source.replace(" = 5", ""))
    with pytest.raises(CompilationError, match="bound method.*calling conventions"):
        with compile_source(source):
            pass


@pytest.mark.parametrize("setup,call,default", [
    ("", "cls().compute(second=arg(2), first=arg(1))", " = 42"),
    ("", "cls().compute(second=arg(2), first=arg(1))", ""),
    ("callback = cls.compute", "callback(1, 2)", ""),
])
def test_static_override_binds_the_runtime_class_before_arguments(setup, call, default):
    assert_semantics(f'''
        from typing import ClassVar
        from pyjs import js

        @js
        def arg(n: int) -> int:
            print(n)
            return n

        @js
        class Base:
            factor: ClassVar[int] = 2

            def __init__(self):
                print("receiver")

            @classmethod
            def check(cls) -> int:
                {setup}
                return {call}

            @staticmethod
            def compute(first: int, second: int) -> int:
                return first + second

        @js
        class Child(Base):
            factor: ClassVar[int] = 7

            @classmethod
            def compute(cls, first: int, second: int{default}) -> int:
                return first + second * cls.factor

        def main():
            print(Base.check(), Child.check())
        main()
    ''')


def test_inherited_class_override_reorders_required_parameters():
    source = '''
        from pyjs import js
        @js
        class Base:
            @classmethod
            def check(cls) -> int:
                return cls.compute(first=1, second=2)
            @classmethod
            def compute(cls, first: int, second: int) -> int:
                return first + second
        @js
        class Child(Base):
            @classmethod
            def compute(cls, second: int, first: int) -> int:
                return first + second * 7
        def main():
            print(Base.check(), Child.check())
        main()
    '''
    assert_semantics(source.replace("first=1, second=2", "1, 2"))
    with pytest.raises(CompilationError, match="ambiguous argument layouts"):
        with compile_source(source):
            pass


@pytest.mark.parametrize("argument", ["2", "other=2"])
@pytest.mark.parametrize("default", ["", " = 5"])
def test_virtual_override_optional_operand(argument, default):
    assert_semantics(f'''
        from pyjs import js
        @js
        class Base:
            def bump(self, other: int{default}) -> int:
                return other
        @js
        class Child(Base):
            def bump(self, other: int = 7) -> int:
                return other * 10
        @js
        def update(value: Base):
            print(value.bump({argument}))
        def main():
            update(Base())
            update(Child())
        main()
    ''')


def test_virtual_override_multilevel_renamed_positional_operands():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int) -> int:
                return first + second
        @js
        class Child(Base):
            def total(self, first: int, amount: int = 7) -> int:
                return first + amount * 10
        @js
        class Grand(Child):
            def total(self, left: int = 5, right: int = 7, /) -> int:
                return left + right * 100
        @js
        def update(value: Base):
            print(value.total(2, 3))
        def main():
            update(Base())
            update(Child())
            update(Grand())
        main()
    ''')


def test_virtual_override_omission_uses_runtime_default():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 2) -> int:
                return first + second
        @js
        class Child(Base):
            def total(self, first: int = 3, second: int = 7) -> int:
                return first + second * 10
        @js
        def update(value: Base):
            print(value.total(1))
        def main():
            update(Base())
            update(Child())
        main()
    ''')


def test_virtual_override_bound_method_with_changed_abi_diagnoses():
    source = '''
        from pyjs import js
        @js
        class Base:
            def total(self, value: int) -> int:
                return value
        @js
        class Child(Base):
            def total(self, value: int = 7) -> int:
                return value * 10
        @js
        def update(value: Base):
            callback = value.total
            print(callback(2))
        def main():
            update(Child())
    '''
    with pytest.raises(CompilationError, match="bound method.*calling conventions"):
        with compile_source(source):
            pass


@pytest.mark.parametrize("asynchronous", [False, True])
def test_virtual_override_evaluates_receiver_and_keywords_once_in_source_order(asynchronous):
    async_def, awaited = ("async def ", "await ") if asynchronous else ("def ", "")
    assert_semantics(f'''
        from pyjs import js
        import asyncio
        @js
        class Base:
            def total(self, first: int, second: int) -> int:
                return first + second
        @js
        class Child(Base):
            def total(self, first: int = 3, second: int = 7) -> int:
                print("method")
                return first + second * 10
        @js
        {async_def}receiver(value: Base) -> Base:
            print("receiver")
            return value
        @js
        {async_def}argument(value: int) -> int:
            print(value)
            return value
        @js
        {async_def}update(value: Base):
            print(({awaited}receiver(value)).total(
                second={awaited}argument(2), first={awaited}argument(1)))
        {async_def}main():
            {awaited}update(Child())
        {"asyncio.run(main())" if asynchronous else "main()"}
    ''')


def test_virtual_override_same_arity_renamed_options():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, left: int = 1) -> int:
                return left
        @js
        class Child(Base):
            def total(self, right: int = 2) -> int:
                return right * 10
        @js
        def update(value: Base):
            print(value.total(3), value.total())
        def main():
            update(Base())
            update(Child())
        main()
    ''')


@pytest.mark.parametrize("call", ["value.total(3)", "value.total(3, 4)"])
def test_virtual_override_ambiguous_same_arity_diagnoses(call):
    source = f'''
        from pyjs import js
        @js
        class Base:
            def total(self, left: int = 1, right: int = 2) -> int:
                return left + right
        @js
        class Child(Base):
            def total(self, right: int = 3, left: int = 4) -> int:
                return left * 10 + right
        @js
        def update(value: Base):
            print({call})
        def main():
            update(Child())
    '''
    with pytest.raises(CompilationError, match="ambiguous argument layouts"):
        with compile_source(source):
            pass


@pytest.mark.parametrize("descriptor,params,factor", [
    ("staticmethod", "", "2"),
    ("classmethod", "cls, ", "cls.factor"),
])
@pytest.mark.parametrize("caller,receiver", [("", "self"), ("@classmethod", "cls")])
def test_super_constructor_method_keeps_runtime_owner_and_argument_order(descriptor, params, factor, caller, receiver):
    assert_semantics(f'''
        from typing import ClassVar
        from pyjs import js
        @js
        def stop() -> int:
            print(7)
            raise ValueError("halt")
        @js
        class Parent:
            factor: ClassVar[int] = 3

            @{descriptor}
            def total({params}x: int, y: int = 4) -> int:
                return x * {factor} + y
        @js
        class Child(Parent):
            @{descriptor}
            def total({params}x: int, y: int = 4) -> int:
                return 99

            {caller}
            def check({receiver}):
                try:
                    print(super().total(y=stop(), x=1))
                except ValueError:
                    print(9)
                print(super().total(y=2, x=1))
                print(super().total(1))
                callback = super().total
                print(callback(2))
        @js
        class Grandchild(Child):
            factor: ClassVar[int] = 7
        def main():
            Child().check()
            Grandchild().check()
        main()
    ''')


@pytest.mark.parametrize("descriptor,params", [("classmethod", "cls, "), ("staticmethod", "")])
def test_super_constructor_lookup_ignores_shadowing_local(descriptor, params):
    assert_semantics(f'''
        from pyjs import js
        @js
        def stop() -> int:
            print(7)
            raise ValueError("stop")
        @js
        class Parent:
            def __init__(self):
                self.n = 4

            @{descriptor}
            def total({params}x: int, y: int = 2) -> int:
                return x + y
        @js
        class Child(Parent):
            def __init__(self):
                super().__init__()
                try:
                    print(super().total(x=stop()))
                except ValueError:
                    print(9)
                Child = 3
                print(Child)
        def main():
            Child()
        main()
    ''')


def test_super_constructor_methods_before_parent_initialization():
    assert_semantics('''
        from typing import ClassVar
        from pyjs import js
        @js
        class Parent:
            factor: ClassVar[int] = 2

            def __init__(self, value: int):
                self.value = value

            @staticmethod
            def extra(x: int, y: int = 3) -> int:
                return x + y

            @classmethod
            def total(cls, x: int, y: int = 2) -> int:
                return x * cls.factor + y

        @js
        class Child(Parent):
            def __init__(self, Child: int, Parent: int):
                total = super().total
                super().__init__(super().total(y=super().extra(y=3, x=Parent), x=Child) + total(1))

        @js
        class Grandchild(Child):
            factor: ClassVar[int] = 7
        def main():
            print(Child(2, 1).value, Grandchild(2, 1).value)
        main()
    ''')


def assert_host_semantics(source, host, output):
    with compile_source(source) as compilation:
        actual = Node().run_javascript(host + compilation.javascript + '\n__pyjsEntry__.main();')
    expected = run_python(source)
    assert expected.returncode == actual.returncode == 0
    assert expected.stderr == actual.stderr == ''
    assert expected.stdout == actual.stdout == output


@pytest.mark.parametrize("base,annotation", [("", "Host | Local"), ("", "Local | Host"), ("Host", "Host")])
@pytest.mark.parametrize("arguments", ["data, '?'", "data=data, suffix='?'", "suffix='?', data=data"])
def test_virtual_host_iteration_belongs_to_selected_method(base, annotation, arguments):
    source = f'''
        from collections.abc import Iterable
        from pyjs import js
        @js.native
        class Host:
            def render(self, data: Iterable[str], suffix: str) -> str:
                return ''.join(data) + suffix
        @js
        class Local({base}):
            def render(self, data: Iterable[str], suffix: str = '!') -> str:
                return ''.join(data) + ''.join(data) + suffix
        @js
        def check(value: {annotation}):
            data = {{'a': 1}}
            print(value.render({arguments}))
        def main():
            check(Local())
            check(Host())
        main()
    '''
    host = "globalThis.Host = class { render(data, suffix) { return [...data].join('') + suffix; } };"
    same_arity = source.replace(" = '!'", "")
    for program in (source, same_arity.replace("{'a': 1}", "['a']")):
        assert_host_semantics(program, host, 'aa?\na?\n')

    with pytest.raises(CompilationError, match="incompatible iterable conversions") as error:
        with compile_source(same_arity):
            pass
    assert error.value.diagnostic.code == "PYJS2001"
    assert error.value.text.strip() == f"print(value.render({arguments}))"


@pytest.mark.parametrize("base,annotation", [("", "Host | Local"), ("", "Local | Host"), ("Host", "Host")])
@pytest.mark.parametrize("arguments", [
    "*pair", "['a'], *tail", "*head, ['b']", "*head, *tail", "*head, right=pair[1]",
])
def test_virtual_host_iterable_unpacking(base, annotation, arguments):
    source = f'''
        from collections.abc import Iterable
        from pyjs import js
        @js.native
        class Host:
            def combine(self, left: Iterable[str], right: Iterable[str]) -> str:
                return ''.join(left) + ':' + ''.join(right)
        @js
        class Local({base}):
            def combine(self, left: Iterable[str], right: Iterable[str]) -> str:
                return ''.join(left) + ''.join(left) + ':' + ''.join(right) + ''.join(right)
        @js
        def check(value: {annotation}):
            pair = [['a'], ['b']]
            head = (pair[0],)
            tail = [pair[1]]
            print(value.combine({arguments}))
        def main():
            check(Local())
            check(Host())
        main()
    '''
    host = """globalThis.Host = class {
        combine(left, right) { return [...left].join('') + ':' + [...right].join(''); }
    };"""
    assert_host_semantics(source, host, 'aa:bb\na:b\n')

    mappings = source.replace("[['a'], ['b']]", "[{'a': 1}, {'b': 2}]")
    with pytest.raises(CompilationError, match="incompatible iterable conversions") as error:
        with compile_source(mappings):
            pass
    assert error.value.diagnostic.code == "PYJS2001"
    assert error.value.text.strip() == f"print(value.combine({arguments}))"
    if arguments == "*pair":
        for erased in ("pair: list[object] = [{'a': 1}, {'b': 2}]",
                       "pair: tuple[object, object] = ({'a': 1}, {'b': 2})"):
            with pytest.raises(CompilationError, match="incompatible iterable conversions"):
                with compile_source(source.replace("pair = [['a'], ['b']]", erased)):
                    pass


@pytest.mark.parametrize("base,annotation", [("", "Host | Local"), ("", "Local | Host"), ("Host", "Host")])
def test_virtual_host_mapping_outside_iterable_slot(base, annotation):
    source = '''
        from collections.abc import Iterable
        from pyjs import js
        @js.native
        class Host:
            def render(self, meta: dict[str, str], labels: Iterable[str]) -> str:
                return meta['name'] + ''.join(labels)
        @js
        class Local:
            def render(self, meta: dict[str, str], labels: Iterable[str]) -> str:
                return meta['name'] + ''.join(labels) + ''.join(labels)
        @js
        def check(value: Host | Local):
            meta = {'name': 'a'}
            labels = ['b']
            head = [meta]
            tail = [labels]
            pair = (meta, labels)
            print(value.render(meta, *tail))
            print(value.render(*head, labels))
            print(value.render(*pair))
            print(value.render(*[meta, labels]))
            print(value.render(*[meta], *[labels]))
            print(value.render(*[meta, *[labels]]))
            print(value.render(*head, labels=labels))
            print(value.render(*(), labels=labels, meta=meta))
        def main():
            check(Local())
            check(Host())
        main()
    '''
    source = source.replace("class Local:", f"class Local({base}):").replace("Host | Local", annotation)
    host = """globalThis.Host = class {
        render(meta, labels) { return meta.get('name') + [...labels].join(''); }
    };"""
    assert_host_semantics(source, host, 'abb\n' * 8 + 'ab\n' * 8)
    for conflict in ("*head, *tail", "*[meta, meta]", "*[meta], labels=meta"):
        with pytest.raises(CompilationError, match="incompatible iterable conversions"):
            with compile_source(source.replace("*pair", conflict)):
                pass


@pytest.mark.parametrize("base,annotation", [("", "Host | Local"), ("", "Local | Host"), ("Host", "Host")])
@pytest.mark.parametrize("named", [False, True])
def test_virtual_host_mapping_after_last_spread(base, annotation, named):
    end = ", end: str" if named else ""
    suffix = " + end" if named else ""
    keyword = ", end='!'" if named else ""
    source = f'''
        from collections.abc import Iterable
        from pyjs import js
        @js.native
        class Host:
            def render(self, labels: Iterable[str], meta: dict[str, str]{end}) -> str:
                return ''.join(labels) + meta['name']{suffix}
        @js
        class Local({base}):
            def render(self, labels: Iterable[str], meta: dict[str, str]{end}) -> str:
                return ''.join(labels) + ''.join(labels) + meta['name']{suffix}
        @js
        def check(value: {annotation}, items: list[list[str]], more: list[list[str]]):
            meta = {{'name': 'b'}}
            print(value.render(*items, meta{keyword}))
            print(value.render(*items, *(meta,){keyword}))
            print(value.render(*[*items, meta]{keyword}))
            print(value.render(*more, *items, *(meta,){keyword}))
        def main():
            check(Local(), [['a']], [])
            check(Host(), [['a']], [])
        main()
    '''
    host = """globalThis.Host = class {
        render(labels, meta, end = '') { return [...labels].join('') + meta.get('name') + end; }
    };"""
    ending = '!\n' if named else '\n'
    assert_host_semantics(source, host, ('aab' + ending) * 4 + ('ab' + ending) * 4)
    # A later pack could supply the dictionary itself, moving meta to slot 0.
    conflict = source.replace("*items, meta", "*more, meta, *list([meta])", 1)
    with pytest.raises(CompilationError, match="incompatible iterable conversions"):
        with compile_source(conflict):
            pass


def test_starred_method_consumes_a_lone_pack_after_required_keywords():
    assert_semantics('''
        import asyncio
        from pyjs import js

        @js
        class Pair:
            def show(self, first: int, last: int, suffix: str = "!"):
                print(first, last, suffix)

        @js
        def change(items: list[int]) -> int:
            items[0] = 2
            return 3

        @js
        async def later(items: list[int]) -> int:
            return change(items)

        @js
        async def main() -> None:
            pair = Pair()
            items = [1]
            pair.show(*items, *(), last=change(items))
            items[0] = 1
            pair.show(*items, suffix="?", last=await later(items))
            items.append(4)
            try:
                pair.show(*items, last=change(items))
            except TypeError:
                print("duplicate")

        asyncio.run(main())
    ''')


def test_virtual_override_super_call_uses_declared_method():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, value: int) -> int:
                return value
        @js
        class Child(Base):
            def total(self, value: int = 7) -> int:
                return super().total(value) * 10
        @js
        def update(value: Base):
            print(value.total(2))
        def main():
            update(Child())
        main()
    ''')


def test_inline_super_uses_child_instance_without_capturing_a_super_proxy():
    assert_semantics('''
        import asyncio
        from collections.abc import Callable
        from pyjs import js

        @js
        class Base:
            def __init__(self, n: int):
                self.n = n

            @js.inline("Math.max({_args_joined}, {extra})")
            def largest(self, *items: int, extra: int) -> int:
                return max((*items, extra))

            @js.inline("() => {self}.n")
            def reader(self) -> Callable[[], int]:
                return lambda: self.n

        @js
        class Child(Base):
            def largest(self, *items: int, extra: int) -> int:
                return 42

            def check(self, items: list[int]) -> int:
                return super().largest(*items, extra=5)

            async def later(self, items: list[int]) -> None:
                read = super().reader()
                self.n = super().largest(10, *items, extra=5)
                print(read())

        @js
        async def main() -> None:
            child = Child(3)
            print(child.check([2, 9]))
            await child.later([2, 9])

        asyncio.run(main())
    ''')


def test_inline_super_forwards_and_binds_the_instance_to_runtime_helpers():
    assert_semantics('''
        from pyjs import js

        @js
        def increment(item: "Base", n: int) -> int:
            item.total += n
            return item.total

        @js
        class Base:
            def __init__(self):
                self.total = 1

            @js.inline(call=increment)
            def add(self, n: int) -> int:
                return increment(self, n)

            add.value(increment)

        @js
        class Child(Base):
            def check(self) -> int:
                callback = super().add
                return super().add(4) + callback(5) + self.total

        def main() -> None:
            print(Child().check())
        main()
    ''')


def test_inline_static_super_before_parent_initialization():
    assert_semantics('''
        from pyjs import js

        @js
        class Base:
            def __init__(self, value: int):
                self.value = value

            @staticmethod
            @js.inline("Math.max({_args_joined}, {extra})")
            def largest(*items: int, extra: int) -> int:
                return max((*items, extra))

        @js
        class Child(Base):
            def __init__(self, items: list[int]):
                super().__init__(super().largest(*items, extra=5))

        def main() -> None:
            print(Child([2, 9]).value)
        main()
    ''')


def test_shadowed_super_evaluates_receiver_for_inline_direct_and_bound_calls():
    assert_semantics('''
        from pyjs import js

        @js
        class Number:
            @js.inline("Math.max({_args_joined}, {extra})")
            def largest(self, *items: int, extra: int) -> int:
                return max((*items, extra))

            def twice(self, n: int) -> int:
                return n * 2

        @js
        class Offset(Number):
            def twice(self, n: int) -> int:
                return n * 2 + 1

        @js
        def super(fail: bool) -> Number:
            print("receiver")
            if fail:
                raise ValueError("stop")
            return Offset()

        @js
        def keyword() -> int:
            print("keyword")
            return 5

        def main() -> None:
            items = [2, 9]
            for fail in [True, False]:
                try:
                    print(super(fail).largest(*items, extra=keyword()))
                except ValueError:
                    print("caught")
            print(super(False).twice(3))
            double = super(False).twice
            print(double(4))
        main()
    ''')


@pytest.mark.parametrize("signature", ["value: Base | Other", "value: Other | Base"])
def test_virtual_override_union_receivers(signature):
    assert_semantics(f'''
        from pyjs import js
        @js
        class Base:
            def total(self, value: int) -> int:
                return value
        @js
        class Child(Base):
            def total(self, value: int = 7) -> int:
                return value * 10
        @js
        class Other:
            def total(self, value: int) -> int:
                return value * 100
        @js
        def update({signature}):
            print(value.total(2))
        def main():
            update(Base())
            update(Child())
            update(Other())
        main()
    ''')


def test_virtual_override_specialized_generic_receiver():
    assert_semantics('''
        from pyjs import js
        @js
        class Base[T]:
            def total(self, value: T) -> T:
                return value
        @js
        class Child(Base[int]):
            def total(self, amount: int = 7) -> int:
                return amount * 10
        @js
        def update(value: Base[int]):
            print(value.total(2))
        def main():
            update(Base[int]())
            update(Child())
        main()
    ''')


@pytest.mark.parametrize("keywords", ["sample=2", ""])
@pytest.mark.parametrize("structural", [False, True])
def test_virtual_override_additional_keyword_only_defaults_preserve_call_layout(keywords, structural):
    assert_semantics(f'''
        from pyjs import js
        @js
        class Observer:
            {"__pyjs_structural__ = True" if structural else "pass"}
            def updated(self, value: int, *, sample: int = 1) -> int:
                return value + sample
        @js
        class Recorder{'' if structural else '(Observer)'}:
            def updated(self, value: int, *, sample: int = 1,
                        capture: bool = True, extra: int = 3) -> int:
                return value + sample + (extra if capture else 0)
        @js
        def update(observer: Observer):
            print(observer.updated(4, {keywords}))
        def main():
            update(Observer())
            update(Recorder())
        main()
    ''')


def test_virtual_override_varargs_options_slot_change_still_diagnoses():
    source = '''
        from pyjs import js
        @js
        class Base:
            def total(self, *values: int) -> int:
                return sum(values)
        @js
        class Child(Base):
            def total(self, *values: int, offset: int = 3) -> int:
                return sum(values) + offset
        @js
        def update(value: Base):
            print(value.total(2, 3))
        def main():
            update(Child())
    '''
    with pytest.raises(CompilationError, match="require fixed ordinary parameters"):
        with compile_source(source):
            pass


@pytest.mark.parametrize("extension, result", [
    ("", "0"),
    (", *, bonus: int = 3", "bonus * 10000"),
    (", *rest: int", "len(rest)"),
    (", **options: int", "len(options)"),
])
def test_virtual_override_unused_trailing_defaults_keep_compatible_siblings(extension, result):
    assert_semantics(f'''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 1) -> int:
                return first + second
        @js
        class Extra(Base):
            def total(self, first: int, second: int = 1, third: int = 2) -> int:
                return first + second * 10 + third * 100
        @js
        class Other(Base):
            def total(self, first: int, second: int = 1{extension}) -> int:
                return first + second * 1000 + {result}
        @js
        def update(value: Base):
            print(value.total(1))
            print(value.total(1, 2))
            print(value.total(1, second=4))
        def main():
            update(Base())
            update(Extra())
            update(Other())
        main()
    ''')


def test_virtual_override_omitted_renamed_option_keeps_runtime_default():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 1) -> int:
                return first + second
        @js
        class Child(Base):
            def total(self, first: int, amount: int = 3, **options: int) -> int:
                return first + amount + len(options)
        @js
        def update(value: Base):
            print(value.total(2))
        def main():
            update(Base())
            update(Child())
        main()
    ''')


def test_virtual_override_supplied_renamed_option_with_kwargs_still_diagnoses():
    source = '''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 1) -> int:
                return first + second
        @js
        class Child(Base):
            def total(self, first: int, amount: int = 3, **options: int) -> int:
                return first + amount + len(options)
        @js
        def update(value: Base):
            print(value.total(2, 4))
        def main():
            update(Child())
    '''
    with pytest.raises(CompilationError, match="require fixed ordinary parameters"):
        with compile_source(source):
            pass


def test_virtual_override_keyword_only_extension_reuses_existing_variadic_options_slot():
    assert_semantics('''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 1, *rest: int) -> int:
                return first + second + sum(rest)
        @js
        class Child(Base):
            def total(self, first: int, second: int = 1, *rest: int,
                      bonus: int = 3) -> int:
                return first + second * 10 + sum(rest) * 100 + bonus * 1000
        @js
        def update(value: Base):
            print(value.total(1))
            print(value.total(1, 2))
            print(value.total(1, 2, 3, 4))
        def main():
            update(Base())
            update(Child())
        main()
    ''')


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("raises", [False, True])
@pytest.mark.parametrize("second_default", ["", " = 1"])
@pytest.mark.parametrize("extension", ["", ", *, bonus: int = 3", ", *rest: int", ", **options: int"])
def test_virtual_override_compatible_layout_preserves_keyword_order(extension, second_default, raises, asynchronous):
    async_def, awaited = ("async def ", "await ") if asynchronous else ("def ", "")
    assert_semantics(f'''
        from pyjs import js
        import asyncio
        @js
        class Base:
            def total(self, first: int, second: int{second_default}) -> int:
                return first + second
        @js
        class Extra(Base):
            def total(self, first: int, second: int{second_default}, third: int = 2) -> int:
                return first + second + third
        @js
        class Other(Base):
            def total(self, first: int, second: int{second_default}{extension}) -> int:
                return first + second * 10
        @js
        {async_def}receiver(value: Base) -> Base:
            print("receiver")
            return value
        @js
        {async_def}argument(value: int) -> int:
            print(value)
            if {raises} and value == 2:
                raise ValueError("stop")
            return value
        @js
        {async_def}update(value: Base):
            try:
                print(({awaited}receiver(value)).total(
                    second={awaited}argument(2), first={awaited}argument(1)))
            except ValueError:
                print("caught")
        {async_def}main():
            {awaited}update(Base())
            {awaited}update(Extra())
            {awaited}update(Other())
        {"asyncio.run(main())" if asynchronous else "main()"}
    ''')


@pytest.mark.parametrize("changed_arity", [False, True])
def test_virtual_override_source_body_uses_declared_argument_layout(changed_arity):
    source = f'''
        from pyjs import js
        @js
        class Base:
            def total(self, first: int, second: int = 1) -> int:
                return first + second
        @js
        class Extra(Base):
            def total(self, first: int, second: int = 1, third: int = 2) -> int:
                return first + second * 10 + third * 100
        @js
        class Source(Base):
            @js
            def total(self, first: int{' = 5' if changed_arity else ''}, second: int = 1) -> int:
                return first + second * 1000
            total.source("return first + second * 1000;")
        @js
        def argument(value: int) -> int:
            print(value)
            return value
        @js
        def update(value: Base):
            print(value.total(1), value.total(1, 2), value.total(1, second=4))
            print(value.total(second=argument(2), first=argument(1)))
        def main():
            update(Base())
            update(Extra())
            update(Source())
        main()
    '''
    if changed_arity:
        with pytest.raises(CompilationError, match="require fixed ordinary parameters"):
            with compile_source(source):
                pass
    else:
        assert_semantics(source)


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("arguments", [
    "second=argument(2), first=argument(1), z=argument(3), a=argument(4)",
    "first=argument(1), second=argument(2), z=argument(3), a=argument(4)",
    "z=argument(3), second=argument(2), third=argument(8), a=argument(4), first=argument(1)",
])
def test_virtual_override_preserves_kwargs_insertion_order(arguments, asynchronous):
    async_def, awaited = ("async def ", "await ") if asynchronous else ("def ", "")
    if asynchronous:
        arguments = arguments.replace("argument(", "await argument(")
    assert_semantics(f'''
        from pyjs import js
        import asyncio
        @js
        class Base:
            def total(self, first: int, second: int, **options: int) -> int:
                for key in options:
                    print(key, options[key])
                return first + second
        @js
        class Extra(Base):
            def total(self, first: int, second: int, third: int = 2,
                      **options: int) -> int:
                for key in options:
                    print(key, options[key])
                return first + second + third
        @js
        {async_def}argument(value: int) -> int:
            print("argument", value)
            return value
        @js
        {async_def}update(value: Base):
            print(value.total({arguments}))
        {async_def}main():
            {awaited}update(Base())
            {awaited}update(Extra())
        {"asyncio.run(main())" if asynchronous else "main()"}
    ''')
