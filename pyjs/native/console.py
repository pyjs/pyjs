from pyjs import int32, llvm


@llvm.inline("call i32 @getchar()")
def read_byte() -> int32: ...


def read_line(prompt: str = "", /) -> str:
    print(prompt, end="", flush=True)
    data: list[int] = []
    while True:
        byte = read_byte()
        if byte < 0:
            if not data:
                raise EOFError("EOF when reading a line")
            break
        if byte == 10:
            break
        data.append(int(byte))
    return bytes(data).decode("utf-8")
