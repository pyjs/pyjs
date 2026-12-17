<p align="center">
  <img src="branding/pyjs-logo.svg" alt="PyJS" width="170">
</p>

# PyJS: Python to JavaScript

[![CI][ci-badge]][ci] [![PyPI][pypi-badge]][pypi]
[![Python][python-badge]][pypi] [![License][license-badge]][license]

**Write typed Python for servers, browsers, and Android—without shipping a
Python runtime to JavaScript targets.**

PyJS statically analyzes reachable Python and emits readable, tree-shaken
JavaScript. The same component can render real HTML on the server, hydrate as a
native custom element in the browser, and share application logic with a
direct-JVM Android app.

PyJS is early-release software: complete applications and tests work today,
while APIs can still change between releases.

Browser JavaScript and direct-JVM Android are the application-facing targets.
The JVM, LLVM, and WebAssembly backends remain experimental; their APIs and
supported subsets may change rapidly.

## See it work in 30 seconds

```bash
python -m pip install "pyjs[examples]"
python -m pyjs_examples.calculator
```

Open the clickable local URL printed by the server. The Calculator is one
Python application targeting the Web, an installable PWA, and Android. Try the
[source](examples/calculator/calculator.py), then inspect its browser and
Android tests beside it.

PyJS keeps the generated result recognizable. Given:

```python
from pyjs import js


@js
def total(prices: list[int]) -> int:
    return sum(prices)


print(total([12, 30]))
```

`pyjs --src -c '...'` emits:

```javascript
export function total(prices) {
    return (prices).reduce((total,value)=>total+value,0);
}

export function main() {
    console.log(total([12, 30]));
}
```

There is no bundled Python interpreter, virtual DOM, or JavaScript project to
maintain.

## Create your first project

Install PyJS and create a project:

```bash
python -m pip install pyjs
pyjs create hello_pyjs
cd hello_pyjs
python -m pip install -e ".[test]"
python -m hello_pyjs
```

Open <http://127.0.0.1:8000/>. The generated project has no Node.js
configuration or JavaScript source: it contains a custom element, server entry
point, Python tests, and a browser test.

Run its test suite on either target:

```bash
ruff check .
python -m pytest -q
python -m pytest -q --pyjs-target=web --pyjs-browser=managed
```

To develop PyJS itself from a source checkout, see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Try the experimental native compiler

The LLVM backend compiles a supported subset of typed Python to machine code,
without embedding CPython. During development, try it from a source checkout
with Python 3.14, uv, and a native Clang toolchain installed:

```bash
git clone https://github.com/pyjs/pyjs.git
cd pyjs
uv sync
```

Save this as `primes.py` in the checkout. It counts primes with a sieve,
exercising list allocation, indexing, loops, branches and a reduction:

```python
def count_primes(limit: int) -> int:
    prime = [True] * (limit + 1)
    prime[0] = prime[1] = False
    factor = 2
    while factor * factor <= limit:
        if prime[factor]:
            for multiple in range(factor * factor, limit + 1, factor):
                prime[multiple] = False
        factor += 1
    return sum(prime)


def main() -> None:
    print(count_primes(2_000_000))


if __name__ == "__main__":
    main()
```

Run the same file with either interpreter or compiler—no decorators or source
strings are needed. Both print `148933`:

```bash
uv run python primes.py
uv run pyjs --target native primes.py
uv run pyjs --target native --perf primes.py
```

The last command compiles once, checks matching output and successful exits on
every run, then reports paired process timings. A Linux x64 run with CPython
3.14.4 and Clang 21 at `-O2` produced these timings (shown with the current
compiler label):

```text
Compilation: 1.818 s (21.1.8, O2)
Output matches: yes
148933
Median of 7 runs after 2 warmups (process startup included):
  CPython 3.14.4: 183.171 ms
  Native: 13.317 ms
  Speedup: 13.75x (compilation excluded)
```

These are measurements, not a universal speed guarantee. Compilation costs
more than a single interpreted run of this example; native execution pays off
when you reuse the binary or run a larger workload. `--perf` alternates which
program runs first, includes process startup and captured output for both,
and excludes compilation and the PyJS CLI's startup from execution timings.
Use `--samples N`, `--warmups N` or `--json` to inspect your own results.
On Windows a small CPython launcher configures UTF-8 output without newline
translation to match native output; its startup is included. Captured output
is compared byte-for-byte, not normalized after execution.

Keep an executable to run repeatedly without recompiling:

```bash
uv run pyjs build --target native primes.py -o primes
./primes
```

On Windows the output is `primes.exe`; run `.\primes.exe`. Native execution also
accepts `-m package.module`, `-c 'print(42)'` and stdin (`-`). Native builds
accept a file or module, optionally followed by `:entry_function`. Use
`pyjs --target native --src primes.py` to inspect the LLVM IR.
Default build output uses the source filename's stem (`__main__` for a package
entry); use `-o build/app` to choose a package executable's name without colliding
with the package's source directory.

For a JVM console application, use `pyjs --target jvm app.py`. Run
`pyjs build --target jvm app.py -o app.jar` to keep the compiled program,
then launch it with `java -jar app.jar`. Running JVM output requires Java
on PATH. JVM and LLVM files must define a synchronous, zero-argument entry
function. Its name defaults to `main`; use `--entry play` to select
`play` instead when running or building. Returning `None` exits normally,
an integer sets the exit status, and a string writes UTF-8 to stdout
without an implicit newline. Use `print` when a newline is wanted.

Running a script with `pyjs app.py` uses Node and the same implicit return
convention. In scripts run this way and in JVM and LLVM executables,
an explicit `main()` discards the return value;
`print(main())` prints it with a newline. The usual Python main guard
works for either invocation. These calls run in the compiled program,
so building a JAR or native binary does not read input from `main`.
If the guard has no direct launch, PyJS treats it as Python-only code
and calls the selected entry implicitly. For example, `sys.exit(main())`
can set the exit status in Python while PyJS uses the integer returned
by `main`. A guarded `asyncio.run(main())` works similarly with Node,
which awaits the entry itself. Put any required runtime logic, including
exception handling, inside the entry function.
The separate Node module builder imports Python code as described below.

Terminal programs on Node, JVM and LLVM can read a UTF-8 line with
`input(prompt)`, catch `EOFError`, and use `random.randint(a, b)`
with inclusive endpoints. The JVM and LLVM integer domain is signed
64-bit; ordinary JavaScript integers must be safe integers. No shared
random sequence or seed API is promised. Browsers have no standard input.

To share a loop such as `play(read: Callable[[str], str])` across hosts,
call `play(input)` from the terminal entry. A separate browser entry can
pass a function that calls `window.prompt` and raises `EOFError` on cancel.
For example, `pyjs build game:web --include-main` writes `game.web.html`,
JavaScript and a Python source map. If `web` is annotated `-> None`, PyJS
loads the script into an empty page and calls it only in the browser.

Clang also needs the host's linker and C runtime
development libraries: Xcode Command Line Tools on macOS, or MSVC Build Tools,
the Windows SDK and Clang's compiler-rt on Windows. Use matching 64-bit Python
and compiler architectures. Set `PYJS_CLANG` to a compiler path if it is not on PATH.

This compiles for the current host, not an arbitrary cross-compilation
target. CI compiles and executes on Linux, macOS and Windows, each on x64 and
arm64, including loading native libraries into Python. The executable entry
point is a zero-argument `main()` returning `None` (success),
`str` (written to stdout) or `int` (used as the process exit status). LLVM
wraps bare statements only in `-c` and stdin snippets. Keep the main guard
limited to direct launches like `main()` or `print(main())`. Move other
runtime logic into the entry function and pass configuration into helpers
rather than reading unannotated module globals. Imports, decorators and
module initialization execute in Python during analysis, so compile only code
you trust. Program command-line arguments are not yet supported. Arbitrary
Python packages and dynamic Python features are not automatically supported.
Initialization output is reported as compilation diagnostics on stderr, or
under `compilation` with `--json`, rather than mixed into the native result or
generated LLVM source.

Embedded hosts can select source implementations of imported interfaces with
`library_mappings=` on `transpile_llvm`, `transpile_llvm_module`,
`LLVM.run_source`, or `LLVM.compile_library` (and their comparison helpers).
Subclass `pyjs.native.analysis.NativeLibraryMappings`, override `resolve(value)`
to return the host implementation for a recognized Python class or function,
and delegate unhandled values to `super().resolve(value)`. Pass the resolver
instance explicitly for each compilation; it applies during analysis and
emission without modifying the default native resolver or Python imports.
The native semantic builtins and ABI remain unchanged. These mappings select
implementations; they do not provide a browser runtime, event loop, or additional
language support. Host implementations must use the supported native subset.

The native backend supports `async def` and nested `await` through managed
coroutine frames. Calling an async function creates a coroutine without running
its body. A synchronous driver can obtain `coroutine.__await__()` and advance
that iterator with `next`, `send`, `throw`, and `close`; completion arrives as
`StopIteration.value`. Custom awaitables can define `__await__` returning a
typed `Generator` and use their concrete class as the annotation. Native
`Awaitable[T]` storage currently represents coroutine results only; inheriting
from `Awaitable` is rejected rather than reinterpreting an application object
as a coroutine frame. Async callbacks and methods use the same call machinery.
The compiler does not supply an event loop or `asyncio` implementation. Native
executable and library entry points remain synchronous, and async generators
are not implemented. A host scheduler must own pending coroutine iterators,
resume them when operations finish, and close them before disposing its heap.

