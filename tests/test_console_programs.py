import json
import os
import queue
import select
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from textwrap import dedent, indent

import pytest

from pyjs.analysis.diagnostics import CompilationError
from pyjs.javascript.console import NodeConsole, node_console
from pyjs.javascript.source import compile_source
from pyjs.tooling.node import Node

ROOT = Path(__file__).resolve().parents[1]


def command(target, *args):
    if target == "jvm" and not shutil.which("java"):
        pytest.skip("JVM execution requires java on PATH")
    return [sys.executable, "-m", "pyjs", "--target", target, *args]


def run(argv, stdin=b"", *, cwd=None):
    return subprocess.run(argv, cwd=cwd, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                          input=stdin, capture_output=True, timeout=60)


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
def test_prompt_precedes_input_and_lines_are_not_lost(tmp_path, target):
    path = tmp_path / "game.py"
    path.write_text(dedent('''\
        def main() -> None:
            line = input("move: ")
            print(f"{line!r}", input(), input(), sep="|", end="!")
            try:
                input()
            except EOFError:
                print("EOF")
        if __name__ == "__main__":
            main()
    '''), encoding="utf-8")
    p = subprocess.Popen(command(target, str(path)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    first = queue.Queue()
    reader = threading.Thread(target=lambda: first.put(p.stdout.read(6)), daemon=True)
    reader.start()
    try:
        assert first.get(timeout=45) == b"move: "
        text = "l'été🙂"
        stdout, stderr = p.communicate((text + "\n\nlast").encode(), timeout=15)
        assert (p.returncode, stdout, stderr) == (0, (repr(text) + "||last!EOF\n").encode(), b"")
    finally:
        p.kill()
        p.wait()
        reader.join(timeout=2)


def test_verbose_listing_precedes_interactive_output_on_a_pipe(tmp_path):
    script = tmp_path / "echo.py"
    script.write_text('def main() -> None:\n    print(input("word>"))\n')
    result = run(command("js", "-v", script.name), b"pear\n", cwd=tmp_path)
    assert (result.returncode, result.stderr) == (0, b"")
    lines = result.stdout.splitlines()
    assert lines[0] == b"===== echo.js ====="
    assert lines[-1] == b"word>pear"


@pytest.mark.parametrize("target", ["js", "jvm", "native"])
def test_inclusive_random_and_invalid_bounds(tmp_path, target):
    path = tmp_path / "draw.py"
    path.write_text(dedent('''\
        import random
        from random import randint
        def main() -> str:
            assert randint(-42, -42) == -42
            for i in range(32):
                sample = random.randint(-8, -2)
                assert -8 <= sample <= -2
            try:
                randint(2, 1)
            except ValueError:
                return "ok"
            return "accepted empty range"
    '''), encoding="utf-8")
    result = run(command(target, str(path)))
    assert (result.returncode, result.stdout, result.stderr) == (0, b"ok", b"")


def test_javascript_randint_rejection_sampling_and_safe_limits():
    with compile_source(dedent("""\
        from random import randint
        from pyjs import int64

        def main(a: int, b: int) -> int:
            assert randint(True, True) == 1
            assert randint(int64(7), int64(7)) == 7
            return randint(a, b)
    """)) as compilation:
        script = compilation.javascript
    assert script.count("function randint(") == 1
    assert "invalid literal for int()" not in script
    result = Node().run_javascript(script + """
        let draws = [];
        crypto.getRandomValues = words => {
            if (!draws.length) throw Error("unexpected draw");
            words[0] = draws.shift();
            return words;
        };
        const draw = __pyjsEntry__.main;
        const bound = Number.MAX_SAFE_INTEGER;
        for (const [lo, hi, values] of [
            [-bound, bound, [0n]],
            [-bound, bound, [2n * BigInt(bound)]],
            [-8, -2, [6n]],
            [1, 10, [(1n << 62n) - 1n, 9n]],
            [42, 42, []]
        ]) {
            draws = values;
            console.log(draw(lo, hi));
            if (draws.length) throw Error("unused draw");
        }
        for (const [lo, hi] of [[4, 1], [0, bound + 1], [-bound - 1, 0]]) {
            try {
                draw(lo, hi);
                throw Error("expected rejection");
            } catch (error) {
                if (!(error instanceof RangeError)) throw error;
                console.log(error.message);
            }
        }
    """)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "-9007199254740991", "9007199254740991", "-2", "10", "42",
        "empty range for randint()",
        "randint bounds must be safe integers",
        "randint bounds must be safe integers",
    ]


def test_randint_accepts_booleans_widened_to_integers():
    result = run(command("js", "-c", dedent("""\
        from pyjs import js
        from random import randint

        @js
        def draw(bound: int) -> int:
            return randint(bound, bound)

        @js
        def keyword(bound: bool | int) -> int:
            return randint(b=bound, a=bound)

        def main() -> None:
            print(draw(True), draw(False), keyword(True), keyword(2))
    """)))
    assert (result.returncode, result.stdout, result.stderr) == (0, b"1 0 1 2\n", b"")


def test_node_module_and_script_resolve_absolute_imports_like_python(tmp_path):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").touch()
    for folder, label in [(tmp_path, "global"), (package, "local")]:
        (folder / "sibling.py").write_text(
            f"from pyjs import js\n@js\ndef label() -> str: return '{label}'\n"
        )
    script = package / "__main__.py"
    script.write_text("from sibling import label\ndef main() -> None: print(label())\n"
                      "if __name__ == '__main__': main()\n")
    for args in (["-m", "pkg"], ["-m", "pkg.__main__"], [str(script)]):
        expected = run([sys.executable, *args], cwd=tmp_path)
        actual = run(command("js", *args), cwd=tmp_path)
        assert expected.returncode == 0
        assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout.replace(b"\r\n", b"\n"), b"")


def test_native_command_input_is_only_read_at_runtime():
    source = "def main() -> None:\n    print(input('read>'))\nmain()"
    result = run(command("native", "-c", source), b"one\ntwo\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"read>one\n", b"")


@pytest.mark.parametrize("target", ["jvm", "native"])
def test_entry_is_named_and_not_invoked_at_compile_time(tmp_path, target):
    path = tmp_path / "entries.py"
    path.write_text("def main() -> None: print('wrong')\ndef play() -> int:\n"
                    "    print('once')\n    return 7\nmain()\n"
                    "if __name__ == '__main__': main()\n", encoding="utf-8")
    result = run(command(target, "--entry", "play", str(path)))
    assert (result.returncode, result.stdout, result.stderr) == (7, b"once\n", b"")
    output = tmp_path / ("game.jar" if target == "jvm" else "game.exe")
    build = run([sys.executable, "-m", "pyjs", "build", "--target", target, "--entry", "play", str(path), "-o", str(output)])
    assert (build.returncode, build.stdout.decode().splitlines(), build.stderr) == (0, [f"Wrote {output}"], b"")
    result = run(["java", "-Xverify:all", "-jar", output] if target == "jvm" else [output])
    assert (result.returncode, result.stdout, result.stderr) == (7, b"once\n", b"")
    result = run(command(target, "--entry", "absent", str(path)))
    assert result.returncode == 2 and b"absent" in result.stderr


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
@pytest.mark.parametrize("launcher,expected", [
    ("", b"inside\nresult"), ("main()", b"inside\n"),
    ("if __name__ == '__main__': print('Python only')", b"inside\nresult"),
    ("if __name__ == '__main__': print(main())", b"inside\nresult\n"),
    ("main()\nif __name__ == '__main__': main()", b"inside\ninside\n"),
    ("print(\n    main()\n); main()", b"inside\nresult\ninside\n"),
])
def test_file_launcher_preserves_explicit_calls(tmp_path, target, launcher, expected):
    path = tmp_path / "cli.py"
    path.write_text("def main() -> str:\n    print('inside')\n    return 'result'\n" + launcher)
    result = run(command(target, str(path)))
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, b"")


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
@pytest.mark.parametrize("launcher", ["print(main())", "print(main(), flush=True)",
                                      "if __name__ == '__main__': print(main(), end='!', flush=True)"])
