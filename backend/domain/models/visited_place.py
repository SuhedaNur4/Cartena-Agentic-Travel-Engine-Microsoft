"""
Domain models for Travel Memory.
"""

from dataclasses import dataclass, field
from datetime import datetime
import uuid


@dataclass
class VisitedPlace:
    """
    Represents a persistent location the user has visited.
    """

    country: str
    latitude: float
    longitude: float
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    city: str | None = None
    visited_at: datetime | None = None

    def __post_init__(self):
        # Basic validation for coordinates
        if not (-90.0 <= self.latitude <= 90.0):
            raise ValueError(
                f"Invalid latitude: {self.latitude}. Must be between -90 and 90."
            )

        if not (-180.0 <= self.longitude <= 180.0):
            raise ValueError(
                f"Invalid longitude: {self.longitude}. Must be between -180 and 180."
            )

        if not self.country or not self.country.strip():
            raise ValueError("Country must not be empty.")
