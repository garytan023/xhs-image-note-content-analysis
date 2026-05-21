"""Metric normalization and threshold computation."""

from __future__ import annotations

from statistics import median
from typing import Any, Sequence


def to_float(value: Any, default: float | None = None) -> float | None:
    """Coerce Excel cell to float. Returns `default` on blank or unparseable."""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text in {"—", "-", "—", "—", "N/A", "n/a"}:
        return default
    text = text.replace("%", "").replace(",", "").replace(" ", "")
    try:
        return float(text)
    except ValueError:
        return default


def to_percent(value: Any, default: float | None = None) -> float | None:
    """Coerce Excel cell that may already be a fraction (0.06) or a percent string ('6%')."""
    raw_text = str(value).strip() if value is not None else ""
    parsed = to_float(value, default=None)
    if parsed is None:
        return default
    if "%" in raw_text and parsed > 1.0:
        parsed = parsed / 100.0
    return parsed


def median_of(values: Sequence[float | None]) -> float | None:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return float(median(clean))
