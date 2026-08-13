"""
Domain models for representing the structural context of a Trip (Origin, Airports, Travel Legs).
"""
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Optional


class TransportMode(str, Enum):
    FLIGHT = "flight"
    TRAIN = "train"
    BUS = "bus"
    FERRY = "ferry"
    CAR = "car"
    AUTO = "auto"  # Let Cartena Decide


@dataclass(frozen=True)
class TravelLeg:
    """Represents a movement from one geographical context to another."""
    from_destination: str
    from_country: str
    to_destination: str
    to_country: str
    transport_mode: TransportMode = TransportMode.AUTO
    departure_airport: Optional[str] = None
    arrival_airport: Optional[str] = None
    
    @property
    def is_international(self) -> bool:
        return self.from_country != self.to_country


@dataclass(frozen=True)
class TripContext:
    """The overarching travel context around the specific destinations."""
    origin_city: str
    origin_country: str
    
    departure_date: Optional[date] = None
    return_date: Optional[date] = None
    
    departure_airport: Optional[str] = None
    return_airport: Optional[str] = None
    
    travel_legs: list[TravelLeg] = field(default_factory=list)
