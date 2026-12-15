from typing import Annotated, ClassVar

from pyjs import jvm
from pyjs.java.io import ByteArrayOutputStream, InputStream


@jvm.native("java/lang/System")
class _System:
    stdin: ClassVar[Annotated[InputStream, jvm.field(name="in", writable=False)]] = None


@jvm.native("java/lang/System", name="lineSeparator")
def _line_separator() -> str: ...


def read_line(prompt: str = "", /) -> str:
    print(prompt, end="", flush=True)
    data = ByteArrayOutputStream()
    stream = _System.stdin
    while True:
        byte = stream.read_byte()
        if byte < 0:
            text = data.toString("UTF-8")
            if not text:
                raise EOFError("EOF when reading a line")
            return text
        if byte == 10:
            text = data.toString("UTF-8")
            if _line_separator() == "\r\n" and text.endswith("\r"):
                return text[:-1]
            return text
        data.write_byte(byte)
