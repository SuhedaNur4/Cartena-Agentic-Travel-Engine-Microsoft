import pytest
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.validator import ItineraryValidator, GEO_HARD_JUMP_MAX_KM, GEO_SOFT_JUMP_MAX_KM, GEO_BACKTRACK_JUMP_KM, GEO_BACKTRACK_RADIUS_KM

# Utility to create a basic itinerary for tests
def create_test_itinerary(days_data: list[Day]) -> Itinerary:
    request = TripRequest(
        destinations=["TestCity"],
        start_date="2026-10-10",
        duration_days=len(days_data),
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
    )
    return Itinerary(
        trip_request=request,
        days=days_data,
        model_used="test-model"
    )

def create_activity(name: str, lat: float = None, lon: float = None, is_verified: bool = True) -> ActivityBlock:
    return ActivityBlock(
        description=f"Visit {name}",
        location=name,
        why_recommended="Great",
        duration_estimate="2h",
        cost_estimate="0 USD",
        city="TestCity",
        is_verified=is_verified,
        lat=lat,
        lon=lon
    )

def create_day(day_number: int, morning: ActivityBlock, afternoon: ActivityBlock, evening: ActivityBlock) -> Day:
    return Day(
        day_number=day_number,
        title=f"Day {day_number}",
        morning=morning,
        afternoon=afternoon,
        evening=evening,
        meals=MealSuggestion(
            breakfast="Local Cafe", lunch="Local Restaurant", dinner="Local Diner",
            breakfast_venue="Local Cafe", lunch_venue="Local Restaurant", dinner_venue="Local Diner"
        ),
        budget_estimate=BudgetLevel.MEDIUM,
    )

# Baseline coordinates: Center of a city
LAT_CENTER = 40.0
LON_CENTER = -70.0

# 1 degree of latitude is ~111 km.
# 1 degree of longitude at 40 degrees latitude is ~85 km.

from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry

def get_constraints_for_acts(*acts) -> dict:
    return {
        "poi_registry": POIRegistry([
            NormalizedPOI(
                poi_id=act.location, name=act.location, category="test", sub_category="activity",
                latitude=act.lat, longitude=act.lon,
            )
            for act in acts
            if act.is_verified and act.lat is not None
        ])
    }

def test_efficient_route():
    # 1. Efficient route -> passes
    # 2. 10-20km normal movement -> passes
    # 0.1 deg lat difference = ~11 km
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", LAT_CENTER + 0.1, LON_CENTER)  # ~11 km away
    e = create_activity("Charlie", LAT_CENTER + 0.2, LON_CENTER)  # another ~11 km away

    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    constraints = get_constraints_for_acts(m, a, e)
    report = ItineraryValidator.validate(iti, constraints)
    assert report.is_valid
    assert not any("GEOGRAPHIC_INEFFICIENCY" in w for w in report.soft_warnings)


def test_soft_warning_jump():
    # 3. >25km jump -> SOFT warning
    # 0.3 deg lat = ~33 km
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", LAT_CENTER + 0.3, LON_CENTER)  # ~33 km away
    e = create_activity("Charlie", LAT_CENTER + 0.3, LON_CENTER)

    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    constraints = get_constraints_for_acts(m, a, e)
    report = ItineraryValidator.validate(iti, constraints)
    assert report.is_valid  # Soft warnings don't fail validation
    assert any("Distance jump of 33.4 km" in w for w in report.soft_warnings)


def test_long_jump_is_a_soft_warning():
    # 4. >50km jump -> reported, but not worth another LLM pass
    # 0.6 deg lat = ~66 km
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", LAT_CENTER + 0.6, LON_CENTER)  # ~66 km away
    e = create_activity("Charlie", LAT_CENTER + 0.6, LON_CENTER)

    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    constraints = get_constraints_for_acts(m, a, e)
    report = ItineraryValidator.validate(iti, constraints)
    assert report.is_valid
    assert any("Distance jump of 66.7 km" in w for w in report.quality_soft)


def test_dispersed_day_is_a_hard_violation():
    # >150km in one day is unrealistic -> HARD violation
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", LAT_CENTER + 0.8, LON_CENTER)
    e = create_activity("Charlie", LAT_CENTER + 1.6, LON_CENTER)

    report = ItineraryValidator.validate(
        create_test_itinerary([create_day(1, m, a, e)]), get_constraints_for_acts(m, a, e)
    )
    assert not report.is_valid
    assert any("geographically dispersed" in v for v in report.user_constraint_hard)


