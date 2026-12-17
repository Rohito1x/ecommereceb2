"""Spreadsheet/CSV formula-injection neutralization helpers."""

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: object) -> str:
    """Neutralize spreadsheet formula triggers even after leading whitespace."""
    if value is None:
        return ""
    s = str(value)
    stripped = s.lstrip(" \t\r\n")
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return "'" + s
    if s and s[0] in _FORMULA_PREFIXES:
        return "'" + s
    return s
