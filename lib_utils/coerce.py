"""Neutral utility for coercing user-entered values to canonical types.

Numeric domain note (plan-07): the cell-value domain is IEEE-754 double
(ISO/IEC 26300 Number type, Excel parity). An integer is kept only when it
round-trips through f64 exactly — anything else is handed to the double
domain so Python and the zig engine store numerically identical values,
and nothing unencodable (unbounded int > u64/i64) ever reaches the wire
or fixture serialization.
"""

import re
from typing import Any

# Digit-bearing numeric shape — float() also accepts "inf"/"nan"/"infinity"
# and int() accepts "1_0" (PEP 515) and Unicode digits; Excel treats all of
# those as text. [0-9], not \d, deliberately.
_NUMERIC_RE = re.compile(r"[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?")


# msgpack int-tag envelope: i64 below zero, u64 above.
_INT64_MIN = -(2**63)
_UINT64_MAX = 2**64 - 1


def int_to_f64_domain(v: int) -> Any:
    """Keep the int iff it is exactly f64-representable AND fits the wire
    int-tag envelope; else the nearest double (which is the only form the
    wire can carry — and the same value the JS front end produces)."""
    try:
        if _INT64_MIN <= v <= _UINT64_MAX and v == int(float(v)):
            return v
        return float(v)
    except OverflowError:
        # |v| > DBL_MAX: float(int) overflows — parse the text instead,
        # ±Inf → engine's #RANGE! convention.
        return float(str(v))


def coerce_user_value(value: Any) -> Any:
    """Best-effort coercion for values coming from GUI edits."""

    if value is None:
        return None

    if isinstance(value, str):
        s = value.strip()
        if s == "":
            return None
        if _NUMERIC_RE.fullmatch(s) is None:
            return s
        try:
            if "." in s or "e" in s.lower():
                return float(s)
            return int_to_f64_domain(int(s))
        except (ValueError, OverflowError):
            return float(s)  # huge literal → ±Inf → #RANGE!

    # Non-str ints get the same domain rule: a caller passing int 2**100 hits
    # the same msgpack OverflowError. bools pass through.
    if isinstance(value, int) and not isinstance(value, bool):
        return int_to_f64_domain(value)

    return value
