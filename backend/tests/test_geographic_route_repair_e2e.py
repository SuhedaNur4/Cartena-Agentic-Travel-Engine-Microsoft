import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.application.use_cases.state_graph.core import StateGraphEngine
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.models.place import CanonicalPlace
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.core.exceptions import LLMUnavailableError
import json

pytestmark = pytest.mark.usefixtures("days_without_a_plan")

# Setup standard fake POIs
LAT_CENTER = 40.0
LON_CENTER = -70.0

MOCK_POIS = [
    DiscoveredPOI(name="Alpha", category="museum", latitude=LAT_CENTER, longitude=LON_CENTER),
    DiscoveredPOI(name="Charlie", category="park", latitude=LAT_CENTER + 0.1, longitude=LON_CENTER), # ~11km
    DiscoveredPOI(name="Bravo", category="cafe", latitude=LAT_CENTER + 0.6, longitude=LON_CENTER),   # ~66km
    DiscoveredPOI(name="Delta", category="park", latitude=LAT_CENTER + 0.25, longitude=LON_CENTER),   # ~28km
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
async def test_venue_outside_the_city_is_not_grounded(engine, base_request):
    """
    Phase 6B.1 - Bravo is 66km from the city center, so discovery drops it. The plan keeps
    the name without a verified badge or coordinates, and is not regenerated for it.
    """
    json_fail = make_json("Alpha", "Bravo", "Charlie")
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
        
    assert engine._llm.stream.call_count == 1

    done_events = [e for e in events if e.get("type") == "done"]
    assert len(done_events) == 1, "Pipeline did not finish successfully."
    
    saved_itinerary = engine._repo.save.call_args[0][0]
    day = saved_itinerary.days[0]

    assert day.morning.location == "Alpha" and day.morning.is_verified
    assert day.evening.location == "Charlie" and day.evening.is_verified
    assert "Bravo" in day.afternoon.description
    assert not day.afternoon.is_verified and day.afternoon.lat is None

@pytest.mark.asyncio
async def test_geographic_repair_e2e_backtracking(engine, base_request):
    """
    Phase 6B.2 - Severe Backtracking.
    Initial: Alpha (0km) -> Delta (28km) -> Echo (0km) [legs > 20km, but return < 5km]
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
        
    assert engine._llm.stream.call_count == 2, "Repair loop was not triggered!"

    done_events = [e for e in events if e.get("type") == "done"]
    assert len(done_events) == 1
    
    saved_itinerary = engine._repo.save.call_args[0][0]
    day = saved_itinerary.days[0]
    
    assert day.afternoon.location == "Charlie"

@pytest.mark.asyncio
async def test_geographic_repair_safety_limits(engine, base_request):
    """
    Phase 6B.3 - Safety limits & existing repair limits.
    If the route never gets better, repairs stop at the limit and the best plan is kept.
    """
    json_fail = make_json("Alpha", "Delta", "Echo")
    
    def mock_stream_fail_factory(*args, **kwargs):
        async def mock_stream_fail():
            yield json_fail
        return mock_stream_fail()
        
    engine._llm.stream.side_effect = mock_stream_fail_factory
    
    events = []
    async for event in engine.run(request=base_request):
        events.append(event)
        
    # One round for the city, one for the whole trip
    assert engine._llm.stream.call_count == 1 + 2 * WorkflowState(request=base_request).max_repairs
    assert any("Repair Exhausted" in e.get("name", "") for e in events)
    assert [e.get("type") for e in events].count("done") == 1


def _answers(engine, *answers):
    """The LLM gives these answers in turn; an exception stands for a lost connection."""
    remaining = list(answers)

    def stream(*args, **kwargs):
        answer = remaining.pop(0)

        async def tokens():
            if isinstance(answer, Exception):
                yield "Day 1: Test"
                raise answer
            yield answer
        return tokens()

    engine._llm.stream.side_effect = stream


async def _run(engine, request):
    events = [event async for event in engine.run(request=request)]
    return events, [e.get("name", "") for e in events], [e.get("type") for e in events]


@pytest.mark.asyncio
async def test_answer_of_the_last_repair_is_validated(engine, base_request):
    """The last allowed repair fixes the route: its places are verified and nothing is exhausted."""
    bad, good = make_json("Alpha", "Delta", "Echo"), make_json("Alpha", "Charlie", "Echo")
    calls = 1 + 2 * WorkflowState(request=base_request).max_repairs
    _answers(engine, *[bad] * (calls - 1), good)

    _, names, types = await _run(engine, base_request)

    assert engine._llm.stream.call_count == calls
    assert types.count("done") == 1
    assert "Repair Exhausted - Proceeding with generated itinerary" not in names
    afternoon = engine._repo.save.call_args[0][0].days[0].afternoon
    assert afternoon.location == "Charlie" and afternoon.is_verified and afternoon.lat is not None


@pytest.mark.asyncio
async def test_lost_model_ends_the_generation_with_a_clear_message(engine, base_request):
    _answers(engine, LLMUnavailableError("http://10.0.0.5:11434 refused"))

    events, _, types = await _run(engine, base_request)

    assert engine._llm.stream.call_count == 1, "No repairs without a model"
    errors = [e["message"] for e in events if e.get("type") == "error"]
    assert len(errors) == 1 and "Ollama is running" in errors[0] and "10.0.0.5" not in errors[0]
    assert "done" not in types
    engine._repo.save.assert_not_called()


@pytest.mark.asyncio
async def test_plan_survives_a_model_lost_during_repairs(engine, base_request):
    """The city repair and the whole-trip repair both lose the model: the first plan is kept."""
    lost = LLMUnavailableError("gone")
    _answers(engine, make_json("Alpha", "Delta", "Echo"), lost, lost)

    _, names, types = await _run(engine, base_request)

    assert engine._llm.stream.call_count == 3
    assert types.count("done") == 1 and "error" not in types
    assert any("Repair Exhausted" in name for name in names)
    assert engine._repo.save.call_args[0][0].days[0].morning.location == "Alpha"
