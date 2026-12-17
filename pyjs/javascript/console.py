from contextvars import ContextVar
from dataclasses import dataclass

from pyjs import js


@dataclass
class NodeConsole:
    source_only: bool = False
    terminal_input: bool = False


node_console = ContextVar("node_console", default=None)


def javascript_host() -> str | None:
    # Source listings can inspect either host without building an executable.
    console = node_console.get()
    if console is None:
        return "browser"
    return None if console.source_only else "node"


def terminal_source(*, commonjs: bool) -> str:
    # A synchronous input() blocks the event loop, so queued stream writes
    # cannot drain while the caller waits for a prompt.
    imports = (
        "const __pyjsConsoleFS = require('node:fs');\n"
        "const {format: __pyjsFormat} = require('node:util');"
        if commonjs else
        "import * as __pyjsConsoleFS from 'node:fs';\n"
        "import {format as __pyjsFormat} from 'node:util';"
    )
    return imports + """
const __pyjs$console = {
    log(...args) {
        this.write(__pyjsFormat(...args) + "\\n");
    },
    write(text) {
        const bytes = Buffer.from(text);
        let offset = 0, wait;
        while (offset < bytes.length) {
            try {
                const n = __pyjsConsoleFS.writeSync(1, bytes, offset, bytes.length - offset);
                if (!n) throw new Error("stdout made no progress");
                offset += n;
            } catch (error) {
                if (error.code === "EINTR") continue;
                if (error.code !== "EAGAIN" && error.code !== "EWOULDBLOCK") throw error;
                wait ??= new Int32Array(new SharedArrayBuffer(4));
                Atomics.wait(wait, 0, 0, 1);
            }
        }
    }
};
"""


@js
def read_utf8_line(prompt: str) -> str | None: ...


read_utf8_line.source("""\
const fs = __pyjsConsoleFS;
__pyjs$console.write(prompt);
const bytes = [], byte = Buffer.allocUnsafe(1);
while (true) {
    if (!fs.readSync(0, byte, 0, 1, null))
        return bytes.length ? Buffer.from(bytes).toString("utf8") : null;
    if (byte[0] === 10) {
        if (process.platform === 'win32' && bytes.at(-1) === 13) bytes.pop();
        return Buffer.from(bytes).toString("utf8");
    }
    bytes.push(byte[0]);
}
""")
