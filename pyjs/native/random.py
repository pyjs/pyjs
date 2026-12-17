import sys

from pyjs import llvm


@llvm.inline("call i64 @pyjs.random.word()")
def _word() -> int: ...


def word_runtime():
    windows = sys.platform == "win32"
    return [
        "declare i32 @rand_s(ptr)" if windows else "declare i32 @getentropy(ptr, i64)",
        "define private i64 @pyjs.random.word() {",
        "  %slot = alloca i32",
        "  %rc = call i32 @rand_s(ptr %slot)" if windows else "  %rc = call i32 @getentropy(ptr %slot, i64 4)",
        "  %ok = icmp eq i32 %rc, 0", "  br i1 %ok, label %read, label %fail",
        "fail:", "  ret i64 -1", "read:", "  %word = load i32, ptr %slot",
        "  %value = zext i32 %word to i64", "  ret i64 %value", "}",
    ]


def randint(a: int, b: int) -> int:
    if a > b:
        raise ValueError("empty range for randint()")
    if a == b:
        return a
    # When the interval covers more than half the signed domain, sample
    # the whole domain directly: b - a would overflow in this case.
    wide = a < 0 and b > 9223372036854775807 + a
    mask = 0
    if not wide:
        distance = b - a
        mask = distance
        for shift in (1, 2, 4, 8, 16, 32):
            mask |= mask >> shift
    while True:
        high = _word()
        low = _word()
        if high < 0 or low < 0:
            raise OSError("could not obtain random bytes")
        if high >= 2147483648:
            high -= 4294967296
        bits = high * 4294967296 + low
        if wide:
            if a <= bits <= b:
                return bits
        else:
            offset = bits & mask
            if offset <= b - a:
                return a + offset
