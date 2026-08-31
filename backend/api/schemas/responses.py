"""API: Pydantic response schemas (output DTOs)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from backend.domain.models.trip_request import BudgetLevel, Interest
from backend.api.schemas.requests import TravelLegDTO


class ActivityBlockDTO(BaseModel):
    description: str
    location: str = ""
    why_recommended: str = ""
    duration_estimate: str = ""
    cost_estimate: str = ""
    reservation_needed: bool = False
    transport_suggestion: str = ""
    is_verified: bool = False
    lat: float | None = None
    lon: float | None = None


class MealSuggestionDTO(BaseModel):
    breakfast: str
    lunch: str
    dinner: str
    breakfast_venue: str = ""
    lunch_venue: str = ""
    dinner_venue: str = ""
    breakfast_lat: float | None = None
    breakfast_lon: float | None = None
    lunch_lat: float | None = None
    lunch_lon: float | None = None
    dinner_lat: float | None = None
    dinner_lon: float | None = None


class DayDTO(BaseModel):
    day_number: int
    title: str
    morning: ActivityBlockDTO
    afternoon: ActivityBlockDTO
    evening: ActivityBlockDTO
    meals: MealSuggestionDTO
    budget_estimate: BudgetLevel
    tips: list[str]
    city: str = ""
    local_transport: str = ""


class ItineraryResponseDTO(BaseModel):
    """Full itinerary DTO for viewing/editing."""

    id: str
    destination: str
    duration_days: int
    budget: BudgetLevel
    start_date: str | None = None
    interests: list[Interest]
    notes: str
    model_used: str
    created_at: datetime
    day_count: int
    is_complete: bool
    kb_miss: bool
    is_favorite: bool
    is_completed_trip: bool = False
    constraint_score: float = 1.0
    quality_score: float = 1.0
    travel_legs: list[TravelLegDTO] = []
    days: list[DayDTO]


class ItinerarySummaryDTO(BaseModel):
    """Lightweight DTO for the history list view."""

    id: str
    destination: str
    duration_days: int
    budget: BudgetLevel
    model_used: str
    created_at: datetime
    day_count: int
    is_favorite: bool


class HealthResponseDTO(BaseModel):
    status: str  # "healthy" | "degraded" | "offline"
    llm: str  # "online" | "offline"
    embedding: str  # "online" | "offline"
    chroma: str  # "ready" | "not_ready"
    kb_document_count: int
    llm_model: str
    embedding_model: str


class ErrorResponseDTO(BaseModel):
    error: str
    detail: str = ""
