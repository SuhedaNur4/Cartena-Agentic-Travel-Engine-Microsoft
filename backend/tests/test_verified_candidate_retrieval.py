"""
Phase 7B Tests: Verified Candidate Retrieval

Covers:
1.  POI candidates retrieved through POISearchService
2.  Search expansion invoked when initial query returns 0 results
3.  Radius expansion as fallback
4.  Completely empty search remains graceful (no fake venue)
5.  Retrieved candidates reach planner poi_context
6.  discovered_pois contains the same structured DiscoveredPOI objects
7.  Candidate id/provider survive the pipeline
8.  LLM prompt contains [VERIFIED VENUES (POIs)] block
9.  Prompt instructs LLM not to invent venues or coordinates
10. Empty provider results do not create fake venues
11. Existing POI grounding still verifies a generated venue against retrieved POIs
12. Verified POI coordinates come from DiscoveredPOI, not LLM output
"""
import pytest
import pytest_asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch
from dataclasses import replace

from backend.application.services.poi_search_service import POISearchService
from backend.application.services.cached_poi_provider import CachedPOIProvider
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery
from backend.domain.models.place import CanonicalPlace
from backend.domain.services import prompt_builder
from backend.domain.services.poi_normalizer import POINormalizer
from backend.domain.services.poi_registry import POIRegistry


# ── Shared fixtures ──────────────────────────────────────────────────────────

def _place(name: str = "Tokyo", lat: float = 35.68, lon: float = 139.69) -> CanonicalPlace:
    return CanonicalPlace(
        raw_query=name.lower(),
        name=name,
        display_name=f"{name}, Japan",
        country="Japan",
        country_code="jp",
        administrative_area=name,
        district=name,
        latitude=lat,
        longitude=lon,
        place_type="city",
        is_verified=True,
        provider="mock",
    )


def _poi(name: str, cat: str = "museum",
         lat: float = 35.68, lon: float = 139.69,
         poi_id: str | None = None, provider: str = "overpass") -> DiscoveredPOI:
    return DiscoveredPOI(
        id=poi_id or f"overpass:node/99{hash(name) % 9999}",
        provider=provider,
        name=name,
        category=cat,
        latitude=lat,
        longitude=lon,
        address="1 Test St",
    )


def registry_of(*pois: DiscoveredPOI) -> dict:
    """Validator constraints holding the given venues, as planner_node builds them."""
    normalizer = POINormalizer()
    return {"poi_registry": POIRegistry([normalizer.normalize(p, _place()) for p in pois])}


