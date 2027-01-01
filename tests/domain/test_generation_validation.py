import pytest
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.validator import ItineraryValidator

def test_duration_mismatch_hard_violation():
    # 4 day request
    req = TripRequest(
        destinations=["Japan"],
        duration_days=4,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE]
    )
    
    # But only 3 days generated
    days = [
        Day(
            day_number=i, 
            title=f"Day {i}",
            city="Kyoto",
            morning=ActivityBlock("M", "M", "Kyoto", "M", "M", "M", False, "M", 35.0, 135.0),
            afternoon=ActivityBlock("A", "A", "Kyoto", "A", "A", "A", False, "A", 35.0, 135.0),
            evening=ActivityBlock("E", "E", "Kyoto", "E", "E", "E", False, "E", 35.0, 135.0),
            local_transport="L",
            meals=MealSuggestion("B", "L", "D", "B", "L", "D", "Kyoto", "Kyoto", "Kyoto", 35.0, 135.0, 35.0, 135.0, 35.0, 135.0),
            budget_estimate=BudgetLevel.MEDIUM,
            tips=["Tip"]
        ) for i in range(1, 4) # Generates 1, 2, 3
    ]
    
    itin = Itinerary(trip_request=req, days=days, raw_response="raw", model_used="test_model")
    report = ItineraryValidator.validate(itin)
    
    assert not report.is_valid
    assert any("[DURATION_MISMATCH]" in v for v in report.hard_violations)

def test_city_mismatch_hard_violation():
    req = TripRequest(
        destinations=["Japan"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE]
    )
    
    # Expected Kyoto, but generated Tokyo activities
    days = [
        Day(
            day_number=1, 
            title="Day 1",
            city="Kyoto",
            morning=ActivityBlock("Tokyo Tower", "Tokyo", "Tokyo", "M", "M", "M", False, "M", 35.0, 135.0),
            afternoon=ActivityBlock("A", "A", "Kyoto", "A", "A", "A", False, "A", 35.0, 135.0),
            evening=ActivityBlock("E", "E", "Kyoto", "E", "E", "E", False, "E", 35.0, 135.0),
            local_transport="L",
            meals=MealSuggestion("B", "L", "D", "B", "L", "D", "Kyoto", "Kyoto", "Kyoto", 35.0, 135.0, 35.0, 135.0, 35.0, 135.0),
            budget_estimate=BudgetLevel.MEDIUM,
            tips=["Tip"]
        )
    ]
    
    itin = Itinerary(trip_request=req, days=days, raw_response="raw", model_used="test_model")
    report = ItineraryValidator.validate(itin, constraints={"expected_day_mapping": {1: "Kyoto"}})
    
    assert not report.is_valid
    assert any("[CITY_MISMATCH" in v for v in report.hard_violations)
    assert not any("[CITY_MISMATCH" in v for v in report.soft_warnings)