def test_printed_entry_result_is_not_an_exit_status(tmp_path, target, launcher):
    script = tmp_path / "status.py"
    script.write_text("def main() -> int:\n    print('body')\n    return 7\n" + launcher)
    expected = run([sys.executable, str(script)])
    actual = run(command(target, str(script)))
    assert (actual.returncode, actual.stdout, actual.stderr) == (
        expected.returncode, expected.stdout.replace(b"\r\n", b"\n"), expected.stderr,
    )


@pytest.mark.parametrize("target", ["native", "jvm"])
def test_printed_launch_runs_only_in_the_built_program(tmp_path, target):
    if target == "jvm" and not shutil.which("java"):
        pytest.skip("JVM execution requires java on PATH")
    script = tmp_path / "entry.py"
    script.write_text("def main() -> int:\n    print('body')\n    return 7\n"
                      "print('result', main(), sep=':', flush=True)\n")
    artifact = tmp_path / ("entry.jar" if target == "jvm" else "entry.exe" if os.name == "nt" else "entry")
    result = run([sys.executable, "-m", "pyjs", "build", "--target", target, str(script), "-o", str(artifact)])
    assert result.returncode == 0, result.stderr
    assert not result.stderr and b"body" not in result.stdout
    launch = ["java", "-Xverify:all", "-jar"] if target == "jvm" else []
    result = run([*launch, str(artifact)])
    assert (result.returncode, result.stdout, result.stderr) == (0, b"body\nresult:7\n", b"")


@pytest.mark.parametrize("target", ["native", "jvm"])
def test_selected_entry_named_print_is_not_a_builtin_call(tmp_path, target):
    script = tmp_path / "named.py"
    script.write_text("def print() -> str: return input('named>')\nprint()\n")
    result = run(command(target, "--entry", "print", str(script)), b"once\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"named>", b"")


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
def test_mixed_main_guard_does_not_silently_drop_statements(tmp_path, target):
    script = tmp_path / "mixed.py"
    script.write_text("def main() -> int: return 3\n"
                      "if __name__ == '__main__':\n    print('before')\n    main()\n")
    result = run(command(target, str(script)))
    assert result.returncode == 2 and not result.stdout
    assert b"mixed.py:2: move additional main guard statements into main()" in result.stderr


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
@pytest.mark.parametrize("driver,status", [
    ("sys.exit(main())", 4),
    ("raise SystemExit(main())", 4),
    ("try:\n        main()\n    except KeyboardInterrupt:\n        pass", 0),
])
def test_python_guard_drivers_leave_the_named_entry_in_charge(tmp_path, target, driver, status):
    script = tmp_path / "driver.py"
    script.write_text("import sys\n"
                      "def main() -> int:\n    print('body')\n"
                      f"    return {status}\n"
                      f"if __name__ == '__main__':\n    {driver}\n")
    expected = run([sys.executable, str(script)])
    actual = run(command(target, str(script)))
    assert expected.returncode == status
    assert (actual.returncode, actual.stdout, actual.stderr) == (
        status, expected.stdout.replace(b"\r\n", b"\n"), b"",
    )


@pytest.mark.parametrize("statement, greeting", [
    ('print("ready")', b"ready\n"),
    ('print("ready", end=": ")', b"ready: "),
])
def test_node_writer_precedes_module_initializers(tmp_path, statement, greeting):
    script = tmp_path / "client.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Client:
            def __init__(self, label: str):
                self.label = label
                {statement}

        client = Client("user>")

        def main() -> None:
            print(input(client.label))
    """))
    target = tmp_path / "client.cjs"
    build = run([sys.executable, "-m", "pyjs", "build", "--target", "node",
                 "client:main", "-o", str(target)], cwd=tmp_path)
    assert build.returncode == 0, build.stderr
    node = str(Node().executable)
    required = run([node, "-e", "require(process.argv[1])", str(target)])
    assert (required.returncode, required.stdout, required.stderr) == (0, greeting, b"")
    expected = greeting + b"user>Alex\n"
    direct = run([node, str(target)], b"Alex\n")
    assert (direct.returncode, direct.stdout, direct.stderr) == (0, expected, b"")
    cli = run(command("js", str(script)), b"Alex\n")
    assert (cli.returncode, cli.stderr) == (0, b"")
    # Python also runs the constructor at compile time. Its buffered
    # greeting can flush on either side of the Node subprocess.
    assert expected in cli.stdout


def test_node_can_run_an_async_entry_with_a_python_driver(tmp_path):
    script = tmp_path / "driver.py"
    script.write_text("import asyncio\n"
                      "async def main() -> None: print('async body')\n"
                      "if __name__ == '__main__': asyncio.run(main())\n")
    result = run(command("js", str(script)))
    assert (result.returncode, result.stdout, result.stderr) == (0, b"async body\n", b"")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="uses a bounded Linux pipe")
@pytest.mark.parametrize("label", [
    'print(prefix, Reply(), sep=": ")',
    'print(prefix, end=": ")\nprint(Reply())',
    'print(prefix)\nprint(Reply())',
])
def test_node_input_after_backpressured_output(tmp_path, label):
    script = tmp_path / "pipe_output.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Reply:
            def __str__(self) -> str:
                return input("name>")

        def main() -> None:
            prefix = "abc雪" * 32768
{indent(label, " " * 12)}

        if __name__ == "__main__":
            main()
    """), encoding="utf-8")
    data = "α\n".encode()
    expected = run([sys.executable, str(script)], data)
    assert expected.returncode == 0 and expected.stdout.endswith("name>α\n".encode())
    with subprocess.Popen(command("js", str(script)), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, pipesize=4096, env=dict(os.environ, PYTHONPATH=str(ROOT))) as proc:
        try:
            proc.stdin.write(data)
            proc.stdin.flush()
            assert select.select([proc.stdout], [], [], 30)[0]
            # Leave the pipe full when the renderer reaches input().
            time.sleep(0.12)
            stdout, stderr = proc.communicate(timeout=15)
            assert (proc.returncode, stderr) == (0, b"")
            assert stdout == expected.stdout
        finally:
            proc.kill()


def test_node_print_writes_prefix_before_rendering_the_next_value(tmp_path):
    script = tmp_path / "prompt.py"
    script.write_text(dedent("""\
        from pyjs import js

        @js
        class Reply:
            def __str__(self) -> str:
                return input("name>")

        @js
        def option() -> bool:
            print("options")
            return True

        def main() -> None:
            __pyjsConsole = "Player"
            print(__pyjsConsole, Reply(), sep=": ", end="!", flush=option())
            print("Argument", input("next>"))
            try:
                print(*[Reply(), Reply()])
            except EOFError:
                print("cancelled")

        if __name__ == "__main__":
            main()
    """))
    lines = b"A\nB\nC\n"
    reference = run([sys.executable, str(script)], lines)
    result = run(command("js", str(script)), lines)
    assert (reference.returncode, reference.stdout.splitlines(), reference.stderr) == (
        0, [b"options", b"Player: name>A!next>Argument B", b"name>C name>cancelled"], b""
    )
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
        0, reference.stdout.splitlines(), b""
    )


