import pytest
from datetime import date
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.validator import ItineraryValidator, ViolationReport
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry

def _create_sample_itinerary(num_days=3, city="Antalya, Türkiye") -> Itinerary:
    req = TripRequest(
        destinations=(city,),
        duration_days=num_days,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE, Interest.FOOD),
        start_date=date(2026, 9, 1),
    )
    days = []
    for d in range(1, num_days + 1):
        days.append(
            Day(
                day_number=d,
                title=f"Day {d} in {city}",
                city=city,
                morning=ActivityBlock(
                    description=f"09:00 - 12:00 — Morning Activity {d} (~2h, ~10 USD) — Explore area.",
                    location=f"Morning Activity {d}",
                ),
                afternoon=ActivityBlock(
                    description=f"13:30 - 17:00 — Afternoon Activity {d} (~3h, ~15 USD) — Explore culture.",
                    location=f"Afternoon Activity {d}",
                ),
                evening=ActivityBlock(
                    description=f"18:30 - 21:00 — Evening Activity {d} (~2h, ~20 USD) — Dinner and walk.",
                    location=f"Evening Activity {d}",
                ),
                meals=MealSuggestion(
                    breakfast=f"Café {d} — Breakfast, ~5 USD",
                    lunch=f"Restaurant {d} — Lunch, ~15 USD",
                    dinner=f"Dinner Place {d} — Dinner, ~25 USD",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                tips=["Wear comfortable shoes."],
            )
        )
    return Itinerary(
        trip_request=req,
        days=days,
        model_used="test-model",
    )

def test_structural_hard_triggers_repair():
    itinerary = _create_sample_itinerary(num_days=2) # 2 days generated but request says 3
    report = ItineraryValidator.validate(itinerary, {"expected_days": 3})
    
    assert not report.is_valid
    assert report.is_repairable
    assert len(report.structural_hard) > 0
    assert any("[DURATION_MISMATCH]" in v for v in report.structural_hard)

def test_user_constraint_hard_triggers_repair():
    itinerary = _create_sample_itinerary(num_days=3, city="Antalya, Türkiye")
    # Constraint expects Tokyo but generated Antalya
    report = ItineraryValidator.validate(
        itinerary, 
        {"expected_days": 3, "expected_day_mapping": {1: "Tokyo", 2: "Tokyo", 3: "Tokyo"}}
    )
    
    assert not report.is_valid
    assert report.is_repairable
    assert len(report.user_constraint_hard) > 0
    assert any("[CITY_MISMATCH" in v for v in report.user_constraint_hard)

def test_poi_soft_never_triggers_repair():
    itinerary = _create_sample_itinerary(num_days=3)
    # Set concrete venue names that are not in registry
    itinerary.days[0].morning.location = "Hadrian Castle Club"
    itinerary.days[0].morning.description = "09:00 - 12:00 — Hadrian Castle Club (~2h, ~10 USD) — Sightseeing."
    
    # Empty registry means all venues are unverified
    registry = POIRegistry([])
    report = ItineraryValidator.validate(
        itinerary, 
        {"expected_days": 3, "poi_registry": registry}
    )
    
    assert report.is_valid
    assert not report.is_repairable
    assert len(report.structural_hard) == 0
    assert len(report.user_constraint_hard) == 0
    assert len(report.poi_soft) > 0  # Unverified venues logged as soft warnings
    
    # Verify in-place sanitization
    assert itinerary.days[0].morning.location == ""
    assert itinerary.days[0].morning.is_verified is False
    assert itinerary.days[0].meals.breakfast_venue == ""
    assert "Local café" not in itinerary.days[0].meals.breakfast

def test_duplicate_dining_soft_sanitization_never_triggers_repair():
    itinerary = _create_sample_itinerary(num_days=3)
    # Same restaurant on Day 1 and Day 2
    itinerary.days[0].meals.dinner = "Mavi Balık — Seafood, ~20 USD"
    itinerary.days[1].meals.dinner = "Mavi Balık — Seafood, ~20 USD"
    
    report = ItineraryValidator.validate(itinerary, {"expected_days": 3})
    
    assert report.is_valid
    assert not report.is_repairable
    assert len(report.structural_hard) == 0
    assert len(report.user_constraint_hard) == 0
    # Day 2 dinner duplicate must not invent fake fallback names
    assert "Local restaurant" not in itinerary.days[1].meals.dinner
    assert itinerary.days[1].meals.dinner_venue == ""
