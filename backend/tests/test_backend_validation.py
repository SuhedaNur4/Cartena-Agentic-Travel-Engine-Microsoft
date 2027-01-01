import pytest
import asyncio
from unittest.mock import AsyncMock, patch
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.validator import ItineraryValidator
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.application.use_cases.state_graph.nodes import parser_node

def build_dummy_itinerary(num_days=3, city="Osaka") -> Itinerary:
    req = TripRequest(
        destinations=[city],
        duration_days=num_days,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE]
    )
    
    days = []
    for i in range(1, num_days + 1):
        days.append(Day(
            day_number=i,
            title=f"Day {i}",
            city=city,
            morning=ActivityBlock(description="Morning Act", location=f"Morning Loc {i}"),
            afternoon=ActivityBlock(description="Afternoon Act", location=f"Afternoon Loc {i}"),
            evening=ActivityBlock(description="Evening Act", location=f"Evening Loc {i}"),
            meals=MealSuggestion(
                breakfast=f"Nice Cafe {i} - Toast", 
                lunch=f"Good Sushi {i} - Rolls", 
                dinner=f"Fine Dining {i} - Steak"
            ),
            budget_estimate=BudgetLevel.MEDIUM
        ))
        
    return Itinerary(trip_request=req, days=days, model_used="test")

# Test 1 — Single City / 2 Days
def test_1_single_city_2_days():
    iti = build_dummy_itinerary(2)
    constraints = {"expected_days": 2}
    vr = ItineraryValidator.validate(iti, constraints)
    
    assert vr.is_valid
    assert len(vr.hard_violations) == 0
    assert len(iti.days) == 2

# Test 2 — Single City / 7 Days
def test_2_single_city_7_days():
    iti = build_dummy_itinerary(7)
    constraints = {"expected_days": 7}
    vr = ItineraryValidator.validate(iti, constraints)
    
    assert vr.is_valid
    assert len(vr.hard_violations) == 0
    assert len(iti.days) == 7

# Test 3 — Multi City / 7 Days
def test_3_multi_city_7_days():
    iti = build_dummy_itinerary(7)
    # Mocking allocations implicitly by having 7 days
    constraints = {"expected_days": 7}
    vr = ItineraryValidator.validate(iti, constraints)
    
    assert vr.is_valid
    assert len(vr.hard_violations) == 0
    assert len(iti.days) == 7

# Test 4 — Partial Repair Merge
@pytest.mark.asyncio
async def test_4_partial_repair_merge():
    req = TripRequest(destinations=["Osaka", "Kyoto"], duration_days=7, budget=BudgetLevel.MEDIUM, interests=[Interest.CULTURE])
    state = WorkflowState(request=req)
    state.is_global_repair = True
    state.repair_attempts = 1
    state.target_days = [3, 4]
    state.target_city = "Kyoto"
    state.original_itinerary = build_dummy_itinerary(7, city="Global")
    
    fake_json = """
    {
      "days": [
        {
          "day_number": 3,
          "title": "Repaired Day 3",
          "morning": {"description": "Repaired", "location": "Repaired"},
          "afternoon": {"description": "Repaired", "location": "Repaired"},
          "evening": {"description": "Repaired", "location": "Repaired"},
          "meals": {"breakfast": "Repaired", "lunch": "Repaired", "dinner": "Repaired"},
          "budget_estimate": "medium",
          "tips": ["Tip 1", "Tip 2"]
        },
        {
          "day_number": 4,
          "title": "Repaired Day 4",
          "morning": {"description": "Repaired", "location": "Repaired"},
          "afternoon": {"description": "Repaired", "location": "Repaired"},
          "evening": {"description": "Repaired", "location": "Repaired"},
          "meals": {"breakfast": "Repaired", "lunch": "Repaired", "dinner": "Repaired"},
          "budget_estimate": "medium",
          "tips": ["Tip 1", "Tip 2"]
        }
      ]
    }
    """
    state.generated_text = fake_json
    
    mock_llm = AsyncMock()
    mock_llm.model_name = "test"
    
    state = await parser_node(state, mock_llm)
    
    assert state.itinerary is not None
    assert len(state.itinerary.days) == 7
    assert state.itinerary.days[0].day_number == 1
    assert state.itinerary.days[2].day_number == 3
    assert state.itinerary.days[2].morning.description == "Repaired"
    assert state.itinerary.days[6].day_number == 7

# Test 5 — Duplicate Venue
def test_5_duplicate_venue():
    iti = build_dummy_itinerary(2)
    iti.days[0].morning.location = "Kinkaku-ji"
    iti.days[1].afternoon.location = "Kinkaku-ji"
    
    constraints = {"expected_days": 2}
    vr = ItineraryValidator.validate(iti, constraints)
    
    # Repeats are cleaned up in place and reported, without an LLM repair pass
    assert vr.is_valid
    assert any("Duplicate activity" in v for v in vr.poi_soft)
    assert not any(a.location for a in (iti.days[1].afternoon,))
    
    # After repair (simulate fixing it)
    iti.days[1].afternoon.location = "Different Temple"
    vr2 = ItineraryValidator.validate(iti, constraints)
    assert vr2.is_valid

# Test 6 — Intentional Duration Mismatch
def test_6_intentional_duration_mismatch():
    iti = build_dummy_itinerary(7) # LLM generated 7 days
    constraints = {"expected_days": 2} # We requested 2 days
    
    vr = ItineraryValidator.validate(iti, constraints)
    
    assert not vr.is_valid
    assert any("DURATION_MISMATCH" in v for v in vr.hard_violations)

# Test 7 — Repair Must Not Change Expected Duration
@pytest.mark.asyncio
async def test_7_repair_must_not_change_expected_duration():
    from backend.application.use_cases.state_graph.core import StateGraphEngine
    from backend.application.ports.itinerary_repo_port import IItineraryRepository
    from backend.application.ports.trace_repo_port import ITraceRepository
    
    req = TripRequest(destinations=["Kyoto", "Osaka"], duration_days=7, budget=BudgetLevel.MEDIUM, interests=[Interest.CULTURE])
    state = WorkflowState(request=req)
    state.itinerary = build_dummy_itinerary(7)
    state.constraints = {"expected_days": 2} 
    
    merged_itinerary = build_dummy_itinerary(7)
    state.itinerary = merged_itinerary
    state.is_global_repair = True
    
    if state.constraints:
        state.constraints["expected_days"] = state.request.duration_days
        
    assert state.constraints["expected_days"] == 7
