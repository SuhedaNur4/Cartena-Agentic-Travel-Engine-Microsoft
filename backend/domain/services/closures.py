"""Domain service: catalogue venues that are closed until a known date."""

from __future__ import annotations

from datetime import date


def is_open(entry: dict, on: date | None = None) -> bool:
    """False before the entry's `opens_on` date. A plan without a date counts as today."""
    opens_on = entry.get("opens_on")
    return not opens_on or (on or date.today()) >= date.fromisoformat(opens_on)
