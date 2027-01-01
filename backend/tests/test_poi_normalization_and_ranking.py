import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery
from backend.domain.models.place import CanonicalPlace
from backend.domain.services.poi_processing import (
    normalize_poi_name,
    resolve_pois,
    rank_pois,
    _haversine_km,
    POI_DEFAULT_TOP_K
)
from backend.application.services.poi_search_service import POISearchService
from backend.application.ports.poi_discovery_port import IPOIDiscovery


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


def _poi(name: str, cat: str = "attraction", lat: float = 35.68, lon: float = 139.69,
         poi_id: str = None, provider: str = None, rating: float = None, review_count: int = None, desc: str = None) -> DiscoveredPOI:
    return DiscoveredPOI(
        name=name,
        category=cat,
        latitude=lat,
        longitude=lon,
        id=poi_id,
        provider=provider,
        address="Test Addr",
        rating=rating,
        review_count=review_count,
        price_level=None,
        opening_hours=None,
        description=desc,
        canonical_place=_place()
    )


# ── 1. NORMALIZATION ────────────────────────────────────────────────────────

def test_normalize_poi_name():
    # Lowercase & punctuation removal
    assert normalize_poi_name("Kinkaku-ji") == "kinkaku ji"
    assert normalize_poi_name("Kinkakuji!") == "kinkakuji"
    assert normalize_poi_name("Kinkaku_ji/Temple") == "kinkaku ji temple"
    
    # Unicode NFD
    assert normalize_poi_name("Café") == "cafe"
    assert normalize_poi_name("Kōkyo") == "kokyo"
    
    # Whitespace
    assert normalize_poi_name("  Too   Many  Spaces  ") == "too many spaces"
    
    # Empty
    assert normalize_poi_name(None) == ""
    assert normalize_poi_name("") == ""


# ── 2. DEDUPLICATION / RESOLUTION ──────────────────────────────────────────

def test_exact_provider_id_deduplication():
    poi1 = _poi("Museum A", poi_id="node/1", provider="overpass", lat=35.0, lon=135.0)
    poi2 = _poi("Museum B", poi_id="node/1", provider="overpass", lat=35.1, lon=135.1) # Same ID -> dup
    poi3 = _poi("Museum C", poi_id="node/2", provider="overpass", lat=35.2, lon=135.2) # Diff ID -> not dup
    
    resolved = resolve_pois([poi1, poi2, poi3])
    
    assert len(resolved) == 2
    assert resolved[0].id == "node/1"
    assert resolved[1].id == "node/2"


def test_same_name_near_coordinate_deduplication():
    # Distance is very close (e.g., identical coords or tiny diff)
    poi1 = _poi("Starbucks", lat=35.000, lon=135.000, provider="p1", poi_id="1")
    poi2 = _poi("starbucks", lat=35.0001, lon=135.0001, provider="p2", poi_id="2") # Very close
    
    resolved = resolve_pois([poi1, poi2])
    
    assert len(resolved) == 1
    assert resolved[0].id == "1"


def test_same_name_far_coordinate_preservation():
    # Distance > 50m
    poi1 = _poi("Starbucks", lat=35.000, lon=135.000, provider="p1", poi_id="1")
    poi2 = _poi("Starbucks", lat=35.010, lon=135.010, provider="p2", poi_id="2") # Far away
    
    resolved = resolve_pois([poi1, poi2])
    
    assert len(resolved) == 2


def test_similar_name_only_preservation():
    # Names differ after normalization
    poi1 = _poi("Starbucks Reserve", lat=35.0, lon=135.0, provider="p1", poi_id="1")
    poi2 = _poi("Starbucks", lat=35.0, lon=135.0, provider="p1", poi_id="2")
    
    resolved = resolve_pois([poi1, poi2])
    assert len(resolved) == 2


