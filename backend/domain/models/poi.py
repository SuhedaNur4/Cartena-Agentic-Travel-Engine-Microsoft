"""
Domain model for verified Points of Interest (venues) discovered geographically.
"""

from dataclasses import dataclass
from backend.domain.models.place import CanonicalPlace

@dataclass(frozen=True)
class DiscoveredPOI:
    name: str                       # Venue name (e.g., "Starbucks")
    category: str                   # e.g., "cafe", "museum", "park"
    latitude: float
    longitude: float
    id: str | None = None           # Unique provider ID (e.g. "overpass:12345")
    provider: str | None = None     # e.g., "overpass", "google"
    address: str | None = None
    rating: float | None = None     # Usually None for OSM/Overpass
    review_count: int | None = None # Popularity signal
    price_level: int | None = None  # 1-4
    opening_hours: list[str] | None = None
    description: str | None = None  # Could be derived from OSM tags (e.g. historic details)
    canonical_place: CanonicalPlace | None = None  # The place context where it was found
    city: str | None = None         # Overpass addr:city or derived
    district: str | None = None     # addr:district / addr:suburb
    province: str | None = None     # Nominatim administrative_area (state/province)
    country_code: str | None = None
    business_status: str = "unknown" # "operational" | "unknown"

@dataclass
class POISearchQuery:
    location: CanonicalPlace
    categories: list[str]           # e.g., ["club", "bar"]
    intent_keywords: list[str] = None # e.g., ["techno", "rooftop"]
    radius_meters: int = 5000
    min_rating: float | None = None