## What makes PyJS different

- **Python stays visible.** Generated JavaScript is readable and maps back to
  the original Python in browser DevTools.
- **HTML is the handoff.** Components render on the server, retain small typed
  state in the DOM, and hydrate the elements already on screen.
- **The browser is the framework.** Custom elements, attributes, events, and
  Web APIs remain direct platform primitives rather than a virtual DOM.
- **Types remove runtime weight.** Static analysis specializes Python semantics
  and tree-shakes code from each entry point.
- **Escape hatches stay open.** Typed browser APIs and raw transports remain
  available beneath the UI and full-stack conveniences.

Coding agents can run `pyjs skill` for version-matched guidance and
`pyjs template` to discover complete executable examples. The
[installable PyJS skill](pyjs/skills/pyjs/SKILL.md) is included in the package
and public repository.

## Start from an example

The separately installed examples progress from a one-file counter to composed
full-stack applications:

| Example | Purpose | Principal coverage |
| --- | --- | --- |
| [Counter](examples/counter.py) | Smallest app | DOM, events, tests |
| [Calculator](examples/calculator/) | Universal app | Web, PWA, Android, SSR |
| [Components](examples/components/) | UI reference | Widgets, forms, routing |
| [Notes](examples/notes/) | Personal app | Android, drag/drop, restore |
| [Chat](examples/chat/) | Real-time starter | WebSockets, multi-window |
| [Store](examples/store/) | Business app | Django, JSON:API, streams, themes |
| [Space Invaders](examples/space_invaders/) | GPU game | WebGPU, render tests |

Inspect or copy any of them:

```bash
python -m pip install "pyjs[examples]"
python -m pyjs_examples.calculator
pyjs template
pyjs template pyjs_examples.calculator
pyjs template pyjs_examples.calculator --src
pyjs create my_calculator --template pyjs_examples.calculator
pyjs create counter_demo --template pyjs_examples.counter
pyjs create my_counter --single-file --template pyjs_examples.counter
pyjs create components_demo --template pyjs_examples.components
```

The template catalog contains examples that can be copied safely out of their
installed package. Store is a comprehensive runnable application instead of a
scaffold because its Django package, fixture data, and optional server
dependencies belong together. Run it directly with:

```bash
python -m pip install "pyjs-examples[store]"
python -m pyjs_examples.store
```

`pyjs create NAME` creates a project in `NAME/`, with application code in
`NAME/NAME/NAME.py` and tests in `NAME/tests/`. Pass a destination as the
second positional argument to populate another directory, such as
`pyjs create example .`. Add `--src-layout` to put the package under `src/`.
After installation, `python -m NAME` starts either package layout through its
ordinary Python entry point. `pyjs serve` is also available as a convenience
and uses the application recorded in `pyproject.toml`.

`pyjs serve --open /some/path/` opens that local URL after the server starts;
`--open` alone opens `/`. Use `--host` and `--port` to choose the listener
(`--port 0` selects an available port). Explicit `module:create_app` targets
can return a `pyjs.server.dev.Application` for live Python routes.

`--single-file` explicitly requests one standalone Python file and requires a
file template when combined with `--template`. The `pyjs-examples`
distribution registers both file and directory templates and contains the
source copied by `pyjs create`; templates are not embedded in the scaffolding
implementation.

## Run or inspect Python as JavaScript

For Node-compatible code, PyJS can compile and run a file, module, or command
string directly with its managed Node runtime:

```bash
pyjs app.py
pyjs -m package.module
pyjs -c 'print(6 * 7)'
pyjs -v -c 'print(6 * 7)'  # generated JavaScript followed by Node output
pyjs --src app.py          # generated source only
pyjs --src-all app.py      # entry source and tree-shaken dependencies
pyjs --perf -c 'print(sum(range(10)))'
```

Use `--json` for structured results or `--perf` to compare Python and generated
JavaScript timing. You can inspect browser or Node code with `--src` and
`--src-all`. PyJS checks host compatibility when you build or run the program.
Run DOM, WebGPU, and other browser APIs in an application or browser test.

Application classes can define ordinary synchronous instance methods such as
`__iadd__` for JavaScript augmented assignment. PyJS preserves operand order
and writes the returned value back to the assignment target. Subclass methods
must fit the operand and result types of the declared receiver. Methods accept
exactly one operand parameter, required or defaulted; additional parameters
are unsupported even when defaulted. Method aliases,
custom descriptors and `NotImplemented` fallback are not supported; these
cases produce compilation diagnostics. This does not add mutable collection
operators to the existing list/set record-field surface.

JavaScript virtual method calls adapt supplied operands when a reached
override changes required parameters to defaults, including renamed
positional operands. Omitted values use the runtime method's defaults. Calls
that already route supplied operands correctly and preserve their evaluation
order remain direct, including overrides that add unused optional parameters.
For fixed parameters on instance, class and static methods, PyJS evaluates
keyword arguments in source order even when the exact method is known.
Access instance methods through an instance. If the receiver can vary,
PyJS rejects overrides that switch between an instance method and a class
or static method. JavaScript looks them up on different objects. Class and
static methods can override each other.

Ambiguous same-arity layouts, argument unpacking and variable-length signatures
report compilation diagnostics when their calling conventions differ. Bound
method values with differing required-parameter counts need a fixed-arity
wrapper that calls the method directly.

A native JavaScript method accepting an `Iterable` needs dictionary keys.
A Python override may iterate the dictionary more than once. If both
methods have the same arity, PyJS can reject a call that passes a dictionary
because it can't tell which conversion to use. A direct `Host().read(data)`
selects the host method. With `host = Host()`, PyJS may also consider
reachable overrides because a native constructor can return an existing
object. Pass `list(data)` if both methods only need the keys.