class StubProvider(IPOIDiscovery):
    """Deterministic fake provider. Supports a per-call response plan."""
    def __init__(self, call_responses: list[list[DiscoveredPOI]]):
        self._responses = iter(call_responses)
        self.call_args_history: list[POISearchQuery] = []

    async def search(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        self.call_args_history.append(query)
        try:
            return next(self._responses)
        except StopIteration:
            return []


# ── 1. POI candidates retrieved through POISearchService ─────────────────────

@pytest.mark.asyncio
async def test_poi_search_service_returns_candidates():
    venues = [_poi("Tokyo National Museum"), _poi("Ueno Park", "park")]
    provider = StubProvider([[*venues]])
    service = POISearchService(provider)

    result = await service.find_venues(POISearchQuery(location=_place(), categories=["museum", "park"]))

    assert len(result) == 2
    assert result[0].name == "Tokyo National Museum"
    assert result[1].name == "Ueno Park"


# ── 2. Search expansion: first attempt 0 results, second finds candidates ────

@pytest.mark.asyncio
async def test_search_expansion_on_empty_first_result():
    fallback = [_poi("Akihabara Club", "club")]
    # Step 0 (original): 0 results; Step 1 (clear intents): 1 result
    provider = StubProvider([[], fallback])
    service = POISearchService(provider)

    query = POISearchQuery(
        location=_place(),
        categories=["club"],
        intent_keywords=["techno", "rooftop"],
    )
    result = await service.find_venues(query)

    assert len(result) == 1
    assert result[0].name == "Akihabara Club"
    # Two calls were made (original + first expansion)
    assert len(provider.call_args_history) == 2
    # Second call had intent_keywords cleared
    assert provider.call_args_history[1].intent_keywords == []


# ── 3. Radius expansion as fallback ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_radius_expansion_fallback():
    final = [_poi("Far Cafe", "cafe")]
    # Step 0, Step 1 (clear intents): 0; Step 2 (radius ×2): 1 result
    provider = StubProvider([[], [], final])
    service = POISearchService(provider)

    query = POISearchQuery(location=_place(), categories=["cafe"], intent_keywords=["rooftop"])
    result = await service.find_venues(query)

    assert len(result) == 1
    assert result[0].name == "Far Cafe"
    # Third call used wider radius
    third_call = provider.call_args_history[2]
    assert third_call.radius_meters == query.radius_meters * 2


# ── 4. Completely empty search remains graceful ──────────────────────────────

@pytest.mark.asyncio
async def test_all_expansion_steps_empty_returns_empty_no_fake_venues():
    # All steps return empty
    provider = StubProvider([[], [], [], []])
    service = POISearchService(provider)

    result = await service.find_venues(POISearchQuery(location=_place(), categories=["nightclub"]))

    assert result == []


# ── 5. Candidates reach planner poi_context ──────────────────────────────────

@pytest.mark.asyncio
async def test_candidates_reach_planner_poi_context(engine, base_request):
    """Candidates from a mock provider populate the day's venue list."""
    mock_discovery = AsyncMock(spec=IPOIDiscovery)
    mock_discovery.search = AsyncMock(return_value=[
        _poi("Senso-ji Temple", "monument", 35.7148, 139.7967),
    ])
    # Also expose discover_venues for backward-compat path
    mock_discovery.discover_venues = AsyncMock(return_value=[
        _poi("Senso-ji Temple", "monument", 35.7148, 139.7967),
    ])
    engine._poi_discovery = mock_discovery

    json_output = json.dumps({
        "days": [{
            "day_number": 1, "title": "Tokyo", "city": "Tokyo",
            "morning": {"description": "Morning", "location": "Senso-ji Temple",
                        "why_recommended": "Culture", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 35.0, "lon": 139.0},
            "afternoon": {"description": "Afternoon", "location": "Ueno Park",
                          "why_recommended": "Nature", "duration_estimate": "2h",
                          "cost_estimate": "$0", "reservation_needed": False,
                          "transport_suggestion": "walk", "city": "Tokyo",
                          "lat": 35.0, "lon": 139.0},
            "evening": {"description": "Evening", "location": "Akihabara",
                        "why_recommended": "Entertainment", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 35.0, "lon": 139.0},
            "meals": {"breakfast": "Hotel Breakfast", "lunch": "Ramen Ichiran",
                      "dinner": "Sushi Saito", "breakfast_city": "Tokyo",
                      "lunch_city": "Tokyo", "dinner_city": "Tokyo"},
            "budget_estimate": "medium", "tips": ["Tip"],
        }],
        "model_used": "mock"
    })

    engine._llm.stream = AsyncMock(return_value=_async_gen([json_output]))

    from backend.application.use_cases.state_graph.nodes import generator_node
    with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy:
        async for _ in engine.run(request=base_request):
            pass
        state = spy.call_args_list[-1][0][0]

    assert any("Senso-ji" in line for line in state.daily_poi_context[1])


# ── 6. discovered_pois contains the same structured DiscoveredPOI objects ────

@pytest.mark.asyncio
async def test_discovered_pois_contains_structured_objects(engine, base_request):
    """discovered_pois maps name → DiscoveredPOI (not just strings)."""
    venue = _poi("Senso-ji Temple", "monument", 35.7148, 139.7967,
                 poi_id="overpass:node/12345")
    mock_discovery = AsyncMock(spec=IPOIDiscovery)
    mock_discovery.search = AsyncMock(return_value=[venue])
    mock_discovery.discover_venues = AsyncMock(return_value=[venue])
    engine._poi_discovery = mock_discovery

    json_output = json.dumps({
        "days": [{
            "day_number": 1, "title": "Day", "city": "Tokyo",
            "morning": {"description": "M", "location": "Senso-ji Temple",
                        "why_recommended": "C", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 35.0, "lon": 139.0},
            "afternoon": {"description": "A", "location": "Park X",
                          "why_recommended": "N", "duration_estimate": "2h",
                          "cost_estimate": "$0", "reservation_needed": False,
                          "transport_suggestion": "walk", "city": "Tokyo",
                          "lat": 35.0, "lon": 139.0},
            "evening": {"description": "E", "location": "Bar Y",
                        "why_recommended": "F", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 35.0, "lon": 139.0},
            "meals": {"breakfast": "Hotel 1", "lunch": "Lunch 1", "dinner": "Dinner 1",
                      "breakfast_city": "Tokyo", "lunch_city": "Tokyo", "dinner_city": "Tokyo"},
            "budget_estimate": "medium", "tips": ["T"],
        }],
        "model_used": "mock"
    })
    engine._llm.stream = AsyncMock(return_value=_async_gen([json_output]))

    from backend.application.use_cases.state_graph.nodes import generator_node
    with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy:
        async for _ in engine.run(request=base_request):
            pass
        state = spy.call_args_list[-1][0][0]

    assert "Senso-ji Temple" in state.discovered_pois
    stored = state.discovered_pois["Senso-ji Temple"]
    assert isinstance(stored, DiscoveredPOI)
    assert stored.id == "overpass:node/12345"
    assert stored.provider == "overpass"


# ── 7. Candidate id/provider survive the pipeline ────────────────────────────

@pytest.mark.asyncio
async def test_candidate_id_and_provider_preserved():
    venues = [_poi("Temple A", poi_id="overpass:node/777", provider="overpass")]
    provider = StubProvider([[*venues]])
    service = POISearchService(provider)

    result = await service.find_venues(POISearchQuery(location=_place(), categories=["monument"]))

    assert result[0].id == "overpass:node/777"
    assert result[0].provider == "overpass"


# ── 8. LLM prompt contains [VERIFIED VENUES (POIs)] ─────────────────────────

def test_prompt_contains_verified_venues_block():
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    from backend.domain.models.place import CanonicalPlace

    req = TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "Tokyo": _place()
        },
    )
    poi_context = [" - Tokyo National Museum (museum), Ueno Park, Tokyo"]
    _, user_prompt = prompt_builder.build(
        request=req,
        rag_chunks=[],
        poi_context=poi_context,
    )

    assert "[VERIFIED VENUES (POIs)]" in user_prompt