def test_node_print_does_not_consume_a_sole_generator_before_failing_flush(tmp_path):
    script = tmp_path / "order.py"
    script.write_text(dedent("""\
        from pyjs import js

        @js
        def stop() -> bool:
            raise ValueError("stop")

        def main() -> None:
            try:
                print(*(input("skip>") for i in range(1)), flush=stop())
            except ValueError:
                print("caught")
            try:
                print("first", *(input("read>") for i in range(1)), flush=stop())
            except ValueError:
                print("caught")
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    lines = b"A\nB\n"
    reference = run([sys.executable, str(script)], lines)
    result = run(command("js", str(script)), lines)
    assert (reference.returncode, reference.stdout.splitlines(), reference.stderr) == (
        0, [b"caught", b"read>caught", b"next>B"], b""
    )
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
        0, reference.stdout.splitlines(), b""
    )


def test_node_print_treats_callable_record_fields_as_data(tmp_path):
    script = tmp_path / "fields.py"
    script.write_text(dedent("""\
        from collections.abc import Callable
        from typing import TypedDict
        from pyjs import js

        class Row(TypedDict):
            __str__: Callable[[], str]
            __repr__: Callable[[], str]
            score: int

        @js
        def read() -> str:
            return input("unexpected>")

        @js
        def show(value: object) -> None:
            print(1, value)
            print(2, [value])

        def main() -> None:
            row: Row = {"__str__": read, "__repr__": read, "score": 42}
            show(row)
            print(input("expected>"))

        if __name__ == "__main__":
            main()
    """))
    for command_line in ([sys.executable, str(script)], command("js", str(script))):
        result = run(command_line, b"A\nB\nC\n")
        assert (result.returncode, result.stderr) == (0, b"")
        assert result.stdout.count(b"'score': 42") == 2
        assert result.stdout.count(b"<function read") == 4
        assert b"unexpected>" not in result.stdout
        assert result.stdout.splitlines()[-1] == b"expected>A"


def test_node_print_does_not_invoke_instance_to_string_fields(tmp_path):
    script = tmp_path / "labels.py"
    script.write_text(dedent("""\
        from collections.abc import Callable
        from pyjs import js

        @js
        class Label:
            def __init__(self, text: str | Callable[[], str]):
                self.toString = text

        @js
        def read() -> str:
            return input("unexpected>")

        def main() -> None:
            print(Label(read))
            print(input("expected>"))
            print("nested", [Label("title")])

        if __name__ == "__main__":
            main()
    """))
    result = run(command("js", str(script)), b"A\nB\n")
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout.splitlines() == [
        b"<Label object>", b"expected>A", b"nested [<Label object>]",
    ]


@pytest.mark.parametrize("storage, method, body", [
    ("Base", "__str__", "print(holder.item)"),
    ("Child | Sibling", "__str__", "print(*[holder.item])"),
    ("Base | None", "__repr__", "print([holder.item])"),
    ("object", "__str__", "print(holder.item)"),
    ("Base", "__str__", "items = [holder.item]\nprint(*items)"),
    ("Base", "__str__", "items: list[Base] = []\nitems.append(holder.item)\nprint(*items)"),
    ("Base", "__str__", "items: list[Base] = [holder.item]\nprint(items.pop())"),
    ("Base", "__str__", "print([holder.item][0])"),
    ("Base", "__str__", "value, count = holder.item, 42\nprint(value)"),
    ("Base", "__str__", "value = other = holder.item\nprint(value)"),
    ("Base", "__str__", "value: Base = Child()\nif replace:\n    value = holder.item\nprint(value)"),
    ("Base", "__str__", "value: Base = Child()\nvalue = holder.item\nprint(value)"),
    ("Child | Sibling", "__str__", "value: Child | Sibling = Child()\nif isinstance(value, Child):\n    value = holder.item\n    print(value)"),
    ("Child | Sibling", "__str__", "value: Child | Sibling = Child()\nassert isinstance(value, Child)\nvalue = holder.item\nemit(value)"),
    ("Base", "__str__", "for value in [holder.item]:\n    print(value)"),
    ("Child | Sibling", "__str__", "value: Child | Sibling = Child()\nfor value in [holder.item]:\n    print(value)"),
    ("Child | Sibling", "__str__", "value: Child | Sibling = Child()\nitems = [holder.item]\nfor value in items:\n    pass\nprint(value)"),
    ("Base", "__str__", "emit(holder.item)"),
    ("Base", "__str__", "get = lambda: holder.item\nprint(get())"),
    ("Base", "__str__", "print(holder.item.me())"),
    ("Base", "__str__", "send(emit, holder.item)"),
    ("Base", "__str__", "write(Printer(), holder.item)"),
    ("Base", "__str__", "spread(*[holder.item])"),
    ("Base", "__str__", "relay = Relay()\nrelay.value = holder.item\nprint(relay.inner)"),
    ("Base", "__str__", "relay = Relay()\nrelay.inner = holder.item\nprint(relay.value)"),
    ("Base", "__str__", "items: list[Base] = []\nadd(items, holder.item)\nprint(*items)"),
    ("Base", "__str__", "items: list[Base] = []\nother = items\nother.append(holder.item)\nprint(*items)"),
    ("Base", "__repr__", "items = [holder.item]\nprint(list(items))"),
    ("Base", "__repr__", "items = [holder.item]\nprint(repr(list(items)))"),
])
def test_node_print_replaced_field_keeps_runtime_override(tmp_path, storage, method, body):
    script = tmp_path / "replacement.py"
    script.write_text(dedent(f"""\
        from typing import Callable, Self

        from pyjs import js

        @js
        class Base:
            def {method}(self) -> str:
                return "base"

            def me(self) -> Self:
                return self

        @js
        class Child(Base):
            pass

        @js
        class Sibling(Base):
            def {method}(self) -> str:
                return input("sibling>")

        @js
        class Holder:
            def __init__(self, item: {storage}):
                self.item = item

            def reset(self) -> None:
                self.item = Sibling()

        @js
        def emit(value: Base) -> None:
            print(value)

        @js
        def send(callback: Callable[[Base], None], value: Base) -> None:
            callback(value)

        @js
        def spread(*args: Base) -> None:
            print(*args)

        @js
        def add(items: list[Base], value: Base) -> None:
            items.append(value)

        @js
        class Writer:
            def emit(self, value: Base) -> None:
                pass

        @js
        class Printer(Writer):
            def emit(self, value: Base) -> None:
                print(value)

        @js
        def write(writer: Writer, value: Base) -> None:
            writer.emit(value)

        @js
        class Relay:
            def __init__(self):
                self.inner: Base = Child()

            @property
            def value(self) -> Base:
                return self.inner

            @value.setter
            def value(self, item: Base) -> None:
                self.inner = item

        @js
        def show(holder: Holder, replace: bool) -> None:
            if isinstance(holder.item, Child):
                if replace:
                    holder.reset()
{indent(body, " " * 16)}

        def main() -> None:
            show(Holder(Child()), True)
            show(Holder(Child()), False)
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    lines = b"A\nB\n"
    output = (["sibling>[A]", "[base]", "next>B"] if method == "__repr__"
              else ["sibling>A", "base", "next>B"])
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, lines)
        assert (result.returncode, result.stderr) == (0, b"")
        assert result.stdout.decode().splitlines() == output


@pytest.mark.parametrize("storage", ["Child | Sibling", "object"])
@pytest.mark.parametrize("write", [
    "holder.swap()",
    "holder.set(factory.get())",
    "holder.set(Child())\nsend(holder.set, Sibling())",
    "holder.set(Child())\nwrite(holder, Sibling())",
    "holder.set(Child())\nwrite_bound(holder, Sibling())",
    "item: {storage} = Child()\nitems: list[{storage}] = [Sibling()]\nfor item in items:\n    holder.set(item)",
])
def test_node_print_replacement_keeps_all_possible_writes(tmp_path, storage, write):
    script = tmp_path / "writes.py"
    script.write_text(dedent(f"""\
        from typing import Callable

        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "base"

        @js
        class Child(Base):
            pass

        @js
        class Sibling(Base):
            def __str__(self) -> str:
                return input("sibling>")

        @js
        class Factory:
            def get(self) -> {storage}:
                return Child()

        @js
        class Derived(Factory):
            def get(self) -> {storage}:
                return Sibling()

        @js
        class Holder:
            def __init__(self, value: {storage}):
                self.item = value
                self.spare: {storage} = Sibling()

            def swap(self) -> None:
                self.item = self.spare
                self.spare = Child()

            def set(self, value: {storage}) -> None:
                self.item = value

        @js
        def send(setter: Callable[[{storage}], None], value: {storage}) -> None:
            setter(value)

        @js
        class Other:
            def set(self, value: {storage}) -> None:
                pass

        @js
        def write(target: Other | Holder, value: Sibling) -> None:
            target.set(value)

        @js
        def write_bound(target: Other | Holder, value: Sibling) -> None:
            send(target.set, value)

        @js
        def show(holder: Holder, factory: Factory) -> None:
            if isinstance(holder.item, Child):
{indent(write.format(storage=storage), " " * 16)}
                print(holder.item)

        def main() -> None:
            show(Holder(Child()), Derived())
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stderr) == (0, b"")
        assert result.stdout.splitlines() == [b"sibling>A", b"next>B"]


@pytest.mark.parametrize("storage", ["Child | list[Sibling]", "object"])
def test_node_replacement_container_keeps_element_repr(tmp_path, storage):
    script = tmp_path / "container.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Child:
            def __str__(self) -> str:
                return "child"

        @js
        class Sibling:
            def __str__(self) -> str:
                return "wrong"

            def __repr__(self) -> str:
                return input("item>")

        @js
        class Holder:
            def __init__(self, item: {storage}):
                self.item = item

            def replace(self, item: {storage}) -> None:
                self.item = item

        @js
        def show(holder: Holder) -> None:
            if isinstance(holder.item, Child):
                holder.replace([Sibling()])
                print(holder.item)
                print(input("next>"))

        def main() -> None:
            show(Holder(Child()))

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stderr) == (0, b"")
        assert result.stdout.splitlines() == [b"item>[A]", b"next>B"]


@pytest.mark.parametrize("method", ["__str__", "__repr__"])
def test_node_print_class_does_not_call_its_static_methods(tmp_path, method):
    script = tmp_path / "prices.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Price:
            @staticmethod
            def {method}() -> str:
                return input("price>")

        @js
        def show(value: type[Price] | str):
            print("mixed", value)

        def main() -> None:
            print(Price)
            print("type", Price)
            show(Price)
            show("ok")
            print("nested", [Price])
            print(Price.{method}())
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    lines = b"A\nB\nC\nD\nE\n"
    expected = run([sys.executable, str(script)], lines)
    result = run(command("js", str(script)), lines)
    assert (expected.returncode, expected.stderr) == (0, b"")
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout.splitlines() == expected.stdout.replace(
        b"<class '__main__.Price'>", b"<class 'Price'>"
    ).splitlines()
    assert result.stdout.splitlines()[-2:] == [b"price>A", b"next>B"]


@pytest.mark.parametrize("expression", ["Price", '"type", *[cls]', "*[cls]"])
def test_node_print_class_without_explicit_method_calls(tmp_path, expression):
    script = tmp_path / "alias.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Price:
            @staticmethod
            def __str__() -> str:
                return input("unexpected>")

        @js
        class Label:
            def __str__(self) -> str:
                return "ordinary"

        def main() -> None:
            cls = Price
            print({expression})
            print("item", *[Label()])
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    line = "雪\n".encode()
    expected = run([sys.executable, str(script)], line)
    result = run(command("js", str(script)), line)
    assert (expected.returncode, expected.stderr) == (0, b"")
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout.splitlines() == expected.stdout.replace(
        b"<class '__main__.Price'>", b"<class 'Price'>"
    ).splitlines()


def test_node_printed_entries_do_not_interpret_input_as_format_directives(tmp_path):
    script = tmp_path / "values.py"
    script.write_text("def main() -> str: return input()\n"
                      "if __name__ == '__main__': print(main(), main())\n")
    result = run(command("js", str(script)), b"%s\nfruit\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"%s fruit\n", b"")


@pytest.mark.parametrize("body", ["return input()", "read = input\n    return read('> ')"])
def test_browser_input_reports_host_boundary(body):
    with pytest.raises(CompilationError, match="browser builds have no standard input") as error:
        compile_source(f"def main() -> str:\n    {body}", filename="game.py")
    assert (error.value.filename, error.value.lineno) == ("game.py", 2)


@pytest.mark.parametrize("statement", ["print(alias)", "alias.show()"])
def test_browser_ignores_terminal_override_on_a_distinct_exact_receiver(statement):
    source = dedent(f'''\
        from pyjs import js
        @js
        class Label:
            def __str__(self) -> str:
                return 'ready'
            def show(self) -> str:
                return 'shown'
        @js
        class Terminal(Label):
            def __str__(self) -> str:
                return input()
            def show(self) -> str:
                return input()
        def main():
            label = Label()
            alias = label
            label = Terminal()
            {statement}
    ''')
    with compile_source(source, filename="label.py") as web:
        assert "node:fs" not in web.javascript
        assert ("ready" if statement.startswith("print") else "shown") in web.javascript
    with pytest.raises(CompilationError, match="input.*terminal"):
        compile_source(source.replace(statement, statement.replace("alias", "label")), filename="label.py")


@pytest.mark.parametrize("entry,origin", [
    ("Terminal().show()", "super().identity()"),
    ("Terminal.create()", "cls()"),
])
def test_print_keeps_terminal_override_on_an_inherited_receiver(tmp_path, entry, origin):
    source = dedent(f'''\
        from pyjs import js

        @js
        class Label:
            def identity(self) -> "Label":
                return self
            def __str__(self) -> str:
                return 'base'
            @classmethod
            def create(cls) -> None:
                alias = cls()
                print(alias)

        @js
        class Terminal(Label):
            def __str__(self) -> str:
                return input()
            def show(self) -> None:
                alias = super().identity()
                print(alias)

        def main():
            {entry}

        if __name__ == "__main__":
            main()
    ''')
    with pytest.raises(CompilationError, match="input.*terminal") as error:
        compile_source(source, filename="labels.py")
    assert "Terminal.__str__ -> input" in error.value.diagnostic.help[0]
    with compile_source(source.replace(origin, "Label()"), filename="labels.py") as web:
        assert "node:fs" not in web.javascript
    script = tmp_path / "labels.py"
    script.write_text(source)
    result = run(command("js", str(script)), b"child\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"child\n", b"")


@pytest.mark.parametrize("arguments", ["alias, value", "value, alias", "alias, [value]"])
def test_exact_print_argument_does_not_hide_other_arguments_protocols(arguments):
    source = dedent(f'''\
        from pyjs import js
        @js
        class Label:
            def __repr__(self) -> str:
                return 'ready'
        @js
        class Terminal(Label):
            def __repr__(self) -> str:
                return input()
        @js
        def display(value: Label):
            label = Label()
            alias = label
            label = Terminal()
            print({arguments})
        def main():
            display(Terminal())
    ''')
    with pytest.raises(CompilationError, match="input.*terminal") as error:
        compile_source(source, filename="labels.py")
    assert "Terminal.__repr__ -> input" in error.value.diagnostic.help[0]
    with compile_source(source.replace(arguments, "alias, alias"), filename="labels.py") as web:
        assert "ready" in web.javascript
        assert "node:fs" not in web.javascript


def test_browser_input_reports_reachable_union_protocol_path():
    source = dedent('''\
        from pyjs import js
        @js
        class Terminal:
            def __str__(self) -> str:
                return input()
        @js
        class Browser:
            def __str__(self) -> str:
                return 'hello'
        @js
        def display(value: Browser | Terminal):
            print(value)
        def main():
            display(Browser())
        def web():
            print(Browser())
    ''')
    with pytest.raises(CompilationError, match="input.*terminal") as error:
        compile_source(source, filename="reader.py")
    assert (error.value.filename, error.value.lineno) == ("reader.py", 5)
    assert error.value.diagnostic.help == (
        "Reached via main -> display -> Terminal.__str__ -> input. "
        "Select a browser-compatible reader at the entry point.",
    )
    with compile_source(source, filename="reader.py", entry_point="web") as web:
        assert "hello" in web.javascript
        assert "Terminal" not in web.javascript
        assert "node:fs" not in web.javascript


@pytest.mark.parametrize("host, symbol, message", [
    ("node", "window", "requires the browser host"),
    ("browser", "cwd", "requires the node host"),
])
def test_host_dependencies_follow_union_dispatch_but_not_other_entries(host, symbol, message):
    source = dedent('''\
        from pyjs import js
        from pyjs.web.dom import window as ui
        from pyjs.node import cwd as directory

        @js
        class Local:
            def label(self) -> str:
                return directory()

        @js
        class Online:
            def label(self) -> str:
                return ui.prompt("Name") or ""

        @js
        def show(item: Local | Online) -> str:
            return item.label()

        def main() -> str:
            return show(Local())

        def browser() -> str:
            return Online().label()

        def node() -> str:
            return Local().label()
    ''')
    with node_console.set(NodeConsole() if host == "node" else None):
        with pytest.raises(CompilationError, match=message) as error:
            compile_source(source, filename="shared.py")
        assert error.value.filename == "shared.py"
        assert symbol in error.value.diagnostic.message
        assert "main -> show -> " in error.value.diagnostic.help[0]
        with compile_source(source, filename="shared.py", entry_point=host) as compiled:
            assert ("process.cwd()" in compiled.javascript) == (host == "node")
            assert ("window.prompt(" in compiled.javascript) == (host == "browser")


def test_node_build_rejects_reachable_document_before_writing_output(tmp_path):
    script = tmp_path / "inspect_page.py"
    script.write_text(dedent('''\
        from pyjs.web.dom import document as page
        def main() -> None:
            print(page.querySelector("body") is None)
    '''))
    output = tmp_path / "client.cjs"
    result = run([sys.executable, "-m", "pyjs", "build", "--target", "node",
                  "inspect_page:main", "-o", str(output)], cwd=tmp_path)
    assert result.returncode != 0
    assert b"document requires the browser host" in result.stderr
    assert b"main -> document" in result.stderr
    assert not output.exists()
    assert not output.with_suffix(".cjs.map").exists()


@pytest.mark.parametrize("read", ["show(Text())", "print(current())", "print(saved())"])
def test_node_script_and_bundle_identify_managed_browser_dependencies(tmp_path, read):
    (tmp_path / "preview.py").write_text(dedent('''\
        from pyjs import js
        from pyjs.tooling.npm import NpmImport, NpmPackage

        __pyjs_npm_imports__ = (NpmImport(NpmPackage("example", "1.2.3"), "$example"),)

        @js
        def display() -> str: ...

        display.source("return $example.display();")
    '''))
    script = tmp_path / "show.py"
    script.write_text(dedent(f'''\
        from pyjs import js
        from preview import display

        @js
        class Text:
            def __str__(self) -> str:
                return "text"

        @js
        class Preview:
            def __str__(self) -> str:
                return display()

        @js
        class Row:
            def __init__(self, item: Text | Preview):
                self.item = item

        @js
        def show(item: Text | Preview) -> None:
            print(item)

        def main() -> None:
            row = Row(Text())
            if isinstance(row.item, Text):
                item = row.item
                saved = lambda: item
                current = lambda: row.item
                row.item = Preview()
                {read}

        def plain() -> None:
            print(Text())
    '''))
    build = [sys.executable, "-m", "pyjs", "build", "--target", "node"]
    direct = run(command("js", str(script)), cwd=tmp_path)
    bundled = run([*build, "show:main", "-o", "show.cjs"], cwd=tmp_path)
    output = tmp_path / "show.cjs"
    if read == "print(saved())":
        assert direct.returncode == 0, direct.stderr
        assert direct.stdout.splitlines() == [b"text"]
        assert bundled.returncode == 0, bundled.stderr
        assert "$example" not in output.read_text()
        return
    listing = run(command("js", "--src-all", str(script)), cwd=tmp_path)
    assert listing.returncode == 0, listing.stderr
    assert b"import { $example } from './pyjs-vendor.js'" in listing.stdout
    for result in (direct, bundled):
        assert result.returncode == 2, result.stderr
        assert b"managed browser npm imports: example" in result.stderr
        assert b"entry point" in result.stderr
        assert b"pyjs-vendor.js" not in result.stderr
    assert not output.exists()
    result = run([*build, "show:plain", "-o", "plain.cjs"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr


def callback_script(tmp_path, program):
    script = tmp_path / "capture.py"
    script.write_text(dedent(f"""\
        from pyjs import js

        @js
        class Base:
            def __str__(self) -> str:
                return "first"

        @js
        class First(Base):
            pass

        @js
        class Second(Base):
            def __str__(self) -> str:
                return input("second>")

        @js
        class Sink:
            def __init__(self, item: First | Second):
                self.item = item

{indent(dedent(program), " " * 8)}
        if __name__ == "__main__":
            main()
    """))
    return script


@pytest.mark.parametrize("capture, invoke", [
    ("lambda: item", "print(read())"),
    ("lambda: print(item)", "read()"),
    ("(item for _ in [1])", "print(next(read))"),
])
def test_deferred_local_observes_replacement_and_its_host(tmp_path, capture, invoke):
    script = callback_script(tmp_path, f"""\
        def main() -> None:
            item: First | Second = First()
            if isinstance(item, First):
                read = {capture}
                item = Second()
                {invoke}
            print(input("next>"))
    """)
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"second>A", b"next>B"], b"")

    source = script.read_text().split('print(input("next>"))')[0]
    with pytest.raises(CompilationError, match="input.*terminal") as error:
        compile_source(source)
    assert "Second.__str__ -> input" in error.value.diagnostic.help[0]
    snapshot = source.replace(f"read = {capture}", "saved = item\n        read = " + capture.replace("item", "saved"))
    with compile_source(snapshot) as web:
        assert "second>" not in web.javascript


@pytest.mark.parametrize("skip, guard, output", [
    ("if i > 0", "i == 0", b"missing\nnext>a\n"),
    ("", "i == 0", b"value>value>2\nnext>c\n"),
    ("if i > 0", "i <= 1", b"value>1\nnext>b\n"),
])
def test_forward_comprehension_checks_the_read_before_consuming_input(tmp_path, skip, guard, output):
    script = tmp_path / "forward.py"
    script.write_text(dedent(f"""\
        def main() -> None:
            try:
                items = [later for i in [0, 1] if {guard} or later != "stop"
                         {skip} for later in [input("value>")]]
                print(len(items))
            except Exception:
                print("missing")
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"a\nb\nc\n")
        assert (result.returncode, result.stdout.replace(b"\r\n", b"\n"), result.stderr) == (0, output, b"")


def test_lambda_default_requires_terminal_even_if_never_invoked(tmp_path):
    script = tmp_path / "default_input.py"
    script.write_text(dedent("""\
        def main() -> None:
            read = lambda value=input("first>"): value
            print("created")

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"a\nb\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"first>created"], b"")
    with pytest.raises(CompilationError, match="input.*terminal"):
        compile_source(script.read_text())


def test_lambda_supplied_none_does_not_consume_an_extra_line(tmp_path):
    script = tmp_path / "supplied.py"
    script.write_text(dedent("""\
        from pyjs import js

        @js
        def nothing() -> None:
            print("ran")

        def main() -> None:
            read = lambda value="default": value
            print(read())
            if read(nothing()) is not None:
                print(input("extra>"))
            value = print("marker")
            if read(value) != value:
                print(input("extra>"))
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"a\nb\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
            0, [b"default", b"ran", b"marker", b"next>a"], b"",
        )


def test_forward_comprehension_default_fails_before_saving_or_consuming_input(tmp_path):
    script = tmp_path / "defaults.py"
    script.write_text(dedent("""\
        from typing import Callable
        from pyjs import js

        @js
        def save(reads: list[Callable[..., object]], read: Callable[..., object]) -> bool:
            reads.append(read)
            return True

        def main() -> None:
            rows: list[list[str]] = [[]]
            reads: list[Callable[..., object]] = []
            try:
                items = [later for i, row in enumerate(rows) if i == 0 or later != "stop"
                         if save(reads, lambda value=later: value) for later in row]
                if reads[0]() is not None:
                    print(input("extra>"))
            except UnboundLocalError:
                print(len(reads))
            print(input("next>"))

        if __name__ == "__main__":
            main()
    """))
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"a\nb\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"0", b"next>a"], b"")


@pytest.mark.parametrize("guard", [
    "if isinstance(item, First)",
    "for skip in [False] if not (skip or isinstance(item, Second))",
    "if not (i > 0 and later is item or not isinstance(item, First))",
])
@pytest.mark.parametrize("read", [
    'i == 0 or str(later) == "first"',
    "save(reads, lambda: str(later))",
])
def test_forward_comprehension_only_formats_values_passing_the_filter(tmp_path, read, guard):
    script = tmp_path / "forward.py"
    script.write_text(dedent(f"""\
        from typing import Callable
        from pyjs import js

        @js
        class First:
            def __str__(self) -> str:
                return "first"

        @js
        class Second:
            def __str__(self) -> str:
                return input("second>")

        @js
        def save(reads: list[Callable[[], str]], read: Callable[[], str]) -> bool:
            reads.append(read)
            return True

        def main() -> None:
            items: list[First | Second] = [First(), Second()]
            reads: list[Callable[[], str]] = []
            result = [1 for i in [0, 1] if {read}
                      for item in items {guard}
                      for copy in [item] for later in [copy]]
            print(len(result))
            if len(reads):
                print(reads[0]())

        if __name__ == "__main__":
            main()
    """))
    source = script.read_text()
    with compile_source(source) as web:
        assert "second>" not in web.javascript
    with pytest.raises(CompilationError, match="input.*terminal"):
        compile_source(source.replace(guard, "if isinstance(item, First) or i == 0"))
    expected = run([sys.executable, str(script)])
    actual = run(command("js", str(script)))
    assert expected.returncode == 0
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, b"")


@pytest.mark.parametrize("skip, guard, output", [
    ("False", "not (not isinstance(box.item, First) or skip)", b"first"),
    ("Switch(box)", "not (not isinstance(box.item, First) or skip)", b"second>A"),
    ("Switch(box)", "isinstance(box.item, First) and ((i == 5 and later is None) or not skip)", b"second>A"),
])
def test_forward_comprehension_capture_accounts_for_truth_effects(tmp_path, skip, guard, output):
    script = callback_script(tmp_path, f"""\
        from typing import Callable

        @js
        class Switch:
            def __init__(self, box: Sink):
                self.box = box

            def __bool__(self) -> bool:
                self.box.item = Second()
                return False

        @js
        def save(reads: list[Callable[[], str]], read: Callable[[], str]) -> bool:
            reads.append(read)
            return True

        def main() -> None:
            reads: list[Callable[[], str]] = []
            results = [1 for i in [0, 1] if save(reads, lambda: str(later))
                       for box in [Sink(First())] for skip in [{skip}]
                       if {guard}
                       for value in [box.item] for later in [value]]
            print(len(results))
            print(reads[0]())
    """)
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"2", output], b"")
    if skip == "False":
        with compile_source(script.read_text()) as web:
            assert "second>" not in web.javascript
    else:
        with pytest.raises(CompilationError, match="input.*terminal"):
            compile_source(script.read_text())