Node provisioning uses [sdkmgr](https://github.com/pyjs/sdkmgr), which reuses
mise or nvm and installs the requested version only when necessary. Explicit
`Node(executable=...)` and `PYJS_NODE` selections still take precedence and
require Node 20 or newer. Previous PyJS-managed Node caches are left untouched;
new installations belong to the selected manager. Configure mirrors through
that manager, not the retired `PYJS_NODE_MIRROR` setting. Constructing a `Node`
does not install anything; `ensure()` provisions it before execution. Path
properties only discover existing installations and report a missing runtime.
The optional `root` argument now controls sdkmgr's manager-bootstrap storage,
not the Node installation directory.

## Build an entry point

The application server builds and serves browser assets automatically. To
write the generated JavaScript, CSS, and HTML explicitly:

```bash
pyjs build hello_pyjs.hello_pyjs:main
```

Use `--only-js` when only the browser bundle is needed.

### Stock Electron applications

Package a Python UI as a desktop application:

```bash
pyjs build my_app:main --target electron -o dist/my-app
```

The build includes the generated HTML, CSS, JavaScript and Python source maps,
plus the stock Electron runtime. Python and an HTTP server are not needed to run
it. Run `dist/my-app/electron` on Linux, `dist/my-app/electron.exe` on Windows,
or open `dist/my-app/Electron.app` on macOS. These are application directories,
not signed installers; distribution, signing and updates remain separate steps.
The first build provisions Electron 45.0.0 through its exact npm package using
PyJS's managed Node tooling. The build runs Electron's own installer, which
verifies its published checksums. This requires network access. Use
`--electron-runtime PATH` to reuse an existing host-platform Electron
distribution offline. The output must not already exist. Use a distinct output
directory for each concurrent build; concurrent modification of the destination
is unsupported. Runtime links used for application resources must resolve inside
the copied distribution, and the runtime must not contain a pre-existing app.

Linux still requires a working Chromium sandbox. Systems that restrict
unprivileged user namespaces may require an administrator-configured AppArmor
policy or a correctly installed root-owned setuid sandbox helper. Packaging does
not configure the operating system or disable Electron's sandbox; handle this in
your installation process.

The default window uses a sandboxed renderer with context isolation and no
Node globals. UI code, state and DOM access stay in the renderer. Existing
HTTP backend routes are not automatically translated into desktop services.
Pages load from `file://`, which can read user-accessible local files despite
the renderer sandbox. There is no default Content Security Policy restricting
outbound connections. These defaults are for trusted application UI, not a
boundary for running untrusted content. For Node filesystem operations (such as
writes) or other OS services, pass `--electron-host host-directory`.
A Python host package contains `main.py` with an async `main(context)` entry
and, optionally, `preload.py` with a zero-argument `main()`. The build compiles
both entries and their reachable dependencies into self-contained CommonJS
files with Python source maps. Nothing is compiled at application launch.
For example, `desktop_host/main.py`:

```python
from pyjs import js
from pyjs.electron import HostContext, WindowOptions

@js
async def main(context: HostContext):
    window = context.createWindow(WindowOptions("My application"))
    await window.loadFile(context.renderer)
```

`pyjs.electron` exposes typed window, IPC, context-bridge and debugger operations;
`pyjs.node` exposes typed filesystem, process and timer operations. These are
JavaScript-host APIs, not CPython implementations of Node. A sandboxed preload
can use Electron's bridge/IPC APIs but cannot use Node filesystem or subprocess
bindings. Keep it limited to a small, fixed capability surface. Its Python
imports are bundled; it does not load other JavaScript files at runtime.
The host package must be importable and have a unique module name in a build
process. Existing JavaScript hosts with `main.cjs` exporting `async start(context)`
remain supported; their files are copied unchanged. If both main files exist,
Python takes precedence.

Electron buffers cookie writes. Await `session.cookies.flushStore()` to request
that the selected session attempt its pending writes without waiting for the
periodic flush. Native promise rejections propagate, but Electron can resolve
the promise even when a disk write fails: completion is not proof of durable
storage. The call preserves cookie expiry and does not make in-memory
partitions persistent.

Use `pyjs.electron.window.on_close(window, callback)` to handle a native
close request. Calling `event.preventDefault()` synchronously keeps the
window open while the application saves state. `window.close()` requests a
normal close; `window.destroy()` bypasses the close event.

A host can notify its renderer with `window.webContents.send(channel, text)`.
In the preload, `pyjs.electron.listen(channel, callback)` delivers the text
and returns an unsubscribe function. Removing a subscription does not remove
other listeners. Expose fixed-channel callbacks through `expose`; the listener
adapter deliberately does not forward the Electron event into the renderer.

`pyjs.electron.notifications` exposes native main-process notifications. After
app readiness, check `is_supported()`, construct `NotificationOptions(title,
body=...)`, and call `create_notification(options)`. Retain the returned object,
register `notification.on("show", callback)` and `on_failed(notification,
callback)` before `show()`, and handle `"click"` and `"close"` as needed.
Ordinary event callbacks receive an Electron `Event`; `on_failed` forwards only
the error string and returns an unsubscribe function. For ordinary listeners,
retain the callback passed to `on` and pass it to `removeListener` for removal.
`close()` dismisses the owned notification.

To await native publication with an asynchronous event timeout, use
`await show_notification(notification, timeout_ms=5000)`. It dismisses the
object's previous alert before subscribing, then resolves on `show` or rejects
on failure, early close, timeout or a synchronous exception. It removes only
its own listeners; click handlers remain. Do not show the same object
concurrently. After rejection, close any uncertain alert before retrying.

The timer cannot interrupt synchronous native work. Electron 45 on Linux uses
blocking libnotify/D-Bus publication: a slow notification daemon stalls the
main event loop. The helper can resolve after `timeout_ms` or fail only at the
native timeout (observed around 25 seconds); it is not a hard wall-clock
deadline. Other main-process work and IPC are delayed during that call.

Packaged hosts can isolate these calls from editing and other host work:

```python
from pyjs.electron.notifications import NotificationOptions, notification_service

alerts = notification_service("org.example.notes", "Example Notes")
if await alerts.supported():
    await alerts.show("reminder-1", NotificationOptions("Review notes"), open_note)
await alerts.close("reminder-1")
alerts.dispose()
```

Create the service after app readiness. It lazily starts one Electron helper
with a separate temporary profile and unchanged sandboxing. Native capability,
publication and dismissal calls run there. Requests time out after 5 seconds
by default (`timeout_ms`); this timer is independent of the native call but
still needs the host event loop to run. Up to 128 live alerts and 128 requests
are allowed per service. Duplicate live keys reject. Click callbacks take no
arguments; closing an alert revokes its callback before awaiting dismissal.
Native expiry/dismissal events release the alert's key and capacity slot.
Request overload rejects only the new request. A busy `close()` still revokes
clicks; retry closing after capacity becomes available to dismiss that alert.
Linux uses `<application_id>.desktop`; pass `desktop_name` to the factory when
the installed desktop-entry filename differs.

A timeout or worker failure terminates the helper, rejects pending requests
and revokes all its click callbacks. The next request starts a fresh helper.
This cannot retract an uncertain alert from OS notification history; retrying
can duplicate it. `dispose()` permanently stops the service without waiting
for native dismissal. Await `close()` for each alert before disposing if native
cleanup is needed. Normal app quit terminates helpers and waits up to two
seconds for temporary-profile cleanup, including after disposal. Forced exit
or unavailable storage can leave temporary files. Cleanup reissues `app.quit()`,
so host `before-quit` and `will-quit` handlers must tolerate repeated calls;
guard one-time confirmation or save operations. This API requires the
generated Electron bootstrap; it does not work in standalone Node bundles.
Linux has real native acceptance coverage; macOS signing and Windows installed
application identity still need deployment validation.

Presenter support and a returning `show()` do not prove publication; wait for
the native event, subject to these timeout limits. Publication is not proof
that the user saw an alert. Signing, OS permission and Windows application
registration remain deployment responsibilities. Optional `id` and `groupId`
are supported on macOS/Windows, with a 64-UTF-16-unit Windows limit, but not on
Linux. Reusing the same object replaces its previous alert; cross-process
deduplication is not guaranteed on Linux. Applications own consent, durable
schedules, retry receipts, account isolation and click routing. This API does
not schedule delivery after the application exits. Electron 45 does not
implement persistent service-worker notifications.

The native Linux notification acceptance test is opt-in. Set
`PYJS_ELECTRON_RUNTIME` to an installed Electron distribution and run:

```bash
pytest tests/test_electron_notifications.py \
  tests/test_electron_notification_service.py
```

This uses a private D-Bus session
and a test notification service, not the user's desktop notification daemon.
It requires `dbus-run-session`, system Python with `dbus` and `gi`, and a working
Electron sandbox. The default Node contract tests do not require Electron.

Build standalone Node programs from an importable Python module with:

```bash
pyjs build my_service:main --target node -o dist/service.cjs
node --enable-source-maps dist/service.cjs
```

The builder imports the Python module, so unguarded top-level calls run
during the build. Keep terminal I/O inside the exported function. Put a
Python-only launch under `if __name__ == "__main__":`. The bundle exports
`main` without calling it when required. Direct execution awaits the
function, ignores its return value and reports failures with a nonzero exit
status. To display a result, print it inside the function. Source maps
point back to Python. Use `pyjs.node.json` to exchange ordinary Python dictionaries
with JSON host APIs. Other Python standard-library modules are not automatically
translated into Node APIs.

For bounded host reads, `pyjs.node.files` provides `open_readonly`, `fstat`
and `read_into` with caller-owned byte buffers and descriptors. It also exposes
`lstat`, `fsync` and no-replace hard-link publication through `link`. Close
descriptors in `finally` with `pyjs.node.close_descriptor`. Requested
`nofollow`/`nonblocking` flags fail explicitly when the platform lacks them;
no-follow protects only the final path component. These low-level operations
do not provide path containment, a snapshot, a lock or a filesystem transaction.
`FileInfo` uses Node's Number-valued metadata. Compare `dev` and `ino` as file
identity only after checking `Number.isSafeInteger` for both values; large
filesystem identifiers can lose precision, especially on Windows.
`open_directory` returns an async `Directory` handle for incremental `read()`
calls (ending with `None`); call `close()` in `finally`. Unlike `readdir`, it
does not first materialize every entry in a large directory. Keep backup,
recovery and directory validation in the application host.

Python-authored Node tests use `@js` and `pytest.mark.pyjs_node` and run with
`pytest --pyjs-target=node`. Each zero-argument, module-level test is compiled
and executed in an isolated Node process, including async tests. Fixtures and
parametrized arguments are not transported into Node; host-side autouse fixtures
may prepare external resources or environment variables. Ordinary pytest runs
skip Node-only tests. An entry that exits with an unfinished await fails rather
than silently passing. Tests time out after 60 seconds; timeout and interruption
cleanup also terminates child processes still descended from the test, including
detached children. Tests must not daemonize processes that outlive their parents.
Generated bundles belong in build/test output, not Git.

A custom host owns its preload, IPC handlers and window creation, including
validating service inputs and keeping any Node dependencies self-contained.
`createWindow` applies the default window restrictions; callers can customize
options explicitly. Keep IPC coarse-grained: send a file or a batch of results,
while updating the UI locally. The host runs with Node privileges; only package
trusted application code. Source maps embed the Python sources for debugging.

## Application model

An application entry point returns a server-rendered DOM tree. Classes
decorated with `@js` are available to the browser compiler, and reachable
methods are included in the generated bundle. `CustomElement` subclasses
render on the server and hydrate as browser-native custom elements. `ref()`
reconnects Python attributes to existing server-rendered nodes rather than
recreating them.

Module values cross the same explicit compilation boundary through a `JS`
annotation. Combine it with `Final` for constants, such as
`heartbeat_interval: Final[JS] = 5_000`; unmarked module values remain
server-only and cannot be included by an accidental browser-side reference.

Values that must survive rendering and hydration can live on the custom
element as DOM attributes. The `state()` descriptor and `@effect(...)` provide
a small typed reactive layer for updating the DOM imperatively. Server-only
handlers and browser methods can coexist in the same module.

## Feature overview

### Tree shaking

PyJS starts at the selected entry point and includes reachable browser code.
In this example, `sleep()` and `run()` are reachable; `eat()` and `bark()` are
omitted:

```python
from pyjs import js


@js
class Animal:
    def sleep(self):
        pass

    def eat(self):
        pass


@js
class Dog(Animal):
    def run(self):
        pass

    def bark(self):
        pass


def main():
    dog = Dog()
    dog.sleep()
    dog.run()
```

Ordinary event handlers and called methods do not need `include=True`. That
option remains an escape hatch for unusual methods invoked dynamically by
JavaScript.

### Type inference and checking

The analyzer infers types from literals, constructors, calls, and control flow.
Empty collections and public boundaries generally need annotations because
their element or return type cannot be recovered from a value:

```python
from pyjs import js


@js
class Animal:
    def __init__(self, name: str):
        self.name = name

    def get_name(self) -> str:
        return self.name


def main():
    values = {"one": 1, "two": 2}
    animal = Animal("Hazel")
    print(values["one"])
    print(animal.get_name())
```

Type errors are reported during analysis instead of being deferred to generated
JavaScript. Diagnostics are improving and do not yet cover every invalid
program equally well.

### Type narrowing

Union types narrow through `isinstance()`, branches, assertions, and null
checks:

```python
from pyjs import js


@js
def length(items: dict[str, int] | list[int] | str) -> int:
    if isinstance(items, dict):
        return len(items)
    if isinstance(items, list):
        return len(items)
    assert isinstance(items, str)
    return len(items)


def main():
    length(["one"])
    length({"one": 1, "two": 2})
    length("four")
```

`is None` and `is not None` compile to nullish JavaScript comparisons, covering
both JavaScript `null` and `undefined`, while identity comparisons between
ordinary objects retain identity semantics.

A `@property` access invokes its getter each time. A guard on one result does
not narrow a later access, even for a read-only property. Capture the result
before narrowing it:

```python
value = item.optional_property
if value is not None:
    print(value.upper())
```

This also applies to fields reached through a property, such as
`item.current_record.name`. Getter calls are not cached or removed.

For ordinary stored fields, PyJS tracks simple aliases, distinct fresh
instances and writes through small helper functions. If an intervening
operation might change the field, the next read uses its declared type.
For example, appending to a built-in list preserves the check, but building
a dictionary with a custom key can invoke `__hash__` or `__eq__`. The
analyzer also falls back to the declared type when a helper is too complex
to analyze or the intervening code exceeds its tracking budget.
Capture the value in a local to keep using the original across a mutation:

```python
item = box.item
if isinstance(item, Published):
    box.replace()
    item.share()
```

Attribute access on `T | None` checks the receiver at runtime. If it is
`None`, PyJS raises `AttributeError` before evaluating method arguments.
An assignment evaluates its right-hand side first, as in Python. This
rule does not allow passing `None` to a function expecting `T`. Other
union members must all support the operation. PyJS retains overrides
for possible receiver types unless it can prove the exact implementation.
Direct WebAssembly supports the lookup check on nullable references, but
traps on a missing receiver because it has no Python exception handlers.

When formatting a union, `print` may reach more than one implementation of
`__str__`. Choose platform-specific implementations at the entry point. A
browser build rejects reachable terminal input and Node file or process
bindings. Node scripts and bundles reject managed browser npm imports and
browser globals such as `window` and `document`. These checks use declared
host requirements; they do not inspect arbitrary inline code.

A callback such as `lambda: row.item` reads the field when you call it.
If you want the value you just checked, save it in a local and capture
that local instead. For example, after `isinstance(row.item, Text)`,
`item = row.item` followed by `read = lambda: item` lets PyJS omit the
other renderers, provided you don't reassign `item`.

In JavaScript builds, `lambda item=row.item: item` evaluates the default
when you create the callback. A later assignment to `row.item` won't change
that default. If the value is mutable, the callback keeps a reference to it.

If the local can be reassigned, a lambda or generator can see the new
value. JavaScript compilation uses the local's declared type in that case.
Native LLVM code can raise `TypeError` if a captured union value no longer
matches an earlier narrowing. Check the value inside the callback. In a
generator expression, put the check after the last `for` so it runs before
each yield.

### Operator overloading

Built-in operators use their normal JavaScript equivalents for compatible
primitive values and dispatch to Python special methods for user-defined
classes:

```python
from pyjs import js


@js
class ListAdder:
    def __init__(self):
        self.values: list[str] = []

    def __add__(self, other: str):
        self.values.append(other)
        return self

    def __str__(self) -> str:
        return "|".join(self.values)


def main():
    values = ListAdder()
    values += "a"
    values += "b"
    print(values)
```

### Generic types

The analyzer preserves concrete element and key/value types for built-in
collections such as `list[T]`, `dict[K, V]`, and `tuple[...]`. User-defined
generic specialization exists in the analyzer but remains experimental and is
not yet a stable application-facing feature.

Typed tuples and lists can be unpacked into local names. Tuple and literal-list
arity is checked during compilation; dynamic lists retain Python's runtime
arity errors. Nested, starred, and chained unpacking targets are not yet
supported.

### Async code and exceptions

Async functions and `await` lower to JavaScript promises. Typed browser APIs
such as `fetch()`, WebSockets, and WebGPU use the same syntax as asynchronous
Python code. Basic raising and exception handling are supported, but exception
semantics are not yet a complete match for CPython.

Use `pyjs.web.async_lock.AsyncLock` to serialize overlapping browser callbacks
that read state, await a request, and then update that state. Acquire before
reading the shared state, and release in `finally` so errors cannot strand the
queue:

```python
await lock.acquire()
try:
    await save_changes()
finally:
    lock.release()
```

Acquisition is FIFO and non-reentrant. The browser implementation does not
provide task cancellation or cross-thread synchronization; host-side tests use
an `asyncio.Lock` with the same acquire/release interface. Create host locks
per event loop; do not reuse a contended lock across separate `asyncio.run()`
calls.

### Metaprogramming and compiler extensions

Module and class bodies execute in Python before analysis, so ordinary Python
metaprogramming can construct the definitions that PyJS later analyzes. The
`@js` decorator also supports client replacements and inline call generation
for typed browser API bindings. Compilation extensions can rewrite function
ASTs and inject imports before analysis; the browser-testing integration uses
this mechanism for assertion diagnostics.

These are advanced integration tools. Application code should normally use
typed Python and the APIs already provided by `pyjs.web.dom`,
`pyjs.web.domx`, and `pyjs.web.ui`.

## Web UI and state

`pyjs.web.ui` contains reusable custom-element components inspired by shadcn/ui
and adapted for normal Python imports, subclassing, and imperative DOM
composition. The catalog includes forms, dialogs, menus, popovers, tabs,
accordions, data display, navigation, charts, and layout primitives.

```python
from pyjs.web.ui.button import Button
from pyjs.web.ui.card import (
    Card,
    CardContent,
    CardFooter,
    CardHeader,
    CardTitle,
)

profile = Card(
    CardHeader(CardTitle("Profile")),
    CardContent("Update your public details."),
    CardFooter(Button("Save changes")),
)
```

Reactive state is backed by custom-element attributes:

```python
from pyjs import effect, js, state
from pyjs.web.domx import CustomElement, ref, tag


@js
class Counter(CustomElement):
    count = state(0)

    def __init__(self):
        super().__init__()
        self.value = ref(tag("output"))
        tag(self, self.value)

    @effect(count)
    def render_count(self):
        self.value.textContent = str(self.count)
```

Effects run during server rendering. Hydration reuses that rendered result
rather than repeating the initial effect in the browser.

## Testing

PyJS registers a pytest plugin that can run portable tests in Python or compile
them for isolated browser iframes:

```bash
python -m pytest -q
python -m pytest -q --pyjs-target=web
```

Browser tests use isolated headless Chrome by default. Install it with
`sdkmgr browser install`, or set `CHROME_BIN` to an existing Chrome or Chromium
executable. Use `--pyjs-headed` to see the isolated window. For interactive use,
`--pyjs-browser=system` opens your normal browser; close its test tabs yourself.

Use `pytest.mark.pyjs_web` for tests that should be compiled and run in the
browser. Unmarked tests run only as ordinary Python tests;
`pytest.mark.pyjs_python` can make that intent explicit. A filename such as
`test_browser_dialog.py` is only an organizational convention and has no
implicit behavior.

Browser tests retain console output and errors. Tests that render meaningful
UI retain their iframe preview, and render assertions can compare screenshots
against checked-in PNG baselines.

Fresh browser/Android compilation reloads project client and test modules,
not dependencies installed inside a project-local virtual environment. When
Django's app registry is already initialized, registered model modules, loaded
admin autodiscovery modules and their parent packages retain their identity.
Restart the test process after changing those modules; unrelated client
children still reload normally. Other import-time registries must tolerate
reloading or stay outside client/test module imports. After each build, host
modules and package bindings are restored, including on compilation errors,
so Django views and model methods continue using their original imports.
Build generations mutate process-global imports and must run serially.

## Commands

| Command | Purpose |
| --- | --- |
| `pyjs --version` | Show the installed version |
| `pyjs FILE.py`, `pyjs -m MODULE`, `pyjs -c CODE` | Run with managed Node |
| `pyjs --src INPUT` | Print generated JavaScript without running it |
| `pyjs --src-all INPUT` | Include all tree-shaken dependency sources |
| `pyjs --perf INPUT` | Compare Python and generated-JavaScript performance |
| `pyjs create NAME [DESTINATION]` | Create a starter project |
| `pyjs serve [TARGET]` | Serve a configured project, module, or Python file |
| `pyjs template` | List templates registered by installed packages |
| `pyjs template NAME` | Print the complete materialized template source |
| `pyjs template NAME --src` | Print the transpiled entry-module JavaScript |
| `pyjs build MODULE[:ENTRY]` | Write generated JavaScript, CSS, and HTML |
| `pyjs docs build` | Build a static documentation site |
| `pyjs docs serve` | Build and serve documentation locally |
| `pyjs inspect URL` | Capture a screenshot and structured browser diagnostics |
| `pyjs npm sync [TARGET]` | Install exact reachable JavaScript dependencies |
| `pyjs skill` | Print version-matched instructions for coding agents |

The built-in development server is run from Python source with
`pyjs.server.dev.serve(__file__)`; generated starters and examples already
provide this entry point.

For reproducible cross-runtime comparisons, see the [performance lab](perf/README.md).
It runs shared Python workloads on CPython, JavaScript, LLVM and JVM, alongside
handwritten JavaScript, Rust and Java references, and saves JSON with raw evidence and explicit
correctness or support failures. Open the live Python-authored UI with
`uv run pyjs serve perf.app:create_app --open /perf/`; no report HTML is written.
Configured docs servers can also mount live routes with
`pyjs docs serve --app module:mount --open /some/path/`, where `mount(application)`
registers routes alongside the documentation.

Web compatibility modules can declare exact npm dependencies as module
metadata. `pyjs npm sync` analyzes the configured application and installs only
the packages reachable from its client bundle into `.pyjs/npm`; no user-owned
`package.json` or global npm installation is required.

`pyjs.web.xterm` provides typed terminal options, terminal instances, input
subscriptions and the fitting addon. It pins xterm.js 6.0.0 and FitAddon
0.11.0. Call `create_terminal(TerminalOptions(...))`, mount it with `open`,
and use the async `write(terminal, text)` helper when output ordering matters.
Dispose subscriptions and the terminal when their host is removed. These are
browser bindings; running shell commands requires a separately authorized PTY
service. Applications that redistribute the bundle must retain the MIT notices
from the installed xterm packages.

Existing terminals expose mutable `terminal.options.fontSize`, `fontFamily`,
`scrollback` and `cursorBlink`. Assign these properties to change rendering
preferences without replacing the terminal or its input subscriptions. Call
the fitting addon's `fit()` after font changes to update the visible dimensions.
Reducing scrollback removes older lines from the emulator's screen buffer.

`NpmImport(..., styles=("css/package.css",))` includes package-relative,
self-contained styles in the managed vendor module. Styles mount once per
package/version/path when imported in a document; imports in Node do not
require a DOM. Package styles precede application styles, so application
overrides retain their normal cascade priority. The initial validation is
conservative: CSS imports, URL/image functions and CSS escapes are rejected.
Asset bundling is not supported. Separate declarations are merged
deterministically while preserving declared stylesheet order. All namespace
aliases for a package share that order; contradictory orders are errors,
including conflicts across aliases. Each package stylesheet is emitted once.
The styles are part of vendor cache identity and are delivered by the same
development and packaging paths as other managed npm dependencies.

Synchronize an application after adding its first managed JavaScript wrapper,
then build it normally.

## Current limitations and missing features

PyJS is intentionally a typed subset of Python, and the current releases remain
pre-alpha. This section summarizes the current boundary. Run `pyjs skill` for
guidance matching the installed version and inspect the executable templates
with `pyjs template`.

- Multiple inheritance is not supported.
- Reflection, runtime monkey-patching, `eval()`, and arbitrary dynamic imports
  are outside the compilation model.
- Python standard-library and browser API coverage is incomplete; APIs are
  added as typed PyJS definitions.
- User-defined generic class specialization still has unsupported shapes and
  needs dedicated regression coverage before it is considered stable.
- Some invalid programs still produce low-level analyzer errors instead of
  concise diagnostics with precise source locations.
- Generated bundles include source maps back to Python. Mapping coverage and
  browser-runtime presentation will continue to improve.
- The built-in development server rebuilds when it starts, but does not yet
  trigger browser reload itself. Reloadable Django applications can opt into
  the development browser reload client.
- Browser-target pytest fixtures and helpers are a subset of normal pytest.
  Browser tests support `pytest.raises()` as a context manager, including its
  `match` argument and captured exception value.
- Tree shaking still has an `include=True` escape hatch for unusual methods
  reached only through opaque JavaScript dispatch.
- Reactive effects run immediately for each attribute mutation; updates are
  not currently batched.
- The bundled HTTP server and documentation server are development tools, not
  production servers.
- Android uses direct JVM bytecode and native framework/AndroidX APIs.
  Calculator and Notes demonstrate the supported subset; Notes editor parity
  and broader platform coverage remain in progress.
- Custom Android views can override `onDraw(Canvas)` and
  `onTouchEvent(MotionEvent)` using `pyjs.android.graphics` and
  `pyjs.android.motion`. `pyjs.android.gestures.ScaleGestureDetector` supplies
  native pinch recognition. Callbacks inherited through native superclasses
  are retained without explicit Python calls. Canvas coordinates are physical
  pixels; use display density when sharing logical-pixel geometry with web UI.
  `Canvas.drawCircle(cx, cy, radius, paint)` and
  `drawArc(left, top, right, bottom, start_angle, sweep_angle, use_center, paint)`
  use the paint's fill or stroke style. Arc angles are degrees; positive sweeps
  run clockwise, and `use_center=True` closes the arc through the oval's center.
  Synthetic motion events use `uptime_millis()`, not wall-clock time, and must
  be recycled after dispatch. Pointer IDs remain stable when indexes change.
- `AndroidJVMApplication.permissions` explicitly requests manifest permissions
  such as `("android.permission.INTERNET",)`. No permissions are added by
  default without dependencies. AAR manifests contribute their permissions,
  activities, services, providers and metadata through Android's official
  manifest merger. Incompatible minimum SDKs, unresolved placeholders and
  attribute conflicts fail the build. Set `manifest_overlays=(Path(...),)`
  for explicit application overrides using Android's `tools:` directives.
  The merger uses a cached, checksum-locked host-only classpath and JDK 21;
  Gradle is not needed to build an application.
  `network_security_config="@xml/network_policy"` links an app-owned
  XML resource from `resources`; Android 7 and newer apply that policy instead
  of the manifest's default `usesCleartextTraffic="false"`. For local HTTP
  testing, allow only the emulator host `10.0.2.2` in a development resource,
  not all hosts. Supply a production policy when building for deployment.
  See the [Android network-security guide][android-network-security].
- Static native interface factories can be declared as standalone functions
  using `@jvm.native("java/util/List", name="of", interface=True)`. PyJS emits
  a small Java 8 forwarding class, keeping ordinary generated control flow
  on its existing verifier contract. This does not add interface default
  methods or arbitrary native Python `staticmethod` declarations.
- JVM exception handling supports ordered handlers, reraising, assertions,
  and `finally`, including cleanup across returns, breaks and continues.
  Builtin exceptions can be constructed, stored in fields or collections,
  passed and returned, then raised repeatedly without losing identity. They
  accept an optional string, integer or Boolean message. A nullable string
  or Boolean containing `None` renders as `None`, distinct from omission.
  Integers retain their signed 64-bit value and
  Booleans use Python's `True`/`False` spelling. Assertion messages use the same
  conversion and are evaluated only on failure. Float and container messages
  remain unsupported. Caught values support `str()`, identity and
  `isinstance()`.
  Native Java exceptions retain their native category: `Exception` catches
  Java exceptions, while `BaseException` also catches Java errors. Declare
  specific Java exception classes with `@jvm.native` to catch them directly.
  Controlled Python operations raise Python categories for invalid indexing,
  division by zero, negative shifts, invalid integer parsing and storage
  limits; arbitrary Java API failures are not relabeled.
- JVM strings support code-point iteration, `ord`, `chr`, `hex`, `replace`
  with optional positional or keyword `count`, and slices with a literal unit
  step or omitted step. Dynamic or non-unit steps remain unsupported.
  These operations retain the UTF-16 surrogate limitation described below.
  String ordering compares Unicode code points, not UTF-16 units. Chained
  comparisons short-circuit and evaluate each reached operand once, including
  nested chains and application comparison methods.
- JVM Python property getters support inherited virtual dispatch and retain
  their declared numeric representation. This does not add property setters
  or properties overriding ordinary instance fields.
- JVM application functions, methods, and constructors accept keyword and
  keyword-only arguments while preserving source evaluation order. Defaults
  must be immutable literals. Variadic parameters and keyword arguments to
  native Java declarations remain unsupported. Overrides with keyword-only
  parameters must preserve parameter names, kinds, order, and defaults;
  incompatible runtime binding contracts are rejected. Other virtual calls
  using keywords or omitted defaults are rejected when reachable overrides
  would bind them differently. Fully supplied positional calls still permit
  renamed parameters, and direct child-typed calls use the child's signature.
- Plain Pydantic 2 models compile as typed JVM field containers, with
  keyword-only construction, inherited fields, scalar defaults, nested models,
  and supported JVM collection types. Compiler type checks apply; Pydantic
  coercion and constructor-time `Field` constraints remain server-side.
  Empty list/dictionary defaults and built-in `list`/`dict` default factories
  allocate fresh collections for each model and each missing JSON field.
  Explicit `None` remains distinct from an omitted nullable collection.
  Custom validators/serializers, initialization hooks, aliases, generic models,
  non-empty collection defaults, custom factories, frozen fields, and dynamic
  extras are rejected.
  Field access, `instance.model_dump_json()` and
  `Model.model_validate_json(text)` are supported. JSON methods use the typed
  API codec: finite scalars, string literals, nullable values, lists,
  string-key dictionaries, and acyclic models. A model field containing
  primitive-valued dictionaries, including nested containers, decodes when
  the field is non-nullable with an empty default. Required fields and nullable
  fields or items containing those dictionaries remain unsupported. This does
  not restrict existing non-nullable API-result decoding. JSON methods validate
  structure and the field bounds described below, not Pydantic coercion.
  Nested fields serialize their declared model shape, excluding subclass-only
  fields. Custom JSON method
  overrides and optional Pydantic method arguments are not supported.
  Constructing an unsupported-codec subclass also disables its parent's
  virtual JSON dump calls, even on an explicitly constructed parent. Static
  parent JSON factories remain usable. Field-only construction is unaffected.
  Model equality and dictionary dumping are not yet implemented.
- Client `model_validate_json()` reports malformed input and structural
  mismatches as `ValueError`, including on JavaScript. JSON output rejects
  non-finite floats rather than replacing them with null. JavaScript JSON
  output currently rejects date/datetime values: those types share a client
  representation and cannot yet be serialized unambiguously. Ordinary
  `model_dump()` retains its existing date values.
  JavaScript honors `extra="forbid"` and rejects string values for strict
  integer fields. JSON object keys still decode within union key schemas;
  an exact string key branch wins over numeric conversion. Dynamic
  `extra="allow"` models are rejected at compilation rather than losing data.
  JavaScript model unions prefer the successful schema retaining the most
  supplied model fields, including nested fields; defaults do not increase
  this count. Ties retain declaration order. This is not full Pydantic smart
  coercion. JSON object key order is not a cross-backend canonical format.
- JavaScript model validation and JVM model JSON decoding enforce field-level
  `ge`, `gt`, `le`, `lt`, `min_length`, and `max_length` constraints. Text
  lengths count Unicode code points, not UTF-16 units. Nested fields and
  inherited overrides keep their constraints; optional `None` bypasses bounds.
  Grouped annotations (`Interval`, `Len`, `StringConstraints`) and constrained
  aliases such as `conint` and `constr` use the same bounds. Duplicate JSON
  model fields validate their final value, including replacement nested models.
  Combining text constraints with stripping or case-conversion settings is
  rejected at compilation; those transformations are not implemented yet.
  Omitted defaults are not constraint-validated, matching Pydantic's default
  behavior. This does not implement `validate_default`, item-level `Annotated`
  constraints, nonnumeric bounds such as dates, multiple-of checks,
  or custom validators. JVM direct construction remains field-only. Keep
  server-side validation enabled.
- String `Field(pattern=...)` validation shares the same non-backtracking
  matcher in JavaScript and JVM JSON decoding. It follows default Pydantic
  search semantics: use `^` and `$` for whole-value matching; `$` does not
  match before a trailing newline. Supported patterns contain literals,
  character ranges/negated classes, dot (excluding LF), escaped punctuation
  or `\n`/`\r`/`\t`, `?`/`*`/`+`, and `{n}`/`{n,m}`/`{n,}` repetitions.
  Outer anchors are optional. Unsupported syntax fails compilation, including
  groups, alternation, shorthand/Unicode classes, flags, class set operations,
  compiled Python regex objects and `regex_engine="python-re"`. Patterns are
  limited to 4096 source characters, 256 expanded matching states, and 4096
  integers in their compact program. Repetitions share character-range tables.
  JVM codecs load those tables from compact constants rather than expanding
  each state into generated instructions.
  Matching uses bounded state storage and linear input scanning for a fixed
  pattern; it does not use platform regex backtracking. Constraints apply to
  `str` or `str | None` fields, not annotated collection items.
- `pyjs.server.jvm.JVMTransport` implements the existing `ClientTransport`
  HTTP interface using native Java HTTP(S), including on Android. It sends
  UTF-8 JSON and retains status/body for errors. Headers are explicit;
  redirects are not followed. Responses default to an 8 MiB byte limit.
  Set a finite request timeout for network operations; zero disables the
  connect/read timeouts. These are not total-request deadlines.
  Calls block the calling JVM thread despite the async interface: use an
  explicit worker, never Android's UI thread. Native I/O exceptions propagate.
  An optional `cookies=CookieManager()` from `pyjs.java.net` provides an
  isolated in-memory cookie jar without installing a global cookie handler.
  `get()` and `post_form()` support session bootstrap and ordinary Django
  login/logout, retaining redirects so the app can inspect their status.
  CSRF headers remain explicit and must follow token rotation after login.
  For Django over HTTPS, also send an HTTPS `Referer` from the trusted server
  origin; a CSRF token alone is insufficient. This is the portable choice:
  desktop OpenJDK silently drops explicit `Origin` headers. Native Java HTTP
  does not add these browser headers automatically.
  Managed cookies cannot be combined with explicit Cookie headers. Credential
  headers are not origin-scoped: keep a transport per trusted server/account.
  Do not install a process-global CookieHandler while using managed sessions:
  Java HTTP also consults that global handler. Requests reject one already
  installed rather than mix its credentials with the transport's private jar.
  Cookie persistence, cancellation, and lifecycle-aware delivery remain
  application responsibilities.
  Native `HttpCookie` construction and attribute access plus
  `CookieStore.getCookies()`/`add()` support explicit restoration. Direct
  insertion bypasses response-cookie acceptance policy: validate the original
  origin and attributes before inserting. `getMaxAge()` is a duration, not a
  remaining lifetime; record an absolute expiry when accepting a cookie and
  restore only its remaining duration. Do not renew expiry on every launch.
  Persist and restore `getVersion()` too: a constructed cookie defaults to
  version 1, whose quoted header differs from a version 0 response cookie.
  Android API 21+ `context.get_no_backup_files_dir()` supplies private storage
  excluded from automatic backup, not encryption or protection from deletion.
- JVM clients compile ordinary `API` query, mutation, and action methods into
  typed remote operations, including nested API children and inherited methods.
  Pass an absolute HTTP(S) API root and a finite `timeout_ms`; there is no
  implicit browser origin for the default relative `/api` path on JVM.
  Server operation bodies are not analyzed or emitted. Supported schemas are
  scalar values, string literals, nullable values, lists, string-keyed mappings,
  and the plain Pydantic models described above. Results are decoded by schema;
  Pydantic coercion and unsupported constraints remain server-side. The compiler
  rejects recursive schemas, excessive API graphs, streams, JSON:API resources,
  relationships, variadic operation parameters, and custom API initialization.
  Operation errors preserve their status, code, title, detail, and field path;
  malformed error bodies become a generic `OperationError` retaining the body.
  Calls still block their thread despite their async signatures.
- `pyjs.java.json.JSONReader` provides typed JSON tokens for schema-directed
  decoding without building an untyped object tree. Call `finish()` after
  reading the root value. `skip()` validates unknown values with a default
  nesting limit of 64 containers; number tokens keep their original spelling
  for the schema decoder to check range and precision. Diagnostic positions
  count UTF-16 units. `quote()` produces an ASCII-escaped JSON string.
  `integer()` requires a signed 64-bit integer token; `floating()` accepts
  finite binary64 values, preserving negative zero and ordinary underflow.
  Both reject overflow instead of silently wrapping or producing infinity.
  Generated operation codecs use these tokens without an untyped object tree.
- JVM dictionaries support ordinary integer, float, Boolean and reference
  values with integer or reference keys. Integer keys retain signed 64-bit
  precision and compare by value. Float keys, nullable numeric keys and Boolean
  operands for integer-keyed dictionaries remain explicit compilation boundaries.
  Iteration and live, reusable key views preserve
  insertion order. Updating values does not invalidate an iterator; changing
  its key set raises `RuntimeError`. Scalar `get` requires a matching default;
  omitted/`None` defaults for scalar values remain explicit boundaries.
  `pop` returns and removes present values, evaluates explicit defaults eagerly,
  and raises `KeyError` for absent keys when no default was supplied.
  `copy` creates a shallow, insertion-ordered copy with independent keys.
  Dictionary subscription raises `KeyError` for missing keys without
  evaluating the mapping or key twice. Present `None` values remain valid.
  String and nullable-string keys retain Python-style quoted messages;
  integer keys use their decimal spelling.
  `KeyError()` and `KeyError("")` remain distinct. Formatting uses pinned
  Unicode 16 printability rather than the host JDK's Unicode version.
  The existing UTF-16 representation conflates adjacent high/low surrogate
  code points with the corresponding astral character; quoting cannot recover
  that distinction. Isolated surrogates are escaped.
  Other reference-key lookups are catchable but currently use the generic
  message `key not found`; their original keys remain available through `.args`.
- JVM nullable integers, floats, and Booleans use boxed storage in parameters,
  returns, fields, and collections. `None` stays distinct from zero; equality
  keeps integer precision, including above `2**53`. Truth tests treat `None`
  and zero as false; NaN is true, as in Python. Narrow with `is not None`
  before arithmetic or formatting.
  Represented values retain their wrapping and rounding rules. Mixed numeric
  unions such as `int | float | None` and scalar `isinstance` remain unsupported.
  Numeric identity checks only support comparison against `None`; nullable
  numeric dictionary keys remain unsupported.
  Explicit casts from present nullable numbers use the scalar ABI without
  losing integer precision. As with other static casts, callers must ensure
  the value is not `None` before casting to a non-null type.
- `pyjs.java.time` binds native ISO `LocalDate` values, device-local today and
  explicit fixed clocks/time zones. `local_date_at(fixed_clock(...))` makes
  calendar tests deterministic without replacing the process-wide time zone.
  This is a JVM API (Android API 26+), not a Python `datetime` implementation.
  Android applications using it must set `min_sdk` to at least 26; compilation
  does not yet diagnose lower minima or add core-library desugaring.
- JVM list membership supports matching integer, Boolean and string items,
  including nullable strings. Floats and other mixed item domains remain
  explicit unsupported boundaries.
  Dictionary membership checks keys, including nullable strings/Booleans,
  independently of their values. The dictionary key storage restrictions above
  still apply. Membership syntax evaluates the needle before the container,
  including application and declared native `__contains__` methods. Explicit
  method calls retain receiver-first evaluation order.
- JVM `and`/`or` conditions accept mixed string, integer and Boolean operands,
  preserving short-circuit order in branches, loops, assertions and negation.
  Nullable strings treat both `None` and the empty string as false. Non-final
  float, collection and custom-object operands still require explicit tests.
  This does not add storage for mixed primitive/reference union values.
- JVM fixed tuples support local unpacking, including nested tuples, swaps,
  repeated targets and tuple items in loops. Unpacking into fields or indices,
  starred targets and variable-length inputs remains unsupported.
- JVM `tuple[T, ...]` supports reference-valued items, including nullable
  references and nested tuples. Literals, calls, returns and fields retain
  identity; `len`, signed integer/Boolean indexing and `for` loops work.
  Primitive items, fixed-to-variable tuple conversions, slicing, repetition,
  membership, unpacking and structural equality remain unsupported.
  Equality on a reference array erased to `object` raises `TypeError` rather
  than using Java array identity; `is` and `is not` remain available.
  Use explicit `cast(object, value)` when erasing reference items to `object`;
  this does not add general primitive boxing.
- JVM synchronous context managers support nested cleanup, suppression and
  abrupt exits. Exceptional `__exit__` calls receive a Java class token, the
  actual throwable and a JVM stack-trace array, not Python traceback objects.
  Normal exits receive three `None` values. Nullable Boolean results preserve
  the distinction between `None`, `False` and `True`.
  Native exception construction requires an explicit Java constructor
  declaration. Python's base-exception initializer does not specify Java
  overloads; inherited native declarations are trusted to describe the actual
  Java constructor signatures.
  Writable chaining state, builtin literal `None` messages
  and `UnicodeDecodeError` payloads remain unsupported. Explicit
  reraising keeps the original JVM stack trace rather than adding a Python
  traceback frame. Async context managers remain unsupported.
- JVM managed exceptions expose read-only `.args` containing original
  positional values, independently of formatted text. Keywords and defaulted
  parameters are excluded; a base initializer replaces the tuple without
  changing previously saved tuples. Original references and currently
  supported numeric constructor payloads retain their values, including
  custom float and JVM-width arguments. This does not broaden default
  exception text or builtin constructor signatures. Native Java exceptions
  have no Python argument tuple: concrete access is rejected, while widened
  access raises `TypeError`. Tuple operations retain the limits above.
  Erased numeric payloads compare with Python's numeric equality, but cannot
  be dictionary keys yet: numeric and reference-array keys through an `object`
  view raise `TypeError` instead of using incompatible Java hashing.
- Native Java file bindings and Android `Context.getFilesDir()` support
  app-private storage. The Notes example demonstrates bounded card-order
  snapshots, checked replacement, failure reporting and retry without
  overwriting an unreadable snapshot. See its README for durability and
  host-platform limits.
- `pyjs.android.json.JsonWriter` writes structured JSON through native Java
  character writers. Use `StringWriter` for in-memory output or wrap a
  document provider's `ContentResolver.open_output_stream(uri, "wt")` in an
  `OutputStreamWriter(stream, "UTF-8")`. The resolver may return `None` or
  raise a native I/O/security exception. Close owned writers and streams in
  `finally`; closing `JsonWriter` also closes its underlying writer. A provider
  failure can leave partial output, so do not report success before close.
- Android packages can set `AndroidJVMApplication.application_class` to a
  source-defined `Application` subclass. Initialize framework-owned state in
  `onCreate`, not Python `__init__` (including inherited initializers).
  Compiled tests select the single most-derived Application owner; unrelated
  owners require separate test selections. Application state lasts only for
  the current process, not across process termination.
- `pyjs.java.uuid` provides `random_uuid()` and `parse_uuid()` returning a
  native `UUID` with `toString()`, `version()`, and `variant()`. Parsing follows
  the platform's `UUID.fromString` rules, which can differ across Java and
  Android releases; it is not a strict canonical-text validator. Catch native
  parse errors with `pyjs.java.errors.IllegalArgumentException`.
- `pyjs.java.io.OutputStream.write(buffer, offset, length)` writes a range of
  native `JVMArray[int8]` bytes, including through Android document-provider
  streams. `ByteArrayOutputStream` inherits this operation. Native bounds
  and I/O errors propagate; close owned streams in `finally` and do not report
  a completed export before close succeeds. A failed write can leave partial
  output; this API does not provide atomic replacement or disk synchronization.
- `pyjs.java.io.FileInputStream(File(path))` reads local binary files through
  the existing bounded `read(buffer)` API. `pyjs.java.zip` provides native
  `ZipEntry`, `ZipOutputStream`, `ZipInputStream` and `ZipException` on JVM and
  Android. Open each output entry with `putNextEntry`, write byte ranges, then
  `closeEntry`. `finish` writes the central directory without closing the
  destination; a successful ZIP close closes the underlying stream too.
  Close the ZIP wrapper once in an inner `finally` and the owned underlying
  stream in an outer `finally`: a failed ZIP close can leave it open.
  Input `read` returns -1 at the current entry's end; `getNextEntry` returns
  `None` after the last entry. These are blocking primitives, not filesystem
  extraction helpers. Bound entry counts and decompressed bytes, validate
  paths before extraction, and handle I/O failures and partial output.
  `ZipInputStream` reads local headers, not the central directory; completing
  its entries is not validation of the entire archive structure.
- `pyjs.java.io.InputStreamReader(stream, decoder)` reads native character
  chunks with `read(buffer, offset, length)`. Obtain a strict UTF-8 decoder
  with `pyjs.java.charset.charset_for_name("UTF-8").newDecoder()`. Malformed
  and truncated byte sequences raise `IOException`, not replacement text.
  Use `JVMArray[uint16]` for the buffer and `pyjs.java.string_from_chars()`
  to copy a returned range. Offsets and counts are UTF-16 code units, so a
  chunk may split a surrogate pair; joining chunks preserves the text.
  Reads return -1 at EOF. Bound total input before accumulating chunks and
  close the reader in `finally`, which also closes its underlying stream.
  `StringReader` and `ByteArrayInputStream` support in-memory sources.
- `pyjs.java.base64` provides `base64_encoder()` and `base64_decoder()` for
  native byte arrays. Encoding uses the basic alphabet and padding; decoding
  follows Java's rules, including omitted final padding, rather than enforcing
  canonical input. Catch invalid input with
  `pyjs.java.errors.IllegalArgumentException`. Base64 requires Android API 26+.
  `pyjs.java.security.message_digest(name)` uses installed platform providers;
  unsupported names raise its native `NoSuchAlgorithmException`.
  `update(bytes)` accumulates input, `digest()` returns bytes and resets the
  instance, and `reset()` discards pending input without producing a digest.
- `pyjs.java.crypto` exposes native JCA keys, ciphers and key stores.
  `pyjs.android.keystore` provides API 23+ key-generation parameters for
  non-exportable Android keys. AES-GCM authenticates ciphertext and associated
  context; a changed value or wrong key rejects decryption. These bindings
  do not implement credential storage or backup policy. Android Keystore
  availability requires a device/emulator, not a desktop JVM provider.
- `pyjs.java.concurrent` provides native `Runnable` and `Thread`;
  `pyjs.android.dispatch` provides `Handler` and `main_looper()`.
  `Handler.post()` reports queue acceptance, not completed or durable work.
  Keep UI state on the main thread, pass detached snapshots to workers, and
  acknowledge results on the main loop. These are not durable Android jobs.
  Compiled tests can use `pyjs.android.testing.run_on_main()` without a
  visible Activity.
- Notes demonstrates serialized background saves, detached snapshots,
  main-loop acknowledgements and Activity-scoped status observers.
  `pyjs.java.concurrent.AtomicBoolean` provides release/acquire publication
  for worker results; pending edits still require successful persistence to
  survive process termination.
  `Handler.postDelayed(task, delay_ms)` schedules on the handler's loop without
  an attached view; guard stale callbacks after lifecycle or account changes.
- `pyjs.android.sqlite` exposes Android's database, cursor, prepared-statement
  and exception APIs. Bind values instead of interpolating SQL, close cursors
  and statements, and pair `beginTransaction()` with `endTransaction()` in a
  `finally` block. Call `setTransactionSuccessful()` only after all operations
  succeed. These APIs block and transactions belong to one thread; application
  database work should run on a worker, not the UI thread.
  Cursor rows are limited by Android's `CursorWindow`; use a statement's
  `simpleQueryForString()` for large scalar text instead of a cursor row.
  Android's default corruption handler may delete the database and reopen an
  empty file. Pass a `DatabaseErrorHandler` as `open_database`'s third argument
  to choose recovery policy. Its `onCorruption(database)` callback can inspect
  `database.getPath()` and raise `SQLiteDatabaseCorruptException(message)`
  to refuse opening without that deletion. Raising prevents Android's retry
  and replaces the original diagnostic. A non-deleting callback may instead
  return, retaining native error reporting but allowing the open retry.
  Neither policy repairs corruption or replaces independent backups.
- JVM `sorted()` supports lists, strings, sets and dictionary keys with stable
  ordering, including `key` callbacks and `reverse=True`. It materializes the
  input before evaluating each key once, then uses only `<` and bounds
  comparisons to O(n log n). Sorting itself leaves the input unchanged;
  callbacks may mutate it. Other iterable kinds, tuple keys and fixed-width
  item representations remain explicit compilation boundaries.
  NaNs and inconsistent comparators have no guaranteed order; their output
  and comparison-call sequence may differ from CPython's sorting algorithm.
- JVM callbacks support emitted module functions and non-capturing lambdas
  with fixed positional signatures. Named module functions retain reference
  identity across repeated loads; each evaluated lambda creates a new callback.
  Defaults, bound methods, captures, represented numeric signatures and
  adaptation between different runtime signatures remain unsupported.
- JVM reference-valued sets support literals, empty construction, iteration,
  membership, truth, length, `add`, `discard`, `clear` and shallow `copy`.
  Numeric members, custom equality/hash, set algebra and iterable construction
  remain unsupported; unsupported operations fail during compilation.
  Structural mutation during iteration raises `RuntimeError`, including
  same-size remove/add changes that CPython may let continue.
- JVM `list(existing_list)` and `existing_list.copy()` copy list storage while
  retaining shared references to its items. Empty copies can grow normally.
  Source and result
  must have matching item storage and representation; converting other
  iterable kinds or item layouts remains unsupported.
- JVM `list.pop()` and `list.pop(index)` remove and return the selected item
  in place, preserving aliases, shallow identity and numeric storage. Negative
  indices count from the end. Empty lists and out-of-range indices raise
  `IndexError`; vacated array slots are cleared. Removing the last element is
  constant time; removing an earlier element shifts the following items.
- JVM list slices preserve item storage and shallow identity in an independent
  list. Bounds accept integers, Booleans or `None`; negative bounds and steps
  follow Python clipping rules. A zero step raises `ValueError`. Work and
  additional storage are proportional to the number of selected items.
  Slice assignment, deletion and first-class slice objects remain unsupported.
- JVM list concatenation creates independent list storage while retaining
  shallow item identity. Both operands must have matching item storage and
  representations; other layout combinations remain unsupported.
  Empty operands need a typed list binding; untyped `[]` operands are not
  inferred at this binary-operation boundary.
  List `+=` remains unsupported; use `extend()` for in-place mutation.
- JVM `math.sqrt()` accepts integers, Booleans and floats. Negative inputs
  raise `ValueError`; negative zero, positive infinity and NaN retain their
  floating-point behavior. The implementation uses Java's native square root
  after a Python-compatible domain check. Domain errors currently use the
  message `math domain error`; wording differs from newer CPython releases.
- JVM custom Python exception classes retain inherited catches, typed fields,
  owned identity, custom initializers and module-scoped class identity.
  String/integer/Boolean positional arguments supply text without `super()`;
  keywords and defaulted parameters do not become that original text.
  `super().__init__(message)` can replace the text. Custom `__str__` methods
  keep virtual dispatch through base-typed and union-typed references.
  Field-only non-scalar arguments remain valid. Consuming their unsupported
  default text raises a focused `TypeError`; replacing it with a scalar message
  or providing a custom formatter avoids that unsupported operation.
  Java logging preserves the exception and stack trace if formatting fails,
  using `<exception str() failed>` as its message. Explicitly raised custom
  exceptions retain their formatters even without a Python `str()` call.
  The same applies to exceptions passed to native Java calls, exposed through
  native views, stored in native fields, or returned by Java callbacks,
  including typed map contents, `cast(object, ...)` and nullable native views.
  Conditional values retain a shared custom exception base when returning
  through that base. Raw sibling unions also retain formatting in conditional
  locals, list items and multi-type exception handlers.
  Optional exceptions format absent values as `None` through `str()`, f-strings
  and no-argument `__str__()` calls; present values keep custom dispatch.
  Python-authored subclasses of native Java throwables keep their formatters
  through these Python text operations, including mixed exception unions.
  Their Java `getMessage()` behavior is unchanged.
  `raise error from cause` retains cause identity for Python-managed
  exceptions; `from None` clears it and sets suppression. Read-only
  `__cause__` and `__suppress_context__` expose this state. Replacing causes,
  self-cycles, cleanup and reraising preserve Python semantics; Java stack
  traces show explicit causes. Native Java failures may be causes, but cannot
  receive Python-managed chaining state: concrete native targets are rejected
  at compile time, and widened targets raise `TypeError`. Foreign exceptions
  expose their existing Java cause and report no Python suppression flag.
  On managed exceptions, Java `initCause()` remains visible until Python
  explicitly sets or clears the cause; that Python state then takes priority.
  Use exception instances rather than classes for the raise/cause operands.
  Read-only `__context__` retains the active handled exception when a Python
  raise or runtime check fails, including in called helpers and cleanup.
  `from None` suppresses reporting without discarding this context. Nested
  handlers restore their enclosing state on return and unwind, and separate
  threads never share active handlers. Reusing exceptions breaks implicit
  context cycles without altering explicit causes. Native Java failures may
  be context values, but expose no Python context themselves.
  `pyjs.java.format_exception(error)` renders causes or unsuppressed context
  oldest-first, with Java frames, generated class names and native suppressed
  details. Managed exceptions use that rendering in all Java `printStackTrace`
  overloads too. Native roots keep Java's printer; use `format_exception` to
  include Python context beneath them. Reports handle cycles iteratively and
  do not mutate exception relationships or stack traces. Native suppressed
  subtrees retain Java's cause traversal. Invalid managed formatters render
  `<exception str() failed>` without losing the original failure.
  Reports use the host line separator and preserve PrintWriter auto-flush
  settings. For uncaught chains, Java's thread prefix precedes the oldest
  entry; the escaping exception appears last, following Python chain order.
  Assignment to chaining attributes remains unsupported.
  Explicit optional calls require string-compatible formatter results; narrow
  the receiver before consuming a differently typed custom result.
  `object` locals retain existing inferred union/collection storage, but
  cannot erase exception values or exception-bearing containers. Other plain
  `object` initializers remain unsupported unless the value is already erased,
  such as an argument-tuple item or explicit cast. Use explicit casts to expose
  supported reference values to Java.
  Explicit `__str__()` calls through base views require compatible override
  result types; narrow to the concrete type for a differently typed result.
  Local `super()` aliases keep lexical dispatch; mixed or escaping proxies
  receive a focused compilation diagnostic.
  Python methods are isolated from native Throwable method names. Custom
  `__new__`, unbound builtin initialization and multiple exception bases remain
  unsupported. Construct a custom-initializer class before raising it.

Run `pyjs skill` for the installed-version guidance and `pyjs template` for
complete executable examples.

## Editor analysis

Run `pyjs lsp --root PATH` for experimental, versioned module snapshots and
compiler-backed completion and signature queries. Pass
`--python /path/to/python` to execute analysis with project dependencies in a
separate interpreter containing PyJS. See the
[editor analysis protocol](pyjs/language/README.md) for source synchronization,
execution behavior, and current limitations.

## Contributing

The development environment, repository structure, compiler contracts, and
verification workflow are documented in [CONTRIBUTING.md](CONTRIBUTING.md).

PyJS is distributed under the [BSD 3-Clause License](LICENSE).

[ci]: https://github.com/pyjs/pyjs/actions/workflows/ci.yml
[ci-badge]: https://github.com/pyjs/pyjs/actions/workflows/ci.yml/badge.svg
[pypi]: https://pypi.org/project/pyjs/
[pypi-badge]: https://img.shields.io/pypi/v/pyjs.svg
[python-badge]: https://img.shields.io/pypi/pyversions/pyjs.svg
[license]: LICENSE
[license-badge]: https://img.shields.io/pypi/l/pyjs.svg
[android-network-security]:
  https://developer.android.com/privacy-and-security/security-config
