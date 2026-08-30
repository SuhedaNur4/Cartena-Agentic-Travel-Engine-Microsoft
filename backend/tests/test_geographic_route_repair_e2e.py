import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.application.use_cases.state_graph.core import StateGraphEngine
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.models.place import CanonicalPlace
from backend.application.use_cases.state_graph.state import WorkflowState
import json

# Setup standard fake POIs
LAT_CENTER = 40.0
LON_CENTER = -70.0

MOCK_POIS = [
    DiscoveredPOI(name="Alpha", category="museum", latitude=LAT_CENTER, longitude=LON_CENTER),
    DiscoveredPOI(name="Charlie", category="park", latitude=LAT_CENTER + 0.1, longitude=LON_CENTER), # ~11km
    DiscoveredPOI(name="Bravo", category="cafe", latitude=LAT_CENTER + 0.6, longitude=LON_CENTER),   # ~66km
    DiscoveredPOI(name="Delta", category="park", latitude=LAT_CENTER + 0.3, longitude=LON_CENTER),   # ~33km
    DiscoveredPOI(name="Echo", category="museum", latitude=LAT_CENTER, longitude=LON_CENTER), # 0km from Alpha
]

def make_json(m_loc, a_loc, e_loc):
    return json.dumps({
        "days": [
            {
                "day_number": 1,
                "title": "Day 1",
                "city": "TestCity",
                "morning": {
                    "description": "Visit " + m_loc,
                    "location": m_loc,
                    "why_recommended": "Fun",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "city": "TestCity",
                    "lat": None,
                    "lon": None
                },
                "afternoon": {
                    "description": "Visit " + a_loc,
                    "location": a_loc,
                    "why_recommended": "Fun",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "city": "TestCity",
                    "lat": None,
                    "lon": None
                },
                "evening": {
                    "description": "Visit " + e_loc,
                    "location": e_loc,
                    "why_recommended": "Fun",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "city": "TestCity",
                    "lat": None,
                    "lon": None
                },
                "meals": {
                    "breakfast": "Local Cafe",
                    "lunch": "Local Restaurant",
                    "dinner": "Local Diner",
                    "breakfast_city": "TestCity",
                    "lunch_city": "TestCity",
                    "dinner_city": "TestCity",
                    "breakfast_venue": "Local Cafe",
                    "lunch_venue": "Local Restaurant",
                    "dinner_venue": "Local Diner"
                },
                "budget_estimate": "medium",
                "tips": ["Tip 1"]
            }
        ],
        "model_used": "mock"
    })

@pytest.fixture
def base_request():
    return TripRequest(
        destinations=["TestCity"],
        start_date="2026-10-10",
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "TestCity": CanonicalPlace(
                raw_query="TestCity", name="TestCity", display_name="TestCity",
                country="TestCountry", country_code="tc",
                administrative_area=None, district=None,
                place_type="city", latitude=LAT_CENTER, longitude=LON_CENTER,
                is_verified=True
            )
        }
    )

@pytest.fixture
def engine():
    eng = StateGraphEngine(
        llm_client=MagicMock(),
        embedding_client=AsyncMock(),
        vector_store=AsyncMock(),
        itinerary_repo=AsyncMock(),
        knowledge_service=AsyncMock(),
        registry_resolver=AsyncMock(),
    )
    eng._knowledge_service.get_context_for_destination.return_value = []
    eng._registry_resolver.resolve.return_value = []
    
    # Mock place resolver
    mock_place_resolver = AsyncMock()
    eng.place_resolver = mock_place_resolver
    
    # Mock POI discovery
    mock_poi_adapter = AsyncMock()
    mock_poi_adapter.search.return_value = MOCK_POIS
    eng._poi_discovery = mock_poi_adapter
    
    return eng

