"""Protect CSV exports against spreadsheet formula injection.

Excel and Google Sheets treat a cell that starts with = + - @ (or a tab/carriage
return) as a formula. Text a user typed into a scenario or error message could
therefore run as a formula when the exported CSV is opened. Prefixing such text
with an apostrophe makes spreadsheets show it as plain text.
"""

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    """Return `value` made safe for CSV. Numbers and None are returned unchanged."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def safe_row(row):
    return tuple(safe_cell(value) for value in row)
