"""Reading a CSV somebody uploads: any usual separator, a header row, and a limit on its size."""

import csv
import io

from rest_framework.exceptions import ValidationError

MAX_ROWS = 2000


def read_csv(content: str) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(column names, [(line number as a spreadsheet shows it, cells)]). Empty lines are left out."""
    content = content.lstrip("\ufeff").replace("\x00", "")
    head = content[:4096]
    # Only the header decides the separator: addresses in the rows are full of commas.
    first = head.splitlines()[0] if head.strip() else ""
    delimiter = max(",;\t", key=first.count)
    try:
        table = [
            (i, row) for i, row in enumerate(csv.reader(io.StringIO(content), delimiter=delimiter), start=1)
        ]
    except csv.Error:
        raise ValidationError({"content": "This file could not be read as CSV."}) from None
    table = [(i, [c.strip() for c in row]) for i, row in table if any(c.strip() for c in row)]
    if len(table) < 2:
        raise ValidationError({"content": "The file needs a header row and at least one row below it."})
    columns = table[0][1]
    if len(table) - 1 > MAX_ROWS:
        raise ValidationError({"content": f"Import at most {MAX_ROWS} rows at a time."})
    width = len(columns)
    return columns, [(i, (row + [""] * width)[:width]) for i, row in table[1:]]


def find_column(columns: list[str], names: tuple[str, ...]) -> int | None:
    lower = [c.strip().lower().replace("_", " ") for c in columns]
    return next((lower.index(n) for n in names if n in lower), None)
