"""
Domain model for geographically verified places.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.domain.models.bounding_box import BoundingBox

@dataclass(frozen=True)
class CanonicalPlace:
    raw_query: str                  # The original input (e.g. "akyaka")
    name: str                       # The canonical primary name (e.g. "Akyaka")
    display_name: str               # Full formatted string (e.g. "Akyaka, Ula, Muğla, Türkiye")
    country: str                    # e.g. "Türkiye"
    country_code: str               # e.g. "tr"
    administrative_area: str | None # e.g. "Muğla" (state/region/province = il)
    district: str | None            # e.g. "Ula" (town/district = ilçe)
    latitude: float | None          # e.g. 37.0543
    longitude: float | None         # e.g. 28.3248
    place_type: str                 # e.g. "town", "city", "unresolved"
    is_verified: bool = True        # True if resolved from provider, False if fallback
    provider: str = "nominatim"
    bbox: BoundingBox | None = None  # Administrative bounding box from Nominatim
