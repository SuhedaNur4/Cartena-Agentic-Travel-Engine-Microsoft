"""API: Pydantic request schemas (input DTOs)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from backend.domain.models.trip_context import TransportMode
from backend.domain.models.trip_request import BudgetLevel, Interest


# A trip lasts at most 30 days, so it cannot have more stops than that
MAX_STOPS = 30
ShortText = Annotated[str, StringConstraints(max_length=200)]


class TravelLegDTO(BaseModel):
    from_destination: ShortText
    from_country: ShortText
    to_destination: ShortText
    to_country: ShortText
    transport_mode: TransportMode = TransportMode.AUTO
    departure_airport: ShortText | None = None
    arrival_airport: ShortText | None = None


class TripContextDTO(BaseModel):
    origin_city: ShortText
    origin_country: ShortText
    return_city: ShortText | None = None
    return_country: ShortText | None = None
    departure_date: date | None = None
    return_date: date | None = None
    departure_airport: ShortText | None = None
    return_airport: ShortText | None = None
    travel_legs: list[TravelLegDTO] = Field(default_factory=list, max_length=MAX_STOPS)


class TripRequestDTO(BaseModel):
    """Input DTO for the /generate endpoint. Validated before reaching the use case."""

    destination: str | None = Field(default=None, max_length=100, examples=["Paris"])
    destinations: list[ShortText] | None = Field(default=None, max_length=MAX_STOPS, examples=[["Tokyo", "Kyoto"]])
    duration_days: int = Field(..., ge=1, le=30, examples=[5])
    budget: BudgetLevel = Field(..., examples=[BudgetLevel.MEDIUM])
    interests: list[Interest] = Field(
        ..., min_length=1, examples=[[Interest.CULTURE, Interest.FOOD]]
    )
    notes: str = Field(
        default="", max_length=500, examples=["Traveling with kids, vegetarian"]
    )
    title: ShortText | None = None
    start_date: date | None = Field(
        default=None,
        examples=["2025-08-15"],
        description="Optional trip start date (ISO 8601). Used to fetch weather forecast.",
    )

    allocation_mode: str = Field(default="AI", max_length=20, examples=["USER", "AI"])
    allocations: dict[ShortText, int] = Field(
        default_factory=dict, max_length=MAX_STOPS, examples=[{"Tokyo": 2, "Kyoto": 3}]
    )
    trip_context: TripContextDTO | None = None

    @model_validator(mode="after")
    def check_destinations(self):
        dest_list = self.destinations or []
        if self.destination:
            dest = self.destination.strip()
            if dest and dest not in dest_list:
                dest_list.insert(0, dest)
        if not dest_list:
            raise ValueError(
                "Either 'destination' or 'destinations' must be provided and not empty."
            )
        self.destinations = dest_list
        return self

    def to_domain(self):
        """Convert DTO → domain TripRequest."""
        from backend.domain.models.trip_request import TripRequest
        from backend.domain.models.trip_context import (
            TripContext,
            TravelLeg,
        )

        tc = None
        if self.trip_context:
            legs = [
                TravelLeg(
                    from_destination=leg.from_destination,
                    from_country=leg.from_country,
                    to_destination=leg.to_destination,
                    to_country=leg.to_country,
                    transport_mode=leg.transport_mode,
                    departure_airport=leg.departure_airport,
                    arrival_airport=leg.arrival_airport,
                )
                for leg in self.trip_context.travel_legs
            ]
            tc = TripContext(
                origin_city=self.trip_context.origin_city,
                origin_country=self.trip_context.origin_country,
                return_city=self.trip_context.return_city,
                return_country=self.trip_context.return_country,
                departure_date=self.trip_context.departure_date,
                return_date=self.trip_context.return_date,
                departure_airport=self.trip_context.departure_airport,
                return_airport=self.trip_context.return_airport,
                travel_legs=legs,
            )

        return TripRequest(
            destinations=tuple(self.destinations),
            duration_days=self.duration_days,
            budget=self.budget,
            interests=tuple(self.interests),
            notes=self.notes,
            start_date=self.start_date,
            allocation_mode=self.allocation_mode,
            allocations=self.allocations,
            trip_context=tc,
        )


class ToggleFavoriteRequestDTO(BaseModel):
    is_favorite: bool


class MarkCompletedRequestDTO(BaseModel):
    is_completed: bool


class ReplanRequestDTO(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class ResumeRequestDTO(BaseModel):
    resolution_id: ShortText