# ── 9. Prompt instructs LLM not to invent venues or coordinates ──────────────

def test_prompt_instructs_no_venue_invention():
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    from backend.domain.models.place import CanonicalPlace

    req = TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "Tokyo": _place()
        },
    )
    poi_context = [" - Shibuya Crossing (attraction)"]
    _, user_prompt = prompt_builder.build(
        request=req,
        rag_chunks=[],
        poi_context=poi_context,
    )

    assert "Do NOT invent venues" in user_prompt
    assert "Do NOT generate" in user_prompt or "fabricate coordinates" in user_prompt


# ── 10. Empty provider results do not create fake venues ─────────────────────

@pytest.mark.asyncio
async def test_empty_provider_no_fake_venues():
    provider = StubProvider([[], [], [], []])
    service = POISearchService(provider)

    result = await service.find_venues(
        POISearchQuery(location=_place(), categories=["nightclub", "techno"])
    )
    assert result == []
    for item in result:
        assert item.name  # Should never be empty/hallucinated string


# ── 11. Existing POI grounding verifies a generated venue ────────────────────

def test_existing_grounding_still_verifies_venue():
    """Validator sets is_verified=True + real coords for matched DiscoveredPOI."""
    from backend.domain.services.validator import ItineraryValidator
    from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    from backend.domain.models.place import CanonicalPlace

    req = TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "Tokyo": _place()
        },
    )

    museum = _poi("Tokyo National Museum", "museum", lat=35.7186, lon=139.7753,
                  poi_id="overpass:node/42")

    day = Day(
        day_number=1, title="Day 1",
        morning=ActivityBlock(description="Morning", location="Tokyo National Museum",
                              why_recommended="Culture", duration_estimate="2h",
                              cost_estimate="$0", reservation_needed=False,
                              transport_suggestion="walk", city="Tokyo"),
        afternoon=ActivityBlock(description="Afternoon", location="Shinjuku Park",
                                why_recommended="Nature", duration_estimate="2h",
                                cost_estimate="$0", reservation_needed=False,
                                transport_suggestion="walk", city="Tokyo"),
        evening=ActivityBlock(description="Evening", location="Akihabara",
                              why_recommended="Entertainment", duration_estimate="2h",
                              cost_estimate="$0", reservation_needed=False,
                              transport_suggestion="walk", city="Tokyo"),
        meals=MealSuggestion(
            breakfast="Hotel Breakfast", lunch="Ramen Ichiran", dinner="Sushi Saito",
            breakfast_city="Tokyo", lunch_city="Tokyo", dinner_city="Tokyo",
        ),
        budget_estimate="medium", tips=["Tip"],
    )
    itinerary = Itinerary(days=[day], trip_request=req, model_used="mock")

    constraints = registry_of(museum)
    report = ItineraryValidator.validate(itinerary, constraints)

    # The grounding should assign real coords from DiscoveredPOI (not LLM)
    morning = itinerary.days[0].morning
    assert morning.is_verified is True
    assert morning.lat == museum.latitude
    assert morning.lon == museum.longitude


# ── 12. Coordinates come from DiscoveredPOI, never LLM output ───────────────

