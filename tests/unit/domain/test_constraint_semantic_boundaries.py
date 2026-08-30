import pytest
from datetime import date
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.validator import ItineraryValidator

def _make_itinerary(city="Antalya, Türkiye", walking_desc="Relaxing stroll", title_suffix="", notes="") -> Itinerary:
    req = TripRequest(
        destinations=(city,),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        start_date=date(2026, 9, 1),
        notes=notes,
    )
    days = [
        Day(
            day_number=1,
            title=f"Day 1 {title_suffix} in {city}".strip(),
            city=city,
            morning=ActivityBlock(
                description=f"09:00 - 12:00 — {walking_desc} (~2h, ~10 USD).",
                location="Kaleiçi",
            ),
            afternoon=ActivityBlock(
                description="13:30 - 17:00 — Antalya Museum visit (~3h, ~15 USD).",
                location="Antalya Museum",
            ),
            evening=ActivityBlock(
                description="18:30 - 21:00 — Old Harbor walk (~2h, ~20 USD).",
                location="Old Harbor",
            ),
            meals=MealSuggestion(
                breakfast="Café 1 — Breakfast, ~5 USD",
                lunch="Restaurant 1 — Lunch, ~15 USD",
                dinner="Restaurant 2 — Dinner, ~25 USD",
            ),
            budget_estimate=BudgetLevel.MEDIUM,
            tips=["Tips"],
        )
    ]
    return Itinerary(trip_request=req, days=days, model_used="test-model")

def test_low_walking_constraint_is_user_constraint_hard():
    """Asserts that recommending strenuous hiking for low-walking user triggers user_constraint_hard."""
    itinerary = _make_itinerary(walking_desc="10km strenuous hike across the mountain ridge")
    report = ItineraryValidator.validate(
        itinerary,
        {"expected_days": 1, "walking_tolerance": "low"}
    )

    assert not report.is_valid
    assert report.is_repairable
    assert len(report.user_constraint_hard) > 0
    assert any("walking" in v.lower() or "hiking" in v.lower() for v in report.user_constraint_hard)

def test_explicit_monday_closure_is_user_constraint_hard():
    """Asserts that visiting closed museum on Monday triggers user_constraint_hard."""
    itinerary = _make_itinerary(
        title_suffix="(Monday)",
        notes="Museum is closed on Monday."
    )
    report = ItineraryValidator.validate(
        itinerary,
        {
            "expected_days": 1,
            "start_day_of_week": "Monday"
        }
    )

    assert not report.is_valid
    assert report.is_repairable
    assert len(report.user_constraint_hard) > 0
    assert any("closure" in v.lower() or "closed" in v.lower() or "monday" in v.lower() for v in report.user_constraint_hard)

def test_missing_dining_recommendation_is_poi_soft():
    """Asserts that missing meal recommendation is poi_soft and does NOT trigger repair."""
    itinerary = _make_itinerary()
    itinerary.days[0].meals.breakfast = ""
    itinerary.days[0].meals.lunch = ""

    report = ItineraryValidator.validate(itinerary, {"expected_days": 1})

    assert report.is_valid
    assert not report.is_repairable
    assert len(report.structural_hard) == 0
    assert len(report.user_constraint_hard) == 0
    assert len(report.poi_soft) > 0
    assert any("MISSING_DINING_RECOMMENDATION" in v for v in report.poi_soft)