@pytest.mark.asyncio
async def test_geographic_repair_e2e_hard_jump(engine, base_request):
    """
    Phase 6B.1 - A -> B -> C where jump is >50km.
    Initial: Alpha (0km) -> Bravo (66km) -> Charlie (11km)  [Jump > 50km from Alpha to Bravo]
    Repair: Alpha (0km) -> Charlie (11km) -> Echo (0km)
    """
    # 1. Unreasonable jump > 50km
    json_fail = make_json("Alpha", "Bravo", "Charlie")
    # 2. Sensible route
    json_pass = make_json("Alpha", "Charlie", "Echo")
    
    async def mock_stream_1(*args, **kwargs):
        yield json_fail
        
    async def mock_stream_2(*args, **kwargs):
        yield json_pass
        
    engine._llm.stream.side_effect = [mock_stream_1(), mock_stream_2()]
    
    from backend.domain.services.validator import ItineraryValidator
    
    original_validate = ItineraryValidator.validate
    
    def mock_validate(itinerary, constraints):
        print(f"VALIDATE CALLED WITH POI_CONTEXT: {constraints.get('poi_context')}")
        print(f"VALIDATE CALLED WITH DISCOVERED_POIS: {list(constraints.get('discovered_pois', {}).keys())}")
        return original_validate(itinerary, constraints)
        
    events = []
    with patch("backend.domain.services.validator.ItineraryValidator.validate", side_effect=mock_validate):
        async for event in engine.run(request=base_request):
            events.append(event)
        
    print(f"POIS: {events[-1].get('poi_context', 'NOT IN EVENT')}")
    saved_itinerary = engine._repo.save.call_args[0][0]
    print(f"SAVED ITINERARY DAYS LAT: {saved_itinerary.days[0].morning.lat}")
    print(f"MORNING IS_VERIFIED: {saved_itinerary.days[0].morning.is_verified}")
    
    gen_starts = [e for e in events if "Generating itinerary" in e.get("name", "")]
    assert len(gen_starts) == 2, "Repair loop was not triggered!"
    
    done_events = [e for e in events if e.get("type") == "done"]
    assert len(done_events) == 1, "Pipeline did not finish successfully."
    
    # Check that the final saved itinerary is the repaired one
    saved_itinerary = engine._repo.save.call_args[0][0]
    day = saved_itinerary.days[0]
    
    assert day.morning.location == "Alpha"
    assert day.afternoon.location == "Charlie"
    assert day.evening.location == "Echo"
    
    # Ensure they are geographically validated
    assert day.morning.is_verified
    assert day.afternoon.is_verified

@pytest.mark.asyncio
async def test_geographic_repair_e2e_backtracking(engine, base_request):
    """
    Phase 6B.2 - Severe Backtracking.
    Initial: Alpha (0km) -> Delta (33km) -> Echo (0km) [Jump > 15km, but return < 3km]
    Repair: Alpha (0km) -> Charlie (11km) -> Echo (0km) [Efficient]
    """
    json_fail = make_json("Alpha", "Delta", "Echo")
    json_pass = make_json("Alpha", "Charlie", "Echo")
    
    async def mock_stream_1(*args, **kwargs):
        yield json_fail
        
    async def mock_stream_2(*args, **kwargs):
        yield json_pass
        
    engine._llm.stream.side_effect = [mock_stream_1(), mock_stream_2()]
    
    events = []
    async for event in engine.run(request=base_request):
        events.append(event)
        
    error_events = [e for e in events if e.get("type") == "error"]
    if error_events:
        print(f"ERROR EVENT DETECTED: {error_events[0].get('message')}")
        
    gen_starts = [e for e in events if "Generating itinerary" in e.get("name", "")]
    assert len(gen_starts) == 2, "Repair loop was not triggered!"
    
    done_events = [e for e in events if e.get("type") == "done"]
    assert len(done_events) == 1
    
    saved_itinerary = engine._repo.save.call_args[0][0]
    day = saved_itinerary.days[0]
    
    assert day.afternoon.location == "Charlie"

@pytest.mark.asyncio
async def test_geographic_repair_safety_limits(engine, base_request):
    """
    Phase 6B.3 - Safety limits & existing repair limits.
    If it repeatedly hallucinates unreasonable jumps, it should eventually fail or fallback without infinite loop.
    StateGraph limits to 3 repairs usually.
    """
    json_fail = make_json("Alpha", "Bravo", "Charlie")
    
    def mock_stream_fail_factory(*args, **kwargs):
        async def mock_stream_fail():
            yield json_fail
        return mock_stream_fail()
        
    engine._llm.stream.side_effect = mock_stream_fail_factory
    
    events = []
    async for event in engine.run(request=base_request):
        events.append(event)
        
    error_events = [e for e in events if e.get("type") == "error"]
    assert len(error_events) >= 1
    assert "Global validation failed after MAX_REPAIR_ATTEMPTS" in error_events[0].get("message", "")