def test_severe_backtracking():
    # 5. A -> B -> A severe backtracking -> HARD violation
    # 6. A -> B -> C where A/C are close but B is far -> HARD violation
    
    # A and C are exactly same location (distance 0)
    # B is 0.2 deg lat (~22 km) away. > GEO_BACKTRACK_JUMP_KM (15)
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", LAT_CENTER + 0.2, LON_CENTER)
    e = create_activity("Charlie", LAT_CENTER, LON_CENTER)

    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    constraints = get_constraints_for_acts(m, a, e)
    report = ItineraryValidator.validate(iti, constraints)
    assert not report.is_valid
    assert any("Severe backtracking detected" in v for v in report.hard_violations)


def test_missing_or_unverified_coordinates():
    # 7. Missing coordinates -> skipped
    # 8. Unverified activity -> skipped
    
    # A and B are very far (> 60km), but B is missing coordinates.
    m = create_activity("Alpha", LAT_CENTER, LON_CENTER)
    a = create_activity("Bravo", None, None) 
    e = create_activity("Charlie", LAT_CENTER + 0.6, LON_CENTER, is_verified=False) # C is unverified

    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    constraints = get_constraints_for_acts(m, a, e)
    report = ItineraryValidator.validate(iti, constraints)
    
    # Verify that GEOGRAPHIC_INEFFICIENCY is NOT present.
    assert not any("GEOGRAPHIC_INEFFICIENCY" in v for v in report.hard_violations)


def test_multiple_days_and_repair_prompt():
    # 9. Multiple days -> validate independently
    # 10. Multiple geographic violations -> all relevant days captured
    # 11. Repair prompt contains geographic repair guidance
    
    # Day 1: Efficient
    d1 = create_day(1, 
        create_activity("AlphaOne", LAT_CENTER, LON_CENTER),
        create_activity("BravoOne", LAT_CENTER, LON_CENTER),
        create_activity("CharlieOne", LAT_CENTER, LON_CENTER)
    )
    # Day 2: Dispersed (> 150km)
    d2 = create_day(2,
        create_activity("AlphaTwo", LAT_CENTER, LON_CENTER),
        create_activity("BravoTwo", LAT_CENTER + 0.8, LON_CENTER),
        create_activity("CharlieTwo", LAT_CENTER + 1.6, LON_CENTER)
    )
    # Day 3: Backtracking
    d3 = create_day(3,
        create_activity("AlphaThree", LAT_CENTER, LON_CENTER),
        create_activity("BravoThree", LAT_CENTER + 0.3, LON_CENTER),
        create_activity("CharlieThree", LAT_CENTER, LON_CENTER)
    )
    
    iti = create_test_itinerary([d1, d2, d3])
    
    constraints = get_constraints_for_acts(
        d1.morning, d1.afternoon, d1.evening,
        d2.morning, d2.afternoon, d2.evening,
        d3.morning, d3.afternoon, d3.evening
    )
    report = ItineraryValidator.validate(iti, constraints)
    
    assert not report.is_valid
    
    # Check violations
    assert not any("Day 1" in v for v in report.hard_violations)
    assert any("Day 2" in v and "geographically dispersed" in v for v in report.hard_violations)
    assert any("Day 3" in v and "Severe backtracking" in v for v in report.hard_violations)
    
    # Check target_days parsing
    assert report.target_days == [2, 3]
    
    # Check repair prompt guidance
    prompt = report.to_repair_prompt()
    assert "Geographic inefficiency detected. Reorder activities to reduce unnecessary travel" in prompt


def test_existing_poi_grounding_intact():
    # 12. Existing POI grounding behavior remains intact
    # We'll simulate a day with an unverified venue and see if it properly returns UNVERIFIED_VENUE
    m = create_activity("Fake Place", None, None, is_verified=False)
    a = create_activity("Bravo", LAT_CENTER, LON_CENTER)
    e = create_activity("Charlie", LAT_CENTER, LON_CENTER)
    
    day = create_day(1, m, a, e)
    iti = create_test_itinerary([day])
    
    # If the location "Fake Place" was not in candidates, validator sets is_verified=False and adds UNVERIFIED_VENUE
    # Let's pass a dummy constraint to simulate POI grounding miss
    constraints = get_constraints_for_acts(a, e)
    
    report = ItineraryValidator.validate(iti, constraints)
    
    # Reported and left without a verified badge, but not a reason to regenerate the day
    assert report.is_valid
    assert any("[UNVERIFIED_VENUE Day 1]" in v for v in report.poi_soft)
    assert not iti.days[0].morning.is_verified
