import pytest
from unittest.mock import patch

from unittest.mock import patch, MagicMock, AsyncMock
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.application.use_cases.state_graph.core import StateGraphEngine
from backend.infrastructure.adapters.nominatim_place_resolver import NominatimPlaceResolver
from backend.infrastructure.adapters.overpass_poi_adapter import OverpassPOIAdapter
from backend.application.use_cases.state_graph.nodes import generator_node

pytestmark = pytest.mark.usefixtures("days_without_a_plan")

@pytest.fixture
def engine():
    engine = StateGraphEngine(
        llm_client=MagicMock(),
        embedding_client=AsyncMock(),
        vector_store=AsyncMock(),
        itinerary_repo=AsyncMock(),
        knowledge_service=AsyncMock(),
        registry_resolver=AsyncMock(),
    )
    engine._knowledge_service.get_context_for_destination.return_value = []
    engine._registry_resolver.resolve.return_value = []
    engine.place_resolver = NominatimPlaceResolver()
    engine._poi_discovery = OverpassPOIAdapter()
    return engine

@pytest.fixture
def base_request():
    req = TripRequest(
        destinations=["Kyoto"],
        start_date="2026-10-10",
        duration_days=3,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
    )
    place = CanonicalPlace(
        raw_query="Kyoto", name="Kyoto", display_name="Kyoto, Japan",
        country="Japan", country_code="jp", administrative_area="Kyoto Prefecture",
        district=None, place_type="city", latitude=35.0116, longitude=135.7681,
        is_verified=True
    )
    object.__setattr__(req, "resolved_destinations", {"Kyoto": place})
    return req