@pytest.mark.parametrize("body, prefix", [
    ("""\
        values: list[First | Second] = [Second()]
        read = [later for i, item in enumerate(values)
                if i == 0 or isinstance(later, Second)
                for later, (item, j) in [(item, (First(), 1))]]
        print(read[0])
    """, []),
    ("""\
        values: list[First | Second] = [Second()]
        read = [old for item in values
                for old in ([item] if True or later == 1 else [item])
                for later, item in [(0, First())]]
        print(read[0])
    """, []),
    ("""\
        values: list[First | Second] = [First()]
        replacements: list[First | Second] = [Second()]
        read = (old for item in values if isinstance(item, First)
                for i in [1, 2] for old, item in [(item, replacements[0])])
        print(next(read))
        print(next(read))
    """, [b"first"]),
    ("""\
        values: list[First | Second] = [First()]
        replacements: list[First | Second] = [Second()]
        read = [old for item in values if isinstance(item, First)
                for i in [1, 2] for old in [item] for item in replacements]
        print(read[0])
        print(read[1])
    """, [b"first"]),
    ("""\
        item: First | Second = First()
        read = (later for a in [1] if isinstance(item, First)
                if a == 1 or isinstance(later, First) for i in [1, 2] for later in [item])
        print(next(read))
        item = Second()
        print(next(read))
    """, [b"first"]),
    ("""\
        item: First | Second = First()
        read = (item for _ in [1] if isinstance(item, First) for i in [1, 2])
        print(next(read))
        item = Second()
        print(next(read))
    """, [b"first"]),
    *[(
        f"""\
        values: list[First | Second] = [First(), Second()]
        reads = [lambda: item for item in values {inner}if isinstance(item, First)]
        print(reads[0]())
        """, []
    ) for inner in ("", "for item in [item] ")],
])
def test_resumed_comprehension_reads_the_current_cell(tmp_path, body, prefix):
    script = callback_script(tmp_path, 'def main() -> None:\n' + indent(dedent(body), "    ") +
                             '    print(input("next>"))\n')
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
            0, [*prefix, b"second>A", b"next>B"], b"",
        )
    with pytest.raises(CompilationError, match="input.*terminal") as error:
        compile_source(script.read_text().split('print(input("next>"))')[0])
    assert "Second.__str__ -> input" in error.value.diagnostic.help[0]


