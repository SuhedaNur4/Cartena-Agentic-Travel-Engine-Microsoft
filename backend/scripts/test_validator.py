import asyncio
import os
from datetime import date
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.trip_context import TripContext, TravelLeg, TransportMode
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.services.validator import ItineraryValidator

def test_inter_country_transport_validation():
    # Setup the request with Trip Context containing an international leg via Train
    tc = TripContext(
        origin_city="Istanbul",
        origin_country="Turkey",
        departure_date=date(2025, 8, 15),
        return_date=date(2025, 8, 25),
        departure_airport="IST",
        return_airport="IST",
        travel_legs=[
            TravelLeg(
                from_destination="Tokyo",
                from_country="Japan",
                to_destination="Eskişehir",
                to_country="Turkey",
                transport_mode=TransportMode.TRAIN
            )
        ]
    )

    request = TripRequest(
        destinations=("Tokyo", "Eskişehir"),
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        notes="",
        trip_context=tc
    )

    # Mock an itinerary that suggests train travel
    itinerary = Itinerary(
        trip_request=request,
        model_used="mock",
        days=[
            Day(
                day_number=1,
                title="Tokyo Explorer",
                morning=ActivityBlock(description="Tokyo SkyTree", transport_suggestion="subway"),
                afternoon=ActivityBlock(description="Shibuya", transport_suggestion="subway"),
                evening=ActivityBlock(description="Train to Eskişehir from Tokyo Station", transport_suggestion="train"),
                meals=MealSuggestion(breakfast="B", lunch="L", dinner="D"),
                budget_estimate=BudgetLevel.MEDIUM
            ),
            Day(
                day_number=2,
                title="Eskişehir",
                morning=ActivityBlock(description="Odunpazari", transport_suggestion="walk"),
                afternoon=ActivityBlock(description="Sazova", transport_suggestion="bus"),
                evening=ActivityBlock(description="Porsuk", transport_suggestion="walk"),
                meals=MealSuggestion(breakfast="B", lunch="L", dinner="D"),
                budget_estimate=BudgetLevel.MEDIUM
            )
        ]
    )

    print("Running Validator...")
    report = ItineraryValidator.validate(itinerary)
    
    print(f"Is Valid: {report.is_valid}")
    if report.hard_violations:
        print("Hard Violations:")
        for v in report.hard_violations:
            print(f" - {v}")
    
    # Assert
    assert not report.is_valid
    assert any("domestic transport (train/bus/car) for an international border crossing" in v for v in report.hard_violations)
    print("SUCCESS: Validator correctly caught the international train hallucination!")

if __name__ == "__main__":
    test_inter_country_transport_validation()
