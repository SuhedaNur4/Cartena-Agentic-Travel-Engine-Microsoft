import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.application.use_cases.state_graph.core import StateGraphEngine
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.api.schemas.responses import ItineraryResponseDTO
from backend.domain.services.validator import ItineraryValidator
import json
import dataclasses

# Mock data
CITIES = ["Kyoto", "Istanbul", "Paris", "New York", "Akyaka", "FictitiousCity123"]

# Mock places
MOCK_PLACES = {
    "Kyoto": CanonicalPlace(raw_query="Kyoto", name="Kyoto", display_name="Kyoto, Japan", country="Japan", country_code="jp", administrative_area="Kyoto", district="Kyoto", latitude=35.0, longitude=135.7, is_verified=True, place_type="city", provider="mock"),
    "Istanbul": CanonicalPlace(raw_query="Istanbul", name="Istanbul", display_name="Istanbul, Turkey", country="Turkey", country_code="tr", administrative_area="Istanbul", district="Istanbul", latitude=41.0, longitude=28.9, is_verified=True, place_type="city", provider="mock"),
    "Paris": CanonicalPlace(raw_query="Paris", name="Paris", display_name="Paris, France", country="France", country_code="fr", administrative_area="Ile-de-France", district="Paris", latitude=48.8, longitude=2.3, is_verified=True, place_type="city", provider="mock"),
    "New York": CanonicalPlace(raw_query="New York", name="New York", display_name="New York, USA", country="USA", country_code="us", administrative_area="NY", district="NY", latitude=40.7, longitude=-74.0, is_verified=True, place_type="city", provider="mock"),
    "Akyaka": CanonicalPlace(raw_query="Akyaka", name="Akyaka", display_name="Akyaka, Turkey", country="Turkey", country_code="tr", administrative_area="Mugla", district="Ula", latitude=37.0, longitude=28.3, is_verified=True, place_type="village", provider="mock"),
    "FictitiousCity123": CanonicalPlace(raw_query="FictitiousCity123", name="FictitiousCity123", display_name="Unknown", country="Unknown", country_code="un", administrative_area=None, district=None, latitude=None, longitude=None, is_verified=False, place_type="unknown", provider="mock")
}

# Mock POIs
MOCK_POIS = {
    "Kyoto": [DiscoveredPOI(name="Kinkaku-ji", category="temple", latitude=35.039, longitude=135.729)],
    "Istanbul": [DiscoveredPOI(name="Hagia Sophia", category="museum", latitude=41.008, longitude=28.978)],
    "Paris": [DiscoveredPOI(name="Louvre", category="museum", latitude=48.860, longitude=2.337)],
    "New York": [DiscoveredPOI(name="Central Park", category="park", latitude=40.781, longitude=-73.966)],
    "Akyaka": [DiscoveredPOI(name="Akyaka Marina", category="marina", latitude=37.051, longitude=28.326)],
    "FictitiousCity123": []
}

def generate_mock_json(city: str, generate_invalid: bool = False):
    venue = MOCK_POIS[city][0].name if city in MOCK_POIS and MOCK_POIS[city] else "Generic City Center"
    if generate_invalid:
        venue = "Made Up Place XYZ"
    
    return json.dumps({
        "days": [
            {
                "day_number": 1,
                "title": f"Explore {city}",
                "city": city,
                "morning": {
                    "description": f"Visit {venue}",
                    "location": venue,
                    "why_recommended": "Great",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "lat": 99.9, # Hallucinated coordinates!
                    "lon": 99.9
                },
                "afternoon": {
                    "description": "Lunch and stroll in downtown",
                    "location": "Downtown",
                    "why_recommended": "Nice",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "lat": 99.9,
                    "lon": 99.9
                },
                "evening": {
                    "description": "Relax and walk in old town",
                    "location": "Old Town",
                    "why_recommended": "Rest",
                    "duration_estimate": "2h",
                    "cost_estimate": "$0",
                    "reservation_needed": False,
                    "transport_suggestion": "walk",
                    "lat": 99.9,
                    "lon": 99.9
                },
                "meals": {
                    "breakfast": "Local Hotel",
                    "lunch": "Local Cafe",
                    "dinner": "Local Restaurant",
                    "breakfast_city": city,
                    "lunch_city": city,
                    "dinner_city": city,
                    "lunch_venue": "Local Cafe",
                    "dinner_venue": "Local Restaurant",
                    "breakfast_venue": "Local Hotel"
                },
                "budget_estimate": "medium",
                "tips": ["Tip 1"]
            }
        ],
        "model_used": "mock"
    })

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
    
    mock_place_resolver = AsyncMock()
    mock_place_resolver.resolve = AsyncMock(side_effect=lambda dest: MOCK_PLACES.get(dest, MOCK_PLACES["FictitiousCity123"]))
    engine.place_resolver = mock_place_resolver
    
    mock_poi_discovery = AsyncMock()
    mock_poi_discovery.search = AsyncMock(side_effect=lambda q: MOCK_POIS.get(q.location.name, []))
    mock_poi_discovery.discover_venues = AsyncMock(side_effect=lambda place, cats: MOCK_POIS.get(place.name, []))
    engine._poi_discovery = mock_poi_discovery
    
    return engine