def test_verified_coordinates_from_discovered_poi_not_llm():
    """Even if LLM provides wrong coords, validator overwrites with POI coords."""
    from backend.domain.services.validator import ItineraryValidator
    from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    from backend.domain.models.place import CanonicalPlace

    req = TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "Tokyo": _place()
        },
    )

    REAL_LAT, REAL_LON = 35.7186, 139.7753
    museum = _poi("Tokyo National Museum", "museum", lat=REAL_LAT, lon=REAL_LON)

    # LLM supplied completely wrong coordinates (0,0)
    day = Day(
        day_number=1, title="Day 1",
        morning=ActivityBlock(description="Morning", location="Tokyo National Museum",
                              why_recommended="C", duration_estimate="2h",
                              cost_estimate="$0", reservation_needed=False,
                              transport_suggestion="walk", city="Tokyo",
                              lat=0.0, lon=0.0),  # LLM hallucinated
        afternoon=ActivityBlock(description="A", location="Park",
                                why_recommended="N", duration_estimate="2h",
                                cost_estimate="$0", reservation_needed=False,
                                transport_suggestion="walk", city="Tokyo"),
        evening=ActivityBlock(description="E", location="Club",
                              why_recommended="E", duration_estimate="2h",
                              cost_estimate="$0", reservation_needed=False,
                              transport_suggestion="walk", city="Tokyo"),
        meals=MealSuggestion(
            breakfast="Hotel Breakfast", lunch="Ramen Ichiran", dinner="Sushi Saito",
            breakfast_city="Tokyo", lunch_city="Tokyo", dinner_city="Tokyo",
        ),
        budget_estimate="medium", tips=["T"],
    )
    itinerary = Itinerary(days=[day], trip_request=req, model_used="mock")

    constraints = registry_of(museum)
    ItineraryValidator.validate(itinerary, constraints)

    # Validator must overwrite LLM coords with real POI coords
    morning = itinerary.days[0].morning
    assert morning.lat == REAL_LAT
    assert morning.lon == REAL_LON


# ── CachedPOIProvider tests ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cached_provider_returns_cached_result_on_second_call(tmp_path):
    venue = replace(_poi("Museum A"), canonical_place=_place("Nara"))
    inner = StubProvider([[venue], []])   # Second call returns nothing (proves cache used)
    cached = CachedPOIProvider(inner, db_path=str(tmp_path / "cache.sqlite"))
    query = POISearchQuery(location=_place("Nara"), categories=["museum"])

    first = await cached.search(query)
    second = await cached.search(query)

    assert first == second == [venue]
    assert len(inner.call_args_history) == 1  # Inner called only once


@pytest.mark.asyncio
async def test_cached_provider_different_queries_not_conflated(tmp_path):
    venue_a = _poi("Museum A")
    venue_b = _poi("Bar B", "bar")
    inner = StubProvider([[venue_a], [venue_b]])
    cached = CachedPOIProvider(inner, db_path=str(tmp_path / "cache.sqlite"))

    q1 = POISearchQuery(location=_place("Nara"), categories=["museum"])
    q2 = POISearchQuery(location=_place("Nara"), categories=["bar"])

    r1 = await cached.search(q1)
    r2 = await cached.search(q2)

    assert r1 == [venue_a]
    assert r2 == [venue_b]


# ── POISearchService expansion respects adapter boundary ────────────────────

@pytest.mark.asyncio
async def test_expansion_stays_in_service_not_adapter():
    """Confirm adapter receives only the narrowed query; expansion logic is in service."""
    seen_queries = []

    class SpyAdapter(IPOIDiscovery):
        async def search(self, query: POISearchQuery) -> list[DiscoveredPOI]:
            seen_queries.append(query)
            return []

    service = POISearchService(SpyAdapter())
    q = POISearchQuery(location=_place(), categories=["club"], intent_keywords=["techno"])
    await service.find_venues(q)

    # Adapter received multiple query variants from service-layer expansion
    assert len(seen_queries) > 1
    # Adapter itself never adds categories or changes radius internally
    # (expansion happens at service layer — each call has progressively relaxed params)
    assert seen_queries[0].intent_keywords == ["techno"]          # step 0: original
    assert seen_queries[1].intent_keywords == []                  # step 1: cleared


# ── Helpers ──────────────────────────────────────────────────────────────────

async def _async_gen(items):
    for item in items:
        yield item


# ── Engine fixtures (reuse from existing conftest pattern) ───────────────────

@pytest.fixture
def base_request():
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    from backend.domain.models.place import CanonicalPlace
    return TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={
            "Tokyo": _place()
        },
    )


@pytest.fixture
def engine():
    from unittest.mock import MagicMock, AsyncMock
    from backend.application.use_cases.state_graph.core import StateGraphEngine
    e = StateGraphEngine.__new__(StateGraphEngine)
    e._llm = MagicMock()
    e._llm.stream = AsyncMock(return_value=_async_gen([]))
    
    mock_ks = MagicMock()
    mock_ks.get_context_for_destination = AsyncMock(return_value=[])
    e._knowledge_service = mock_ks
    
    e._online_adapters = []
    e._poi_discovery = None
    e._place_resolver = None
    e._registry_resolver = None
    e._transport_service = None
    e._route_leg_builder = None
    e._repo = None
    e._trace_repo = None
    e._checkpoint_repo = None
    e._max_repairs = 2
    return e
