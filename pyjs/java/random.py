from pyjs import jvm


@jvm.native("java/util/concurrent/ThreadLocalRandom")
class _Random:
    def nextLong(self) -> int: ...

    @jvm.native("java/util/concurrent/ThreadLocalRandom", name="nextLong", invocation="virtual")
    def bounded(self, origin: int, bound: int) -> int: ...


@jvm.native("java/util/concurrent/ThreadLocalRandom", name="current")
def _current() -> _Random: ...


def randint(a: int, b: int) -> int:
    if a > b:
        raise ValueError("empty range for randint()")
    if a == b:
        return a
    rng = _current()
    if b < 9223372036854775807:
        return rng.bounded(a, b + 1)
    if a == -9223372036854775808:
        return rng.nextLong()
    return rng.bounded(a - 1, b) + 1
