"""
Structured Violation Taxonomy for Cartena Validation Telemetry.

Classifies free-form and tagged validation violation messages into
machine-readable categories, day associations, and city associations.
"""

from __future__ import annotations

import enum
import re
from typing import Optional


class ViolationCategory(str, enum.Enum):
    GEOGRAPHIC_INCONSISTENCY = "geographic_inconsistency"
    ROUTE_INEFFICIENCY = "route_inefficiency"
    IMPOSSIBLE_SCHEDULE = "impossible_schedule"
    INVALID_TRAVEL_LEG = "invalid_travel_leg"
    UNSUPPORTED_POI = "unsupported_poi"
    MISSING_REQUIRED_FIELD = "missing_required_field"
    DUPLICATE_ACTIVITY = "duplicate_activity"
    DATE_INCONSISTENCY = "date_inconsistency"
    BUDGET_VIOLATION = "budget_violation"
    MEAL_INCONSISTENCY = "meal_inconsistency"
    CITY_MISMATCH = "city_mismatch"
    DURATION_MISMATCH = "duration_mismatch"
    TEMPO_MISMATCH = "tempo_mismatch"
    OTHER = "other"


def classify_violation(violation_text: str) -> tuple[ViolationCategory, Optional[int], Optional[str]]:
    """
    Classifies a raw violation string into a structured (category, day, city) tuple.
    """
    text_lower = violation_text.lower()

    # ── 1. Extract Day (if present) ──────────────────────────────────────────
    day: Optional[int] = None
    day_match = re.search(r"(?:day\s+|\[.*?day\s+)(\d+)", text_lower)
    if day_match:
        try:
            day = int(day_match.group(1))
        except ValueError:
            pass

    # ── 2. Extract City (if present in quotes or tagged) ─────────────────────
    city: Optional[str] = None
    city_match = re.search(r"expected\s+'([^']+)'", violation_text, re.IGNORECASE)
    if city_match:
        city = city_match.group(1).strip()
    elif "city mismatch" in text_lower:
        quoted = re.findall(r"'([^']+)'", violation_text)
        if quoted:
            city = quoted[-1].strip()

    # ── 3. Categorize by Tag or Content ──────────────────────────────────────
    if "[city_mismatch" in text_lower or "city mismatch" in text_lower:
        return ViolationCategory.CITY_MISMATCH, day, city

    if "[duration_mismatch" in text_lower or "duration mismatch" in text_lower or "must generate exactly" in text_lower:
        return ViolationCategory.DURATION_MISMATCH, day, city

    if "[geographic_inefficiency" in text_lower or "route inefficiency" in text_lower or "backtracking" in text_lower:
        return ViolationCategory.ROUTE_INEFFICIENCY, day, city

    if "geographic" in text_lower or "outside" in text_lower or "bounding box" in text_lower or "km jump" in text_lower:
        return ViolationCategory.GEOGRAPHIC_INCONSISTENCY, day, city

    if "[unverified_venue" in text_lower or "unsupported poi" in text_lower or "hallucinated venue" in text_lower:
        return ViolationCategory.UNSUPPORTED_POI, day, city

    if "duplicate" in text_lower or "repeated" in text_lower:
        return ViolationCategory.DUPLICATE_ACTIVITY, day, city

    if "budget" in text_lower or "expensive" in text_lower:
        return ViolationCategory.BUDGET_VIOLATION, day, city

    if "breakfast" in text_lower or "lunch" in text_lower or "dinner" in text_lower or "dining" in text_lower or "meal" in text_lower:
        return ViolationCategory.MEAL_INCONSISTENCY, day, city

    if "tempo" in text_lower or "activities per day" in text_lower or "fast-paced" in text_lower:
        return ViolationCategory.TEMPO_MISMATCH, day, city

    if "schedule" in text_lower or "time ordering" in text_lower or "impossible" in text_lower:
        return ViolationCategory.IMPOSSIBLE_SCHEDULE, day, city

    if "travel leg" in text_lower or "transport" in text_lower or "transition" in text_lower:
        return ViolationCategory.INVALID_TRAVEL_LEG, day, city

    if "date" in text_lower or "invalid date" in text_lower:
        return ViolationCategory.DATE_INCONSISTENCY, day, city

    if "missing" in text_lower or "required field" in text_lower or "not provided" in text_lower:
        return ViolationCategory.MISSING_REQUIRED_FIELD, day, city

    return ViolationCategory.OTHER, day, city