@pytest.mark.parametrize("capture, before, after", [
    ("later = lambda: read()", "later()", "later()"),
    ("later = (read for i in [1])", "pass", "next(later)()"),
    ("later = lambda: read()", "later()", "pass"),
])
def test_node_callback_captured_before_a_branch_observes_later_writes(tmp_path, capture, before, after):
    script = callback_script(tmp_path, f"""\
        @js
        def show(enabled: bool) -> None:
            read = lambda: None
            {capture}
            if not enabled:
                read = lambda: print("disabled")
            {before}
            for sink in [Sink(First()), Sink(Second())]:
                if isinstance(sink.item, First):
                    read = (lambda: print(sink.item)) if enabled else (lambda: None)
                    read()
            {after}

        def main() -> None:
            show(True)
            show(False)
    """)
    expected = run([sys.executable, str(script)], b"A\n")
    assert expected.returncode == 0
    result = run(command("js", str(script)), b"A\n")
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, expected.stdout.splitlines(), b"")
    if after == "pass":
        perf = run(command("js", "--perf", "--samples", "1", "--loops", "1", "--warmups", "0", str(script)))
        assert perf.returncode == 2 and b"cannot replay interactive input" in perf.stderr


@pytest.mark.parametrize("setup, body, call", [
    ("", "if not isinstance(sink.item, First):\n    continue\nread = lambda: print(sink.item)\n{immediate}", "read()"),
    ("", "if not isinstance(sink.item, First):\n    continue\nread = lambda: print(sink.item)\n{immediate}",
     "for read in [lambda: None] * 0:\n    read()\nread()"),
    ("read = lambda: None\nlater = lambda: read()\nfor read in [lambda: print('start')]:\n    later()",
     "if isinstance(sink.item, First):\n    read = lambda: print(sink.item)\n    {immediate}", "later()"),
    ("saved = [lambda: None]\nflip = False",
     "if isinstance(sink.item, First):\n    flip = not flip\n    if flip:\n"
     "        read = lambda: None\n        saved[0] = lambda: read()\n"
     "    else:\n        read = lambda: print(sink.item)\n        {immediate}", "saved[0]()"),
])
@pytest.mark.parametrize("immediate", ["pass", "read()"])
def test_node_callback_survives_loop_rebinding(tmp_path, setup, body, call, immediate):
    script = callback_script(tmp_path, f"""\
        def main() -> None:
{indent(setup, " " * 12)}
            for sink in [Sink(First()), Sink(First()), Sink(Second())]:
{indent(body.format(immediate=immediate), " " * 16)}
{indent(call, " " * 12)}
            print(input("next>"))
    """)
    data = b"A\nB\n"
    expected = run([sys.executable, str(script)], data)
    assert expected.returncode == 0
    assert expected.stdout.splitlines()[-2:] == [b"second>A", b"next>B"]
    result = run(command("js", str(script)), data)
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, expected.stdout.splitlines(), b"")