def test_coordinate_preservation():
    REAL_LAT, REAL_LON = 35.123, 135.123
    poi1 = _poi("Venue", lat=REAL_LAT, lon=REAL_LON, provider="p1", poi_id="1")
    poi2 = _poi("venue", lat=REAL_LAT+0.0001, lon=REAL_LON, provider="p2", poi_id="2")
    
    resolved = resolve_pois([poi1, poi2])
    assert len(resolved) == 1
    # Ensure exact original coordinate is preserved
    assert resolved[0].latitude == REAL_LAT
    assert resolved[0].longitude == REAL_LON


# ── 3. RANKING ─────────────────────────────────────────────────────────────

def test_category_ranking():
    q = POISearchQuery(location=_place(), categories=["museum"])
    poi1 = _poi("Art Museum", cat="museum")
    poi2 = _poi("Random Park", cat="park")
    
    ranked = rank_pois([poi2, poi1], q)
    assert ranked[0].name == "Art Museum" # Category match gets +40


def test_intent_ranking():
    q = POISearchQuery(location=_place(), categories=["club"], intent_keywords=["techno"])
    poi1 = _poi("Normal Club", cat="club")
    poi2 = _poi("Underground Techno", cat="club", desc="Best techno music")
    
    ranked = rank_pois([poi1, poi2], q)
    assert ranked[0].name == "Underground Techno" # Intent match gets +30


def test_distance_ranking():
    center = _place(lat=35.0, lon=135.0)
    q = POISearchQuery(location=center, categories=["park"], radius_meters=10000)
    
    # 1km away
    poi_near = _poi("Near Park", cat="park", lat=35.01, lon=135.0)
    # 5km away
    poi_far = _poi("Far Park", cat="park", lat=35.05, lon=135.0)
    
    ranked = rank_pois([poi_far, poi_near], q)
    assert ranked[0].name == "Near Park"


def test_missing_metadata_ranking():
    q = POISearchQuery(location=_place(), categories=["restaurant"])
    # All else being equal (distance=0, category match), rating should boost
    poi_with = _poi("Rated Place", cat="restaurant", rating=4.5, review_count=500)
    poi_without = _poi("Unrated Place", cat="restaurant")
    
    ranked = rank_pois([poi_without, poi_with], q)
    assert ranked[0].name == "Rated Place"


def test_deterministic_repeated_ranking():
    q = POISearchQuery(location=_place(), categories=["restaurant"])
    # Exactly same features to test tie-breaking (should break by name then id)
    poi1 = _poi("B Restaurant", cat="restaurant", poi_id="2")
    poi2 = _poi("A Restaurant", cat="restaurant", poi_id="1")
    
    run1 = rank_pois([poi1, poi2], q)
    run2 = rank_pois([poi2, poi1], q)
    
    assert run1[0].name == run2[0].name
    assert run1[0].name == "A Restaurant"  # A < B alphabetically


# ── 4. PIPELINE / POISearchService ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_poi_search_service_pipeline():
    # Create raw results with duplicates and poor ranking
    poi_good = _poi("Great Museum", cat="museum", rating=4.8, review_count=1000, poi_id="1")
    poi_good_dup = _poi("great museum", cat="museum", rating=4.0, poi_id="2") # near
    poi_bad = _poi("Bad Park", cat="park", poi_id="3")
    
    raw_results = [poi_bad, poi_good, poi_good_dup]
    
    # Pad out to test Top-K (top K = 10)
    for i in range(15):
        raw_results.append(_poi(f"Filler {i}", cat="museum", poi_id=f"f{i}"))
        
    class DummyProvider(IPOIDiscovery):
        async def search(self, q): return raw_results
    
    service = POISearchService(DummyProvider())
    q = POISearchQuery(location=_place(), categories=["museum"])
    
    final = await service.find_venues(q)
    
    # Should be limited to POI_CATEGORY_TOP_K per category
    assert len(final) == 5 # POI_CATEGORY_TOP_K is 5
    
    # "Great Museum" should be #1 (category match + high rating/reviews)
    assert final[0].name == "Great Museum"
    
    # The duplicate should be removed
    names = [p.name for p in final]
    assert "great museum" not in names


