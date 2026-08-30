"""
Service: POI Registry

An in-memory, request-scoped registry that holds all verified POIs (NormalizedPOI)
for a given generation session. Ensures LLM only picks from this verified pool.
Supports fuzzy name lookup for hallucination detection during validation.
"""

import difflib
from backend.domain.services.poi_normalizer import NormalizedPOI

class POIRegistry:
    def __init__(self, pois: list[NormalizedPOI]):
        self._pois = pois

    def all(self) -> list[NormalizedPOI]:
        return self._pois

    def is_empty(self) -> bool:
        return len(self._pois) == 0

    def filter_by_day(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self._pois if p.day == day]

    def filter_activities(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self.filter_by_day(day) if p.sub_category == "activity"]

    def filter_dining(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self.filter_by_day(day) if p.sub_category == "dining"]

    def lookup_by_name(self, name: str, threshold: float = 0.70) -> NormalizedPOI | None:
        """
        Look up a POI by name. Supports exact, substring, token overlap, and fuzzy matching.
        """
        if not name or len(name) < 3:
            return None

        name_lower = name.lower().strip()

        # 1. Exact match
        for p in self._pois:
            p_name_lower = p.name.lower().strip()
            if p_name_lower == name_lower:
                return p

        # 2. Substring match (only if length coverage is high enough to avoid matching bare city names)
        for p in self._pois:
            p_name_lower = p.name.lower().strip()
            if len(name_lower) >= 6 and len(p_name_lower) >= 6:
                ratio = min(len(name_lower), len(p_name_lower)) / max(len(name_lower), len(p_name_lower))
                if ratio >= 0.65 and (name_lower in p_name_lower or p_name_lower in name_lower):
                    return p

        # 3. Fuzzy match
        poi_names = [p.name.lower().strip() for p in self._pois]
        matches = difflib.get_close_matches(name_lower, poi_names, n=1, cutoff=threshold)
        
        if matches:
            best_match = matches[0]
            for p in self._pois:
                if p.name.lower().strip() == best_match:
                    return p
                    
        return None

    def lookup_by_id(self, poi_id: str) -> NormalizedPOI | None:
        """
        Look up a POI by its canonical provider ID (e.g., 'overpass:node/123456').
        """
        if not poi_id:
            return None
        for p in self._pois:
            if getattr(p, "poi_id", None) == poi_id:
                return p
        return None

