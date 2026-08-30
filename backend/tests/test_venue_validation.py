import pytest
from backend.domain.services.validator import ItineraryValidator, _normalize_venue_name
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest

@pytest.fixture
def base_request():
    return TripRequest(
        destinations=["Kyoto"],
        start_date="2026-10-10",
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
    )

@pytest.fixture
def empty_itinerary(base_request):
    day = Day(
        day_number=1,
        title="Kyoto Day 1",
        city="Kyoto",
        morning=ActivityBlock(description="Morning walk", location="", transport_suggestion="", cost_estimate="", lat=None, lon=None),
        afternoon=ActivityBlock(description="Afternoon stroll", location="", transport_suggestion="", cost_estimate="", lat=None, lon=None),
        evening=ActivityBlock(description="Evening relax", location="", transport_suggestion="", cost_estimate="", lat=None, lon=None),
        meals=MealSuggestion(breakfast="Breakfast at hotel", breakfast_city="", lunch="Lunch", lunch_city="", dinner="Dinner", dinner_city=""),
        tips=[],
        budget_estimate="",
    )
    return Itinerary(
        trip_request=base_request,
        days=[day],
        model_used="test"
    )

def test_venue_normalization():
    assert _normalize_venue_name("Sandal Cafe") == "sandal"
    assert _normalize_venue_name("Sandal Café") == "sandal"
    assert _normalize_venue_name("The Kinkaku-ji Monument") == "kinkaku ji monument"
    assert _normalize_venue_name("Some Restaurant") == "some"
    assert _normalize_venue_name("Club 54!") == "54"

def test_poi_matching_exact(empty_itinerary):
    empty_itinerary.days[0].morning.location = "Sandal Cafe"
    
    constraints = {
        "expected_days": 1,
        "poi_context": ["- Sandal Cafe (cafe), Akyaka", "- Some Park (park), Akyaka"]
    }
    report = ItineraryValidator.validate(empty_itinerary, constraints)
    
    has_unverified = any("[UNVERIFIED_VENUE" in v for v in report.hard_violations)
    assert not has_unverified

def test_poi_matching_case_accent(empty_itinerary):
    empty_itinerary.days[0].morning.location = "sandál café"
    
    constraints = {
        "expected_days": 1,
        "poi_context": ["- Sandal Cafe (cafe), Akyaka"]
    }
    report = ItineraryValidator.validate(empty_itinerary, constraints)
    
    has_unverified = any("[UNVERIFIED_VENUE" in v for v in report.hard_violations)
    assert not has_unverified

def test_poi_not_matching_fails(empty_itinerary):
    empty_itinerary.days[0].morning.location = "Fake Restaurant"
    
    constraints = {
        "expected_days": 1,
        "poi_context": ["- Sandal Cafe (cafe), Akyaka", "- Real Museum (museum)"]
    }
    report = ItineraryValidator.validate(empty_itinerary, constraints)
    
    has_unverified = any("[UNVERIFIED_VENUE" in v for v in report.hard_violations)
    assert has_unverified
    assert 1 in report.target_days

def test_poi_empty_list_skips_validation(empty_itinerary):
    empty_itinerary.days[0].morning.location = "Fake Restaurant"
    
    constraints = {
        "expected_days": 1,
        "poi_context": []  # Empty context means no POI data available
    }
    report = ItineraryValidator.validate(empty_itinerary, constraints)
    
    has_unverified = any("[UNVERIFIED_VENUE" in v for v in report.hard_violations)
    assert not has_unverified

def test_poi_general_activity_skips_validation(empty_itinerary):
    empty_itinerary.days[0].morning.location = "walk along the coast"
    
    constraints = {
        "expected_days": 1,
        "poi_context": ["- Sandal Cafe (cafe)"]
    }
    report = ItineraryValidator.validate(empty_itinerary, constraints)
    
    has_unverified = any("[UNVERIFIED_VENUE" in v for v in report.hard_violations)
    assert not has_unverified
