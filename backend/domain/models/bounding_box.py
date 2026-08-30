"""
Domain model: BoundingBox

Represents the geographic bounding box of a destination,
used to verify POIs are within the correct administrative area
BEFORE they are sent to the LLM.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class BoundingBox:
    """
    Geographic bounding box in decimal degrees.

    Nominatim returns bounding boxes as [min_lat, max_lat, min_lon, max_lon].
    """

    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float

    def contains(self, lat: float, lon: float) -> bool:
        """Return True if the coordinate falls strictly within this bounding box."""
        return self.min_lat <= lat <= self.max_lat and self.min_lon <= lon <= self.max_lon

    @classmethod
    def from_nominatim(cls, bbox_list: list) -> "BoundingBox":
        """
        Parse a Nominatim API boundingbox list.

        Nominatim format: [min_lat, max_lat, min_lon, max_lon] (all strings).
        Example: ["36.7021", "37.1106", "30.1972", "31.1044"]
        """
        if len(bbox_list) != 4:
            raise ValueError(f"Expected 4 elements in Nominatim bbox, got {len(bbox_list)}: {bbox_list}")
        return cls(
            min_lat=float(bbox_list[0]),
            max_lat=float(bbox_list[1]),
            min_lon=float(bbox_list[2]),
            max_lon=float(bbox_list[3]),
        )

    @classmethod
    def from_center(cls, lat: float, lon: float, radius_km: float = 30.0) -> "BoundingBox":
        """
        Construct an approximate bounding box from a center point and radius.

        Used as a fallback when Nominatim does not return a bounding box.
        1 degree latitude ~= 111 km. 1 degree longitude ~= 111 * cos(lat) km.
        """
        delta_lat = radius_km / 111.0
        delta_lon = radius_km / (111.0 * math.cos(math.radians(abs(lat))))
        return cls(
            min_lat=lat - delta_lat,
            max_lat=lat + delta_lat,
            min_lon=lon - delta_lon,
            max_lon=lon + delta_lon,
        )

    def to_dict(self) -> dict:
        """Serialize to a plain dict for JSON caching."""
        return {
            "min_lat": self.min_lat,
            "max_lat": self.max_lat,
            "min_lon": self.min_lon,
            "max_lon": self.max_lon,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BoundingBox":
        """Deserialize from a plain dict (from JSON cache)."""
        return cls(
            min_lat=data["min_lat"],
            max_lat=data["max_lat"],
            min_lon=data["min_lon"],
            max_lon=data["max_lon"],
        )