@pytest.mark.asyncio
@pytest.mark.parametrize("city", CITIES)
async def test_pipeline_multi_city(engine, city):
    request = TripRequest(
        destinations=[city],
        start_date="2026-10-10",
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
    )
    request.resolved_destinations[city] = MOCK_PLACES[city]

    # For the valid run, LLM outputs the real venue (if city is resolvable)
    async def mock_stream(*args, **kwargs):
        yield generate_mock_json(city, generate_invalid=False)
    engine._llm.stream = MagicMock(side_effect=mock_stream)
    
    events = []
    async for event in engine.run(request):
        events.append(event)
        
    done_events = [e for e in events if e["type"] == "done"]
    
    if city == "FictitiousCity123":
        # It's an unresolvable city, so POI discovery is skipped, generating Generic City Center.
        # It should still succeed (graceful fallback)
        assert len(done_events) > 0, f"Failed graceful fallback for {city}"
        
        saved_itinerary = engine._repo.save.call_args[0][0]
        day = saved_itinerary.days[0]
        assert day.morning.is_verified == False
        assert day.morning.lat is None
    else:
        # A valid city
        assert len(done_events) > 0, f"Generation failed for {city}"
        saved_itinerary = engine._repo.save.call_args[0][0]
        day = saved_itinerary.days[0]
        
        # The morning activity should have matched the POI
        assert day.morning.is_verified == True
        assert day.morning.lat == MOCK_POIS[city][0].latitude
        assert day.morning.lon == MOCK_POIS[city][0].longitude
        
        # Verify DTO mapping matches
        from backend.api.schemas.responses import DayDTO
        day_dto = DayDTO(**dataclasses.asdict(day))
        assert day_dto.morning.is_verified == True
        assert day_dto.morning.lat == MOCK_POIS[city][0].latitude
        assert day_dto.morning.lon == MOCK_POIS[city][0].longitude

@pytest.mark.asyncio
async def test_hallucination_triggers_repair(engine):
    # Test Kyoto specifically for hallucination and repair
    city = "Kyoto"
    request = TripRequest(
        destinations=[city],
        start_date="2026-10-10",
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
    )
    request.resolved_destinations[city] = MOCK_PLACES[city]
    
    call_count = 0
    async def mock_stream_with_repair(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First pass: LLM hallucinates an invalid venue
            yield generate_mock_json(city, generate_invalid=True)
        else:
            # Second pass (repair): LLM corrects itself using the prompt
            yield generate_mock_json(city, generate_invalid=False)
            
    engine._llm.stream = MagicMock(side_effect=mock_stream_with_repair)
    
    events = []
    async for event in engine.run(request):
        events.append(event)
        
    done_events = [e for e in events if e["type"] == "done"]
    assert len(done_events) > 0, "Repair loop failed"
    
    # Ensure generator was called twice (initial + repair)
    assert call_count == 2
    
    # Verify the final saved itinerary is verified correctly
    saved_itinerary = engine._repo.save.call_args[0][0]
    day = saved_itinerary.days[0]
    assert day.morning.is_verified == True
    assert day.morning.lat == MOCK_POIS[city][0].latitude
    assert day.morning.lon == MOCK_POIS[city][0].longitude
