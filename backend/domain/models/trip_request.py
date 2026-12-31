"""
Domain model: TripRequest and its value types.

Zero external dependencies — stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import TYPE_CHECKING

from backend.domain.models.trip_context import TripContext

if TYPE_CHECKING:
    from backend.domain.models.place import CanonicalPlace

class BudgetLevel(str, Enum):
    BACKPACKER = "backpacker"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    LUXURY = "luxury"
    ULTRA_LUXURY = "ultra_luxury"

    @classmethod
    def from_label(cls, label: str) -> "BudgetLevel":
        return cls(label.lower())


class Interest(str, Enum):
    CULTURE = "culture"
    FOOD = "food"
    ADVENTURE = "adventure"
    RELAXATION = "relaxation"
    SHOPPING = "shopping"
    NATURE = "nature"
    NIGHTLIFE = "nightlife"
    HISTORY = "history"
    ARCHITECTURE = "architecture"
    ART = "art"


@dataclass(frozen=True)
class TripRequest:
    """Immutable value object representing a user's travel planning request."""

    destinations: tuple[str, ...]
    duration_days: int
    budget: BudgetLevel
    interests: tuple[Interest, ...]
    notes: str = ""
    start_date: date | None = (
        None  # Optional trip start date; used for weather forecast
    )
    allocation_mode: str = "AI"  # "USER" or "AI"
    allocations: dict[str, int] = field(default_factory=dict)
    trip_context: TripContext | None = None
    use_travel_history: bool = False
    
    # Newly added for geographic grounding (Phase 1)
    resolved_destinations: dict[str, "CanonicalPlace"] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not self.destinations:
            raise ValueError("At least one destination must be provided.")
        if not (1 <= self.duration_days <= 30):
            raise ValueError("Trip duration must be between 1 and 30 days.")
        if not self.interests:
            raise ValueError("At least one interest must be selected.")
        if isinstance(self.start_date, str):
            object.__setattr__(self, "start_date", date.fromisoformat(self.start_date))

    def date_of_day(self, day_number: int) -> date | None:
        """Calendar date of a trip day, or None for a trip without a start date."""
        return self.start_date and self.start_date + timedelta(days=day_number - 1)

    @property
    def query_text(self) -> str:
        """Human-readable summary used as embedding input."""
        interests_str = ", ".join(i.value for i in self.interests)
        dest_str = " and ".join(self.destinations)
        return (
            f"{dest_str} {self.duration_days} day trip "
            f"{self.budget.value} budget {interests_str}"
        )