@pytest.mark.parametrize("capture", [
    "wrapper = lambda value=read: cast(Callable[[], None], value)()",
    "wrapper = lambda values=[read]: cast(list[Callable[[], None]], values)[0]()",
    "pair = (read, 2)\nread, count = pair\nwrapper = lambda value=read: cast(Callable[[], None], value)()",
    "for read in [lambda: None] * 0:\n    pass\nwrapper = lambda value=read: cast(Callable[[], None], value)()",
    *[
        action + "\nwrapper = lambda value=read: cast(Callable[[], None], value)()"
        for action in (
            "for i in [1]:\n    if i:\n        break\nelse:\n    read = lambda: None",
            "try:\n    if len([1]):\n        raise ValueError()\n    read = lambda: None\nexcept ValueError:\n    pass",
            "for i in [1]:\n    try:\n        break\n    finally:\n        pass\nelse:\n    read = lambda: None",
            "other = read\nread = lambda: None\nfor i in [1, 2]:\n    if i == 1:\n        read = other",
            "other = lambda: None\nfor i in [1, 2, 3]:\n    other, read = read, other\nread = other",
        )
    ],
])
def test_node_saved_lambda_default_keeps_deferred_reader(tmp_path, capture):
    script = callback_script(tmp_path, f"""\
        from collections.abc import Callable
        from typing import cast

        def main() -> None:
            saved: list[Callable[..., None]] = []
            for sink in [Sink(First()), Sink(Second())]:
                if isinstance(sink.item, First):
                    read = lambda: print(sink.item)
{indent(capture, " " * 20)}
                    saved.append(wrapper)
            saved[0]()
            print(input("next>"))
    """)
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"second>A", b"next>B"], b"")