def test_unverified_venues_and_dining_sanitized_safely():
    from backend.domain.services.poi_normalizer import NormalizedPOI
    from backend.domain.services.poi_registry import POIRegistry

    # Registry only contains Antalya Museum and 7 Mehmet
    real_museum = NormalizedPOI(
        poi_id="m1", name="Antalya Museum", category="museum", sub_category="activity",
        latitude=36.8841, longitude=30.7056, province="Antalya", city="Antalya", district="Muratpaşa",
        formatted_address="Konyaaltı Cad.", canonical_place_id="Antalya", business_status="OPERATIONAL", day=1
    )
    real_restaurant = NormalizedPOI(
        poi_id="d1", name="7 Mehmet", category="restaurant", sub_category="dining",
        latitude=36.8820, longitude=30.7020, province="Antalya", city="Antalya", district="Muratpaşa",
        formatted_address="Meltem Mah.", canonical_place_id="Antalya", business_status="OPERATIONAL", day=1
    )
    registry = POIRegistry([real_museum, real_restaurant])

    req = TripRequest(
        destinations=["Antalya, Türkiye"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE]
    )

    day1 = Day(
        day_number=1,
        title="Day 1",
        city="Antalya, Türkiye",
        morning=ActivityBlock(
            description="09:00 - 12:00 — Antalya Museum (~2h) — Explore artifacts.",
            location="Antalya Museum",
            city="Antalya, Türkiye"
        ),
        afternoon=ActivityBlock(
            description="13:30 - 17:00 — Yemen Kahvesi (~2h) — Hangout.",
            location="Yemen Kahvesi",  # Unverified!
            city="Antalya, Türkiye"
        ),
        evening=ActivityBlock(
            description="18:30 - 21:00 — Old Town Stroll (~2h) — Scenic walk.",
            location="",
            city="Antalya, Türkiye"
        ),
        local_transport="Public bus",
        meals=MealSuggestion(
            breakfast="Café Yedi Gölü - Fresh pastries (~7€)",  # Unverified!
            lunch="7 Mehmet - Traditional lamb dishes (~25€)",  # Verified!
            dinner="Karpat Restaurant - Seafood (~20€)"          # Unverified!
        ),
        budget_estimate=BudgetLevel.MEDIUM,
        tips=["Wear walking shoes", "Carry cash"]
    )

    itin = Itinerary(trip_request=req, days=[day1], raw_response="raw", model_used="test_model")
    report = ItineraryValidator.validate(itin, constraints={"poi_registry": registry, "expected_days": 1})

    # 1. Validation MUST pass (no hard violation for unverified venue)
    assert report.is_valid, f"Expected valid, got hard violations: {report.hard_violations}"

    # 2. Real museum is verified with coordinates
    assert day1.morning.is_verified is True
    assert day1.morning.lat == 36.8841
    assert day1.morning.lon == 30.7056

    # 3. Unverified "Yemen Kahvesi" is stripped from location and has NO coordinates
    assert day1.afternoon.is_verified is False
    assert day1.afternoon.location == ""
    assert day1.afternoon.lat is None
    assert day1.afternoon.lon is None

    # 4. Dining: unverified names are kept, but carry no venue or coordinates
    assert "Café Yedi Gölü" in day1.meals.breakfast
    assert day1.meals.breakfast_venue == ""
    assert day1.meals.breakfast_lat is None

    # Verified "7 Mehmet" remains intact
    assert "7 Mehmet" in day1.meals.lunch

    assert "Karpat Restaurant" in day1.meals.dinner
    assert day1.meals.dinner_venue == ""

def test_empty_registry_sanitizes_safely():
    from backend.domain.services.poi_registry import POIRegistry

    empty_registry = POIRegistry([])

    req = TripRequest(
        destinations=["Antalya, Türkiye"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE]
    )

    day1 = Day(
        day_number=1,
        title="Day 1",
        city="Antalya, Türkiye",
        morning=ActivityBlock(description="Explore Kaleiçi old town.", location="Some Fake Palace"),
        afternoon=ActivityBlock(description="Walk along the marina.", location="Invented Marina Club"),
        evening=ActivityBlock(description="Enjoy scenic coastal views.", location=""),
        local_transport="Tram",
        meals=MealSuggestion(
            breakfast="Unknown Bakery - Fresh bread",
            lunch="Invented Grill - Kebabs",
            dinner="Fantasy Bistro - Fish"
        ),
        budget_estimate=BudgetLevel.MEDIUM,
        tips=["Tip 1", "Tip 2"]
    )

    itin = Itinerary(trip_request=req, days=[day1], raw_response="raw", model_used="test_model")
    report = ItineraryValidator.validate(itin, constraints={"poi_registry": empty_registry, "expected_days": 1})

    # Validation must PASS cleanly without hard fails
    assert report.is_valid, f"Expected valid, got hard violations: {report.hard_violations}"
    assert day1.morning.location == ""
    assert day1.afternoon.location == ""
    # Named restaurants are kept as text but never presented as verified
    assert "Unknown Bakery" in day1.meals.breakfast
    assert "Invented Grill" in day1.meals.lunch
    assert "Fantasy Bistro" in day1.meals.dinner
    for meal in ("breakfast", "lunch", "dinner"):
        assert getattr(day1.meals, f"{meal}_venue") == ""
        assert getattr(day1.meals, f"{meal}_lat") is None
