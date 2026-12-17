from pyjs import int64, js
from pyjs.decorators import integer_index_parameters
from pyjs.javascript import BigInt64Array, Number
from pyjs.web.crypto import crypto


@integer_index_parameters("a", "b")
@js
def randint(a: int, b: int) -> int:
    if isinstance(a, bool):
        a = int(a)
    if isinstance(b, bool):
        b = int(b)
    if not Number.isSafeInteger(a) or not Number.isSafeInteger(b):
        raise ValueError("randint bounds must be safe integers")
    if a > b:
        raise ValueError("empty range for randint()")
    if a == b:
        return a

    # Every safe-integer interval fits in 54 bits. Use the largest power
    # of two representable as a positive int64 and reject the partial bin.
    low = int64(a)
    span = int64(b) - low + 1
    ceiling = int64(1 << 62)
    limit = ceiling - ceiling % span
    mask = ceiling - 1
    words = BigInt64Array(1)
    while True:
        crypto.getRandomValues(words)
        bits = words[0] & mask
        if bits < limit:
            return int(low + bits % span)