@pytest.mark.parametrize("store", ["sink = Sink(item)", "for sink in [Sink(item)]:\n    pass"])
def test_node_deferred_callback_observes_owner_exported_from_guard(tmp_path, store):
    script = callback_script(tmp_path, f"""\
        @js
        def show(enabled: bool) -> None:
            for item in [First(), None, Second()]:
                if enabled:
                    if item is None:
                        continue
{indent(store, " " * 20)}
                else:
                    continue
                if not isinstance(sink.item, First):
                    continue
                read = lambda: print(sink.item)
            read()
            print(input("next>"))

        def main() -> None:
            show(True)
    """)
    for argv in ([sys.executable, str(script)], command("js", str(script))):
        result = run(argv, b"A\nB\n")
        assert (result.returncode, result.stdout.splitlines(), result.stderr) == (0, [b"second>A", b"next>B"], b"")


@pytest.mark.parametrize("replacement", [
    "for read in [fallback]:\n    read()",
    "for i, read in enumerate([fallback]):\n    read()",
    "for read in [1]:\n    print(read)",
    "read = fallback\nsaved.append(lambda f=read: cast(Callable[[], None], f)())\nsaved[0]()",
    "read = fallback\nsaved.append(lambda fs=[read]: cast(list[Callable[[], None]], fs)[0]())\nsaved[0]()",
    "for read in [7]:\n    saved.append(lambda value=read: print(value))\n    saved[0]()",
    *[
        setup + "\nsaved.append(lambda f=read: cast(Callable[[], None], f)())\nsaved[0]()"
        for setup in (
            "read = fallback\nfor i in [1]:\n    print(i)",
            "read = fallback\ntry:\n    print(1)\nfinally:\n    pass",
            "pair = (fallback, 2)\nread, count = pair",
        )
    ],
    "read = fallback\nfor i in [1]:\n    saved.append(lambda f=read: cast(Callable[[], None], f)())\nsaved[0]()",
    "read = fallback\nfor i in [1, 2]:\n    read()\n    read = fallback",
    "read = fallback\nfor i in [1]:\n    read()\nelse:\n    read = lambda: None",
    "other = fallback\nread = other\nfor i in [1, 2]:\n    read()\n    read = other",
    "other = fallback\nread = fallback\nfor i in [1]:\n    read()\n    read = other",
    "other = fallback\nread = fallback\ntry:\n    read = other\nfinally:\n    read()",
    "read = lambda: None\ntry:\n    read = lambda: None\nfinally:\n    read()",
    "first = fallback\nread = first\nfor i in [1, 2]:\n    read()\n    read, first = first, read",
    "read = lambda: None\nfor i in [1, 2]:\n    read()\n    read = lambda: None",
    *[
        setup + "\nread()"
        for setup in (
            "try:\n    print(1)\nfinally:\n    read = fallback",
            "try:\n    read = fallback\nfinally:\n    print(1)",
            "try:\n    read = fallback\nexcept ValueError:\n    return",
            "try:\n    read = fallback\nexcept ValueError:\n    read = fallback",
            "pair = (fallback, 2)\ntry:\n    print(1)\nfinally:\n    read, count = pair",
            "for i in [1]:\n    print(i)\nelse:\n    read = fallback",
            "for i in [1]:\n    read = fallback",
            "for i in [1]:\n    read = lambda: None",
            "for i in [1]:\n    try:\n        print(i)\n    finally:\n        read = lambda: None",
            "for i in [1]:\n    read = lambda: None\n    break",
            "for i in [1]:\n    try:\n        break\n    finally:\n        read = fallback",
        )
    ],
])
def test_node_overwrite_replaces_immediate_callback(tmp_path, replacement):
    script = callback_script(tmp_path, f"""\
        from collections.abc import Callable
        from typing import cast

        @js
        def fallback() -> None:
            print(1)

        def main() -> None:
            saved: list[Callable[..., None]] = []
            for sink in [Sink(First()), Sink(Second())]:
                if isinstance(sink.item, First):
                    read = lambda: print(sink.item)
                    read()
{indent(replacement, " " * 12)}
    """)
    expected = run([sys.executable, str(script)], b"A\n")
    result = run(command("js", str(script)), b"A\n")
    assert result.returncode == expected.returncode == 0, result.stderr
    assert result.stdout.splitlines() == expected.stdout.splitlines()
    perf = run(command("js", "--perf", str(script)))
    assert perf.returncode == 2 and b"cannot replay interactive input" in perf.stderr


@pytest.mark.parametrize("reset", ["read = lambda: None", "try:\n    pass\nfinally:\n    read = lambda: None"])
def test_node_callback_replaced_before_leaving_iteration(tmp_path, reset):
    script = callback_script(tmp_path, f"""\
        def main() -> None:
            for sink in [Sink(First()), Sink(Second())]:
                if isinstance(sink.item, First):
                    read = lambda: print(sink.item)
                    read()
{indent(reset, " " * 16)}
            read()
    """)
    expected = run([sys.executable, str(script)], b"A\n")
    result = run(command("js", str(script)), b"A\n")
    assert result.returncode == expected.returncode == 0, result.stderr
    assert result.stdout.splitlines() == expected.stdout.splitlines()
    perf = run(command("js", "--perf", str(script)))
    assert perf.returncode == 2 and b"cannot replay interactive input" in perf.stderr


