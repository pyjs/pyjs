"""Python float spelling for console output, including older JVMs."""
from typing import Annotated, ClassVar

from pyjs import jvm
from pyjs.java import i32
from pyjs.java.math import isfinite


@jvm.native("java/math/RoundingMode")
class Rounding:
    HALF_EVEN: ClassVar[Annotated[Rounding, jvm.field(writable=False)]] = None
    CEILING: ClassVar[Annotated[Rounding, jvm.field(writable=False)]] = None


@jvm.native("java/math/MathContext")
class Precision:
    def __init__(self, digits: i32, rounding: Rounding) -> None: ...


@jvm.native("java/math/BigInteger")
class IntegerDigits:
    def toString(self) -> str: ...


@jvm.native("java/math/BigDecimal")
class Decimal:
    def __init__(self, exact: float) -> None: ...
    def round(self, context: Precision) -> Decimal: ...
    def doubleValue(self) -> float: ...
    def precision(self) -> i32: ...
    def scale(self) -> i32: ...
    def stripTrailingZeros(self) -> Decimal: ...
    def toPlainString(self) -> str: ...
    def unscaledValue(self) -> IntegerDigits: ...


@jvm.native("java/lang/Double", name="doubleToRawLongBits")
def _bits(value: float) -> int: ...


def render_float(value: float) -> str:
    if value != value:
        return "nan"
    sign = "-" if _bits(value) < 0 else ""
    if not isfinite(value):
        return sign + "inf"
    if value == 0.0:
        return sign + "0.0"
    magnitude = -value if value < 0.0 else value
    exact = Decimal(magnitude)
    power_of_two = (_bits(magnitude) & 0xfffffffffffff) == 0
    # Match the native renderer: find the shortest rounded decimal that
    # recovers the original IEEE value, then choose Python's notation.
    for precision in range(1, 18):
        candidate = exact.round(Precision(i32(precision), Rounding.HALF_EVEN))
        recovered = candidate.doubleValue()
        # At a power of two the next float above is farther away than the
        # previous one below. Only the upper decimal may round-trip.
        if power_of_two and recovered < magnitude:
            candidate = exact.round(Precision(i32(precision), Rounding.CEILING))
            recovered = candidate.doubleValue()
        if recovered == magnitude:
            decimal = candidate.stripTrailingZeros()
            exponent = int(decimal.precision()) - int(decimal.scale()) - 1
            if -4 <= exponent < 16:
                text = decimal.toPlainString()
                return sign + (text if "." in text else text + ".0")
            digits = decimal.unscaledValue().toString()
            mantissa = digits if len(digits) == 1 else digits[:1] + "." + digits[1:]
            return sign + mantissa + "e" + ("-" if exponent < 0 else "+") + str(abs(exponent)).zfill(2)
    raise ValueError("cannot format floating point value")
