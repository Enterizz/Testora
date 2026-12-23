from __future__ import annotations
import math
import re

_NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")


SHORTEN_FROM = 100_000


def _is_plain_number(s: str) -> bool:
    return bool(_NUM_RE.match(s.strip())) if s else False


def format_num(v) -> str:









    if v is None:
        return ""
    s = str(v).strip()
    if not s or not _is_plain_number(s):
        return s
    try:
        num = float(s)
    except ValueError:
        return s
    a = abs(num)
    sign = "-" if num < 0 else ""
    if a < SHORTEN_FROM:
        if num == int(num):
            return f"{sign}{int(a)}"
        return s
    exp = int(math.floor(math.log10(a))) if a > 0 else 0
    mant = round(a / (10 ** exp), 2)
    if mant >= 10:
        mant /= 10
        exp += 1
    mant_str = str(int(mant)) if mant == int(mant) else f"{mant:.2f}".rstrip("0").rstrip(".")
    return f"{sign}{mant_str}e{exp}"


def format_range(lo, hi, name: str = "") -> str:






    lo_s, hi_s = format_num(lo), format_num(hi)
    if str(lo).strip() == str(hi).strip():
        return f"{name}: {lo_s}" if name else lo_s
    mid = f" ≤ {name} ≤ " if name else " ≤ "
    return f"{lo_s}{mid}{hi_s}"