def make_multi_day_json(d2_morning_loc, d2_afternoon_loc, d2_evening_loc, d4_morning_loc=None, d4_afternoon_loc=None, days=3, return_days=None):
    """
    Day 1: Valid close POIs (Museum -> Cafe -> Park)
    Day 2: Parametrized locations to test jumps/fixes
    Day 3: Valid close POIs (Shrine -> Rest -> Walk)
    Day 4: Optional, for testing multiple violations
    """
    days_list = [
        {
          "day_number": 1,
          "title": "Day 1 Valid",
          "city": "Kyoto",
          "morning": {
            "description": "Morning at " + "Valid Alpha Museum 1", "location": "Valid Alpha Museum 1",
            "why_recommended": "Culture", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "afternoon": {
            "description": "Afternoon at " + "Valid Beta Cafe 1", "location": "Valid Beta Cafe 1",
            "why_recommended": "Food", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "evening": {
            "description": "Evening at " + "Valid Gamma Park 1", "location": "Valid Gamma Park 1",
            "why_recommended": "Relax", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "meals": {
            "breakfast": "Hotel 1", "lunch": "Lunch 1", "dinner": "Dinner 1",
            "breakfast_city": "Kyoto", "lunch_city": "Kyoto", "dinner_city": "Kyoto"
          },
          "budget_estimate": "medium", "tips": []
        },
        {
          "day_number": 2,
          "title": "Day 2 Test",
          "city": "Kyoto",
          "morning": {
            "description": "Morning at " + d2_morning_loc, "location": d2_morning_loc,
            "why_recommended": "Culture", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "afternoon": {
            "description": "Afternoon at " + d2_afternoon_loc, "location": d2_afternoon_loc,
            "why_recommended": "Nature", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "evening": {
            "description": "Evening at " + d2_evening_loc, "location": d2_evening_loc,
            "why_recommended": "Relax", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "meals": {
            "breakfast": "Hotel 2", "lunch": "Lunch 2", "dinner": "Dinner 2",
            "breakfast_city": "Kyoto", "lunch_city": "Kyoto", "dinner_city": "Kyoto"
          },
          "budget_estimate": "medium", "tips": []
        },
        {
          "day_number": 3,
          "title": "Day 3 Valid",
          "city": "Kyoto",
          "morning": {
            "description": "Morning at " + "Valid Delta Shrine 3", "location": "Valid Delta Shrine 3",
            "why_recommended": "Culture", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "afternoon": {
            "description": "Afternoon at " + "Valid Epsilon Rest 3", "location": "Valid Epsilon Rest 3",
            "why_recommended": "Relax", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "evening": {
            "description": "Evening at " + "Valid Zeta Walk 3", "location": "Valid Zeta Walk 3",
            "why_recommended": "Nature", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "meals": {
            "breakfast": "Hotel 3", "lunch": "Lunch 3", "dinner": "Dinner 3",
            "breakfast_city": "Kyoto", "lunch_city": "Kyoto", "dinner_city": "Kyoto"
          },
          "budget_estimate": "medium", "tips": []
        }
    ]
    
    if days == 4 and d4_morning_loc:
        days_list.append({
          "day_number": 4,
          "title": "Day 4 Test",
          "city": "Kyoto",
          "morning": {
            "description": "Morning at " + d4_morning_loc, "location": d4_morning_loc,
            "why_recommended": "Culture", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "afternoon": {
            "description": "Afternoon at " + d4_afternoon_loc, "location": d4_afternoon_loc,
            "why_recommended": "Nature", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "evening": {
            "description": "Evening at " + "Valid Iota Park 4", "location": "Valid Iota Park 4",
            "why_recommended": "Relax", "duration_estimate": "2h", "cost_estimate": "$0",
            "reservation_needed": False, "transport_suggestion": "walk", "city": "Kyoto",
            "lat": 35.0, "lon": 135.7
          },
          "meals": {
            "breakfast": "Hotel 4", "lunch": "Lunch 4", "dinner": "Dinner 4",
            "breakfast_city": "Kyoto", "lunch_city": "Kyoto", "dinner_city": "Kyoto"
          },
          "budget_estimate": "medium", "tips": []
        })
        
    if return_days:
        days_list = [d for d in days_list if d["day_number"] in return_days]
        
    return '{"days": ' + str(days_list).replace("'", '"').replace("False", "false") + ', "model_used": "mock"}'

def create_mock_pois():
    pois = [
        DiscoveredPOI("Valid Alpha Museum 1", "museum", 35.01, 135.76),
        DiscoveredPOI("Valid Beta Cafe 1", "cafe", 35.011, 135.761),
        DiscoveredPOI("Valid Gamma Park 1", "park", 35.012, 135.762),
        DiscoveredPOI("Valid Delta Shrine 3", "historical", 35.02, 135.75),
        DiscoveredPOI("Valid Epsilon Rest 3", "restaurant", 35.021, 135.751),
        DiscoveredPOI("Valid Zeta Walk 3", "park", 35.022, 135.752),
        DiscoveredPOI("North Alpha Museum", "museum", 35.10, 135.76),
        DiscoveredPOI("South Beta Cafe", "cafe", 34.90, 135.76),
        DiscoveredPOI("Far South Gamma Cafe", "cafe", 34.50, 135.76),
        DiscoveredPOI("North Delta Cafe", "cafe", 35.11, 135.76),
        DiscoveredPOI("North Epsilon Park", "park", 35.12, 135.76),
        DiscoveredPOI("East Zeta Shrine", "historical", 35.0, 136.0),
        DiscoveredPOI("West Eta Rest", "restaurant", 35.0, 135.5),
        DiscoveredPOI("East Theta Rest", "restaurant", 35.0, 136.01),
        DiscoveredPOI("Valid Iota Park 4", "park", 35.0, 136.02),
    ]
        
    return pois

@pytest.mark.asyncio
async def test_partial_repair_behavior(engine, base_request):
    with patch('backend.application.services.poi_search_service.POI_CATEGORY_TOP_K', 100):
        """
        PHASE 6C.1: Day 1 valid, Day 2 backtracks, Day 3 valid.
        Verify Day 2 is repaired, Days 1 and 3 are unchanged.
        """
        mock_discovery = MagicMock()
        mock_discovery.search = AsyncMock(
        return_value=create_mock_pois())
        engine._poi_discovery = mock_discovery
    
        # Attempt 1: Day 2 goes north -> south -> north (severe backtracking)
        json_fail = make_multi_day_json("North Alpha Museum", "South Beta Cafe", "North Epsilon Park")
    
        # Attempt 2: Day 2 is fixed (North Museum -> North Cafe -> North Park). The LLM is instructed to return ONLY the repaired day.
        json_pass = make_multi_day_json("North Alpha Museum", "North Delta Cafe", "North Epsilon Park", return_days=[2])
    
        call_count = [0]
        async def mock_stream(*args, **kwargs):
            if call_count[0] == 0:
                call_count[0] += 1
                yield json_fail
            else:
                yield json_pass
            
        engine._llm.stream.side_effect = mock_stream
    
        with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy_gen:
            async for event in engine.run(request=base_request):
                pass
            
            state = spy_gen.call_args_list[-1][0][0]
        
        repair_events = [e for e in state.trace_events if e.node == "repair"]
        assert len(repair_events) == 1
        assert state.status == "success"
    
        # Verify days
        days = state.itinerary.days
        assert len(days) == 3
    
        # Day 1 remains unchanged and verified
        assert days[0].morning.location == "Valid Alpha Museum 1"
        assert days[0].morning.is_verified is True
        assert days[0].morning.lat == 35.01
    
        # Day 2 is repaired
        assert days[1].afternoon.location == "North Delta Cafe"
        assert days[1].afternoon.is_verified is True
        assert days[1].afternoon.lat == 35.11
    
        # Day 3 remains unchanged and verified
        assert days[2].morning.location == "Valid Delta Shrine 3"
        assert days[2].morning.is_verified is True

@pytest.mark.asyncio
async def test_multiple_violations(engine):
    with patch('backend.application.services.poi_search_service.POI_CATEGORY_TOP_K', 100):
        """
        PHASE 6C.2: Day 1 valid, Day 2 inefficient, Day 3 valid, Day 4 inefficient.
        Both affected days repaired, unaffected intact.
        """
        req = TripRequest(
            destinations=["Kyoto"], start_date="2026-10-10", duration_days=4,
            budget=BudgetLevel.MEDIUM, interests=[Interest.CULTURE]
        )
        place = CanonicalPlace(
            raw_query="Kyoto", name="Kyoto", display_name="Kyoto, Japan",
            country="Japan", country_code="jp", administrative_area="Kyoto Prefecture",
            district=None, place_type="city", latitude=35.0116, longitude=135.7681, is_verified=True
        )
        object.__setattr__(req, "resolved_destinations", {"Kyoto": place})
        
        mock_discovery = MagicMock()
        mock_discovery.search = AsyncMock(
        return_value=create_mock_pois())
        engine._poi_discovery = mock_discovery
        
        # Attempt 1: Day 2 and Day 4 backtrack
        json_fail = make_multi_day_json("North Alpha Museum", "South Beta Cafe", "North Epsilon Park", "East Zeta Shrine", "West Eta Rest", 4)
        
        # Attempt 2: Both Day 2 and Day 4 are fixed
        json_pass = make_multi_day_json("North Alpha Museum", "North Delta Cafe", "North Epsilon Park", "East Zeta Shrine", "East Theta Rest", 4, return_days=[2, 4])
        
        call_count = [0]
        async def mock_stream(*args, **kwargs):
            if call_count[0] == 0:
                call_count[0] += 1
                yield json_fail
            else:
                yield json_pass
                
        engine._llm.stream.side_effect = mock_stream
        
        with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy_gen:
            async for event in engine.run(request=req):
                pass
                
            state = spy_gen.call_args_list[-1][0][0]
            
        repair_events = [e for e in state.trace_events if e.node == "repair"]
        assert len(repair_events) == 1
        assert state.status == "success"
        
        days = state.itinerary.days
        assert len(days) == 4
        
        # Day 1 & 3 untouched
        assert days[0].morning.location == "Valid Alpha Museum 1"
        assert days[2].morning.location == "Valid Delta Shrine 3"
        
        # Day 2 & 4 repaired
        assert days[1].afternoon.location == "North Delta Cafe"
        assert days[3].afternoon.location == "East Theta Rest"

@pytest.mark.asyncio
async def test_repair_safety(engine, base_request):
    with patch('backend.application.services.poi_search_service.POI_CATEGORY_TOP_K', 100):
        """
        PHASE 6C.3: Repair cannot introduce unverified venue.
        A hallucinated venue in the repaired output stays unverified and has no coordinates.
        """
        mock_discovery = MagicMock()
        mock_discovery.search = AsyncMock(
        return_value=create_mock_pois())
        engine._poi_discovery = mock_discovery
    
        # Attempt 1: Day 2 backtracks
        json_fail_1 = make_multi_day_json("North Alpha Museum", "South Beta Cafe", "North Epsilon Park")
    
        # Attempt 2: Day 2 "fixed" distance but hallucinates "Fake North Cafe"
        json_fail_2 = make_multi_day_json("North Alpha Museum", "Fake North Cafe", "North Epsilon Park", return_days=[2])
    
        # Attempt 3: Day 2 properly fixed with verified venue
        json_pass = make_multi_day_json("North Alpha Museum", "North Delta Cafe", "North Epsilon Park", return_days=[2])
    
        call_count = [0]
        async def mock_stream(*args, **kwargs):
            if call_count[0] == 0:
                call_count[0] += 1
                yield json_fail_1
            elif call_count[0] == 1:
                call_count[0] += 1
                yield json_fail_2
            else:
                yield json_pass
            
        engine._llm.stream.side_effect = mock_stream
    
        with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy_gen:
            async for event in engine.run(request=base_request):
                pass
            
            state = spy_gen.call_args_list[-1][0][0]
        
        repair_events = [e for e in state.trace_events if e.node == "repair"]
        # Only the route is repaired; an unknown name alone does not trigger another pass
        assert len(repair_events) == 1
        assert state.status == "success"
    
        days = state.itinerary.days
        assert days[1].afternoon.is_verified is False
        assert days[1].afternoon.lat is None