@pytest.mark.parametrize("live", [True, False])
def test_node_terminal_depends_on_reachable_reader(tmp_path, live):
    source = tmp_path / "reader.py"
    source.write_text(dedent(f"""\
        from pyjs import js

        @js
        def ask() -> str:
            return input("read>")

        def main() -> None:
            print({'ask()' if live else '"hello"'})
    """))
    perf = run(command("js", "--perf", "--json", "--samples", "1", "--loops", "1",
                       "--warmups", "0", str(source)))
    if live:
        assert perf.returncode == 2 and b"cannot replay interactive input" in perf.stderr
    else:
        assert perf.returncode == 0, perf.stderr
        assert json.loads(perf.stdout)["correctness"]["matches"]

    target = tmp_path / "reader.cjs"
    build = run([sys.executable, "-m", "pyjs", "build", "--target", "node",
                 "reader:main", "-o", str(target)], cwd=tmp_path)
    assert build.returncode == 0, build.stderr
    assert ("__pyjs$console" in target.read_text()) is live
    result = run([str(Node().executable), str(target)], b"hi\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"read>hi\n" if live else b"hello\n", b"")


def test_browser_callback_named_input_is_not_the_builtin():
    with compile_source(dedent('''\
        from collections.abc import Callable
        from pyjs import js
        @js
        def echo(prompt: str) -> str:
            return prompt
        @js
        def ask(input: Callable[[str], str]) -> str:
            return input("Name: ")
        def main() -> str:
            return ask(echo)
    ''')) as program:
        assert "__pyjsConsoleFS" not in program.javascript


def test_importing_builtins_before_analyzer_preserves_builtin_types():
    result = run([sys.executable, "-c", dedent("""\
        import pyjs.python
        from pyjs.javascript.source import compile_source
        with compile_source("def main() -> int: return len([1, 2])"):
            pass
    """)])
    assert result.returncode == 0, result.stderr.decode()


@pytest.mark.parametrize("target", ["jvm", "native"])
def test_randint_at_signed_integer_limits(target):
    result = run(command(target, "-c", dedent("""\
        from random import randint
        def main() -> None:
            hi = 9223372036854775807
            lo = -hi - 1
            for i in range(16):
                assert lo <= randint(lo, hi) <= hi
                assert hi - 1 <= randint(hi - 1, hi) <= hi
                assert lo <= randint(lo, lo + 1) <= lo + 1
            print("ok")
    """)))
    assert (result.returncode, result.stdout, result.stderr) == (0, b"ok\n", b"")


def test_jvm_print_argument_order_and_scalar_text(tmp_path):
    script = tmp_path / "print_order.py"
    script.write_text(dedent("""\
        class Item:
            def __str__(self) -> str:
                print("convert")
                return "item"
        def arg() -> int:
            print("arg")
            return 42
        def main() -> None:
            print(Item(), arg(), None, 2.5, 1e23, 1e-5, -0.0, sep="|")
            print(5.9604644775390625e-08, -5.9604644775390625e-08)
        if __name__ == "__main__":
            main()
    """))
    expected = run([sys.executable, str(script)])
    actual = run(command("jvm", str(script)))
    assert actual.returncode == expected.returncode == 0
    assert (actual.stdout, actual.stderr) == (expected.stdout.replace(b"\r\n", b"\n"), expected.stderr)


def test_jvm_separates_analysis_output_and_protects_source(tmp_path):
    script = tmp_path / "source.jar"
    source = "print('setup')\ndef main() -> str: return 'runtime'\n"
    script.write_text(source)
    result = run(command("jvm", "--json", str(script)))
    payload = json.loads(result.stdout)
    assert (result.returncode, result.stderr, payload["stdout"]) == (0, b"", "runtime")
    assert payload["compilation"]["stdout"] == "setup\n"
    result = run([sys.executable, "-m", "pyjs", "build", "--target", "jvm", str(script), "-o", str(script)])
    assert result.returncode == 2 and b"must not overwrite" in result.stderr
    assert script.read_text() == source


@pytest.mark.parametrize("target", ["jvm", "native"])
def test_file_does_not_infer_entry_from_a_call_or_guard(target, tmp_path):
    script = tmp_path / "game.py"
    script.write_text("def play() -> None: print('ran')\n"
                      "if __name__ == '__main__': play()\n")
    result = run(command(target, str(script)))
    assert result.returncode == 2 and not result.stdout
    assert b"entry function 'main' is not defined" in result.stderr


def test_node_implicit_integer_entry_sets_process_status(tmp_path):
    script = tmp_path / "status.py"
    script.write_text("def main() -> int: return 7\n")
    result = run(command("js", str(script)))
    assert (result.returncode, result.stdout, result.stderr) == (7, b"", b"")


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
@pytest.mark.parametrize("reader", ["input", "lambda message: input(message)"])
def test_callback_reads_until_eof_with_metaclass_computed_constant(tmp_path, target, reader):
    script = tmp_path / "game.py"
    (tmp_path / "messages.json").write_text('{"prompt": "¿jugamos? "}', encoding="utf-8")
    script.write_text(dedent(f'''\
        import json
        from collections.abc import Callable
        from pathlib import Path
        from pyjs import js
        class Rules(type):
            def __new__(mcls, name, bases, fields):
                fields["par"] = fields["limit"].bit_length()
                fields.update(json.loads(Path(__file__).with_name("messages.json").read_text(encoding="utf-8")))
                return super().__new__(mcls, name, bases, fields)
        @js
        class Round(metaclass=Rules):
            limit = 32
        @js
        def play(read: Callable[[str], str]) -> None:
            print(f"par={{Round.par}}")
            try:
                while True:
                    line = read(Round.prompt)
                    print(f"{{line!r}}")
            except EOFError:
                print("done")
        def main() -> None:
            play({reader})
        if __name__ == "__main__":
            main()
    '''))
    result = run(command(target, str(script)), b"abc\n")
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "par=6\n¿jugamos? 'abc'\n¿jugamos? done\n".encode(), b"",
    )


@pytest.mark.parametrize("target", ["js", "native", "jvm"])
def test_input_alias_keeps_the_reader_and_eof_behavior(tmp_path, target):
    script = tmp_path / "alias.py"
    script.write_text(dedent('''\
        from collections.abc import Callable
        def main() -> None:
            original = input
            read: Callable[[str], str] = original
            print(read("first: "))
            print(input())
            try:
                original("last: ")
            except EOFError:
                print("done")
    '''), encoding="utf-8")
    result = run(command(target, str(script)), "café\nsecond\n".encode())
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "first: café\nsecond\nlast: done\n".encode(), b"",
    )


@pytest.mark.parametrize("target", ["js", "native"])
def test_input_value_can_omit_the_prompt(tmp_path, target):
    script = tmp_path / "no_prompt.py"
    script.write_text(dedent('''\
        from collections.abc import Callable
        from pyjs import js
        @js
        def ask(read: Callable[[], str]) -> str:
            return read()
        def main() -> None:
            print(ask(input))
    '''), encoding="utf-8")
    result = run(command(target, str(script)), b"answer\n")
    assert (result.returncode, result.stdout, result.stderr) == (0, b"answer\n", b"")


def test_browser_procedure_build_does_not_run_entry_on_the_server(tmp_path):
    (tmp_path / "browser_game.py").write_text(dedent('''\
        from pyjs.web.dom import window
        def play() -> None:
            print(window.prompt("Your guess: "))
    '''))
    result = subprocess.run(
        [sys.executable, "-m", "pyjs", "build", "browser_game:play", "--include-main"],
        env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(tmp_path), str(ROOT)))),
        cwd=tmp_path, capture_output=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr.decode()
    assert '<body></body>' in (tmp_path / "browser_game.play.html").read_text()
    js = (tmp_path / "browser_game.play.js").read_text()
    assert "window.prompt(" in js and ".play();" in js and "sourceMappingURL" in js


def test_browser_procedure_rejects_missing_argument_before_writing_bundle(tmp_path):
    (tmp_path / "launcher.py").write_text("def web(name: str) -> None: print(name)\n")
    result = subprocess.run(
        [sys.executable, "-m", "pyjs", "build", "launcher:web", "--include-main"],
        env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(tmp_path), str(ROOT)))),
        cwd=tmp_path, capture_output=True, timeout=60,
    )
    assert result.returncode == 2 and b"callable without arguments" in result.stderr
    assert not (tmp_path / "launcher.web.js").exists()


def test_browser_entry_in_source_does_not_compile_terminal_main():
    with compile_source(dedent('''\
        from collections.abc import Callable
        from pyjs import js
        from pyjs.web.dom import window
        @js
        def ask(read: Callable[[str], str]) -> str:
            return read("Name: ")
        def main() -> str:
            return ask(input)
        def web() -> str | None:
            return window.prompt("Name: ")
    '''), entry_point="web") as program:
        assert "window.prompt(" in program.javascript
        assert "node:fs" not in program.javascript
        assert "__pyjsConsoleFS" not in program.javascript
