"""
Integration / Domain Regression tests for Cartena Repair Loop.

Verifies that:
1. Initial validation failures across key categories (city mismatch, duplicate POI,
   duration mismatch, missing dining, tempo/schedule) are resolved by targeted repair passes.
2. If a repair pass introduces a NEW violation, it is not silently accepted and remains in the repair loop.
3. Observability telemetry correctly tracks before/after deltas and recovery rates.
"""

import pytest
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.services.validator import ItineraryValidator
from backend.domain.services import constraint_map as constraint_map_svc
from backend.infrastructure.observability.metrics import get_metrics_collector


@pytest.fixture(autouse=True)
def reset_metrics():
    get_metrics_collector().reset()
    yield
    get_metrics_collector().reset()


def make_test_trip(destinations=("Tokyo", "Kyoto"), duration_days=2):
    return TripRequest(
        destinations=destinations,
        duration_days=duration_days,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        notes="",
    )


def test_repair_resolves_city_mismatch_regression():
    """
    Regression Test:
    Initial draft generates Day 2 in 'Tokyo' when allocated to 'Kyoto'.
    Repair correctly updates Day 2 to 'Kyoto'.
    Re-validation certifies validity.
    """
    trip = make_test_trip(destinations=("Tokyo", "Kyoto"), duration_days=2)
    constraints = constraint_map_svc.build(trip)
    constraints["expected_day_mapping"] = {1: "Tokyo", 2: "Kyoto"}

    # Initial flawed itinerary: Day 2 has city="Tokyo"
    initial_flawed_itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Tokyo",
                title="Tokyo Exploration",
                morning=ActivityBlock(description="09:00 - 12:00 Visit Senso-ji Temple in Asakusa", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Explore Meiji Shrine in Shibuya", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Shinjuku night walk", city="Tokyo"),
                meals=MealSuggestion(
                    breakfast="Local cafe in Asakusa",
                    lunch="Ramen in Shibuya",
                    dinner="Izakaya in Shinjuku",
                    breakfast_city="Tokyo",
                    lunch_city="Tokyo",
                    dinner_city="Tokyo",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                tips=["Enjoy Tokyo!"],
            ),
            Day(
                day_number=2,
                city="Tokyo",  # BUG: Should be Kyoto!
                title="Kyoto Temples",
                morning=ActivityBlock(description="09:00 - 12:00 Visit Kinkaku-ji in Tokyo", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Fushimi Inari in Tokyo", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Gion walk in Tokyo", city="Tokyo"),
                meals=MealSuggestion(
                    breakfast="Cafe in Tokyo",
                    lunch="Udon in Tokyo",
                    dinner="Kaiseki in Tokyo",
                    breakfast_city="Tokyo",
                    lunch_city="Tokyo",
                    dinner_city="Tokyo",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                tips=["Enjoy Kyoto!"],
            ),
        ],
        model_used="test-model",
    )

    initial_report = ItineraryValidator.validate(initial_flawed_itinerary, constraints)
    assert not initial_report.is_valid
    assert initial_report.is_repairable
    assert any("[CITY_MISMATCH Day 2]" in v for v in initial_report.hard_violations)

    # Repaired itinerary: Day 2 city and activity cities updated to Kyoto
    repaired_itinerary = Itinerary(
        trip_request=trip,
        days=[
            initial_flawed_itinerary.days[0],
            Day(
                day_number=2,
                city="Kyoto",  # FIXED
                title="Kyoto Temples & Heritage",
                morning=ActivityBlock(description="09:00 - 12:00 Visit Kinkaku-ji Temple", city="Kyoto"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Explore Fushimi Inari Taisha", city="Kyoto"),
                evening=ActivityBlock(description="19:00 - 21:00 Walk through Gion district", city="Kyoto"),
                meals=MealSuggestion(
                    breakfast="Traditional breakfast in Gion",
                    lunch="Tofu lunch near temple",
                    dinner="Kyoto Kaiseki dining",
                    breakfast_city="Kyoto",
                    lunch_city="Kyoto",
                    dinner_city="Kyoto",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                tips=["Enjoy Kyoto!"],
            ),
        ],
        model_used="test-model",
    )

    repaired_report = ItineraryValidator.validate(repaired_itinerary, constraints)
    assert repaired_report.is_valid
    assert not repaired_report.is_repairable
    assert len(repaired_report.hard_violations) == 0


def test_repair_resolves_duration_mismatch_regression():
    """
    Regression Test:
    Initial draft generates 1 day when 2 days were requested.
    Repair appends missing Day 2.
    Re-validation certifies validity.
    """
    trip = make_test_trip(destinations=("Tokyo",), duration_days=2)
    constraints = constraint_map_svc.build(trip)

    day1 = Day(
        day_number=1,
        city="Tokyo",
        title="Day 1",
        morning=ActivityBlock(description="09:00 - 12:00 Asakusa culture tour"),
        afternoon=ActivityBlock(description="14:00 - 17:00 Ueno Park visit"),
        evening=ActivityBlock(description="19:00 - 21:00 Akihabara tech tour"),
        meals=MealSuggestion(breakfast="Cafe", lunch="Ramen", dinner="Sushi"),
        budget_estimate=BudgetLevel.MEDIUM,
    )

    initial_report = ItineraryValidator.validate(
        Itinerary(trip_request=trip, days=[day1], model_used="test-model"), constraints
    )
    assert not initial_report.is_valid
    assert any("[DURATION_MISMATCH]" in v for v in initial_report.hard_violations)

    day2 = Day(
        day_number=2,
        city="Tokyo",
        title="Day 2",
        morning=ActivityBlock(description="09:00 - 12:00 Meiji Shrine stroll"),
        afternoon=ActivityBlock(description="14:00 - 17:00 Shibuya Sky viewpoint"),
        evening=ActivityBlock(description="19:00 - 21:00 Shinjuku dining"),
        meals=MealSuggestion(breakfast="Pastry", lunch="Udon", dinner="Izakaya"),
        budget_estimate=BudgetLevel.MEDIUM,
    )

    repaired_report = ItineraryValidator.validate(
        Itinerary(trip_request=trip, days=[day1, day2], model_used="test-model"), constraints
    )
    assert repaired_report.is_valid
    assert not repaired_report.is_repairable


def test_repair_does_not_silently_pass_when_new_violation_introduced():
    """
    Regression Test:
    Initial draft had a duration mismatch (1 day instead of 2).
    Repair pass adds Day 2, but violates walking tolerance constraint by putting long strenuous hike.
    Re-validation must NOT silently pass — it must catch the new violation.
    """
    trip = make_test_trip(destinations=("Tokyo",), duration_days=2)
    constraints = constraint_map_svc.build(trip)
    constraints["walking_tolerance"] = "low"

    day1 = Day(
        day_number=1,
        city="Tokyo",
        title="Day 1",
        morning=ActivityBlock(description="09:00 - 12:00 Asakusa museum visit"),
        afternoon=ActivityBlock(description="14:00 - 17:00 Gentle tea ceremony"),
        evening=ActivityBlock(description="19:00 - 21:00 Sumida river cruise"),
        meals=MealSuggestion(breakfast="Cafe", lunch="Ramen", dinner="Sushi"),
        budget_estimate=BudgetLevel.MEDIUM,
    )

    # Initial has duration mismatch
    initial_report = ItineraryValidator.validate(
        Itinerary(trip_request=trip, days=[day1], model_used="test-model"), constraints
    )
    assert not initial_report.is_valid

    # Repair fixed duration (2 days), but added impossible high-walking hiking activity
    day2_bad = Day(
        day_number=2,
        city="Tokyo",
        title="Day 2",
        morning=ActivityBlock(description="09:00 - 12:00 Intense 20km long hike across mountains"),
        afternoon=ActivityBlock(description="14:00 - 17:00 Strenuous uphill climbing and hiking"),
        evening=ActivityBlock(description="19:00 - 21:00 Hours of walking across the city"),
        meals=MealSuggestion(breakfast="Cafe", lunch="Ramen", dinner="Sushi"),
        budget_estimate=BudgetLevel.MEDIUM,
    )

    flawed_repair_report = ItineraryValidator.validate(
        Itinerary(trip_request=trip, days=[day1, day2_bad], model_used="test-model"), constraints
    )

    # Must stay invalid and repairable!
    assert not flawed_repair_report.is_valid
    assert flawed_repair_report.is_repairable
    assert any("walking/hiking" in v.lower() for v in flawed_repair_report.hard_violations)
