"""Safe CSV export helpers with spreadsheet formula-injection neutralization."""
from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def sanitize_csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, str) and value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def safe_filename_slug(text: str, fallback: str = "vehicle") -> str:
    slug = _SAFE_SLUG_RE.sub("-", text.lower()).strip("-_")
    return slug[:40] if slug else fallback


def build_csv(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return buffer.getvalue()
