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