@pytest.mark.asyncio
async def test_empty_results_handling():
    class EmptyProvider(IPOIDiscovery):
        async def search(self, q): return []
        
    service = POISearchService(EmptyProvider())
    q = POISearchQuery(location=_place(), categories=["museum"])
    
    final = await service.find_venues(q)
    assert final == []


# ── 5. FULL PIPELINE INTEGRATION WITH PLANNER ──────────────────────────────

@pytest.fixture
def engine_for_pipeline():
    from unittest.mock import MagicMock, AsyncMock
    from backend.application.use_cases.state_graph.core import StateGraphEngine
    
    async def _async_gen(items):
        for item in items: yield item
        
    e = StateGraphEngine.__new__(StateGraphEngine)
    e._llm = MagicMock()
    # Provide fake LLM response
    import json
    json_output = json.dumps({
        "days": [{
            "day_number": 1, "title": "Day", "city": "Tokyo",
            "morning": {"description": "M", "location": "Great Museum",
                        "why_recommended": "C", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 0.0, "lon": 0.0}, # Hallucinated coords
            "afternoon": {"description": "A", "location": "Filler 0",
                          "why_recommended": "N", "duration_estimate": "2h",
                          "cost_estimate": "$0", "reservation_needed": False,
                          "transport_suggestion": "walk", "city": "Tokyo",
                          "lat": 0.0, "lon": 0.0},
            "evening": {"description": "E", "location": "Random Place",
                        "why_recommended": "F", "duration_estimate": "2h",
                        "cost_estimate": "$0", "reservation_needed": False,
                        "transport_suggestion": "walk", "city": "Tokyo",
                        "lat": 0.0, "lon": 0.0},
            "meals": {"breakfast": "B", "lunch": "L", "dinner": "D",
                      "breakfast_city": "Tokyo", "lunch_city": "Tokyo", "dinner_city": "Tokyo"},
            "budget_estimate": "medium", "tips": ["T"],
        }],
        "model_used": "mock"
    })
    e._llm.stream = MagicMock(return_value=_async_gen([json_output]))
    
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


@pytest.mark.asyncio
async def test_full_pipeline_poi_preservation(engine_for_pipeline):
    """
    Test that the exact POI coords are passed down through StateGraph 
    and overwrite the LLM's hallucinated coordinates during validation.
    """
    from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
    
    base_request = TripRequest(
        destinations=["Tokyo"],
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE],
        resolved_destinations={"Tokyo": _place()}
    )
    
    # 1. Provide raw results that will be normalized, ranked, and deduplicated
    REAL_LAT, REAL_LON = 35.711, 139.722  # inside the city radius
    poi_raw = _poi("Great Museum", cat="museum", lat=REAL_LAT, lon=REAL_LON, poi_id="1")
    poi_dup = _poi("great museum", cat="museum", lat=REAL_LAT, lon=REAL_LON, poi_id="2")
    
    class MockDiscoveryAdapter(IPOIDiscovery):
        async def search(self, q): return [poi_dup, poi_raw] # Dup first, but rank/dedup logic will keep the first one
        
    engine_for_pipeline._poi_discovery = MockDiscoveryAdapter()
    
    from backend.application.use_cases.state_graph.nodes import generator_node
    
    with patch('backend.application.use_cases.state_graph.core.generator_node', wraps=generator_node) as spy:
        async for _ in engine_for_pipeline.run(request=base_request):
            pass
        
        state = spy.call_args_list[-1][0][0]
    
    # 2. Check that state holds the `discovered_pois` map with the exact POIs
    discovered_pois = getattr(state, "discovered_pois", {})
    assert "Great Museum" in discovered_pois or "great museum" in discovered_pois
    
    # 3. Validation phase happens right after generation.
    # Check if the itinerary got real coordinates (overwriting the 0.0, 0.0 LLM coords)
    validated_itinerary = getattr(state, "itinerary", None)
    assert validated_itinerary is not None
    
    morning = validated_itinerary.days[0].morning
    # LLM hallucinated 0.0, 0.0, but validator overwrote with the real coordinates
    assert morning.lat == REAL_LAT
    assert morning.lon == REAL_LON
    assert morning.is_verified is True
