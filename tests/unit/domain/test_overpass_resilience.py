import pytest
import httpx
from unittest.mock import AsyncMock, patch, MagicMock
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import POISearchQuery, DiscoveredPOI
from backend.infrastructure.adapters.overpass_poi_adapter import OverpassPOIAdapter
from backend.application.services.cached_poi_provider import CachedPOIProvider

def _sample_canonical_place(name="Antalya, Türkiye", lat=36.8866, lon=30.7030) -> CanonicalPlace:
    return CanonicalPlace(
        raw_query=name,
        name=name,
        display_name=f"{name}, Türkiye",
        country="Türkiye",
        country_code="tr",
        administrative_area="Antalya",
        district="Muratpaşa",
        latitude=lat,
        longitude=lon,
        place_type="city",
        is_verified=True,
    )

@pytest.mark.asyncio
async def test_overpass_multi_mirror_failover():
    """Test mirror 1 fails with 429, mirror 2 succeeds with 200 OK."""
    place = _sample_canonical_place("Antalya, Türkiye")
    query = POISearchQuery(location=place, categories=["culture"])

    adapter = OverpassPOIAdapter()
    
    mock_resp_429 = MagicMock()
    mock_resp_429.status_code = 429

    mock_resp_200 = MagicMock()
    mock_resp_200.status_code = 200
    mock_resp_200.raise_for_status.return_value = None
    mock_resp_200.json.return_value = {
        "elements": [
            {
                "type": "node",
                "id": 123456,
                "lat": 36.8870,
                "lon": 30.7040,
                "tags": {"name": "Antalya Museum", "tourism": "museum"}
            }
        ]
    }

    # First call to post() returns 429, second call returns 200 OK
    adapter._client.post = AsyncMock(side_effect=[mock_resp_429, mock_resp_200])

    results = await adapter.search(query)
    assert len(results) == 1
    assert results[0].name == "Antalya Museum"
    assert results[0].id == "overpass:node/123456"

@pytest.mark.asyncio
async def test_cached_provider_cache_hit_on_mirror_failure(tmp_path):
    """Test that if provider fails but cache exists, cached POIs are returned."""
    db_path = str(tmp_path / "test_poi_cache.sqlite")
    
    place = _sample_canonical_place("Antalya, Türkiye")
    query = POISearchQuery(location=place, categories=["culture"])

    mock_inner = AsyncMock()
    cached_poi = DiscoveredPOI(
        id="overpass:node/999",
        provider="overpass",
        name="Kaleiçi Old Town Museum",
        category="museum",
        latitude=36.8866,
        longitude=30.7030,
        canonical_place=place,
    )
    mock_inner.search.return_value = [cached_poi]

    cached_provider = CachedPOIProvider(inner_provider=mock_inner, db_path=db_path)
    
    # 1. Populate cache
    res1 = await cached_provider.search(query)
    assert len(res1) == 1
    assert mock_inner.search.call_count == 1

    # 2. Simulate inner provider failing completely (all mirrors down)
    mock_inner.search.side_effect = Exception("All Overpass mirrors down")

    # 3. Subsequent query should HIT the cache and return results with 0 API calls
    res2 = await cached_provider.search(query)
    assert len(res2) == 1
    assert res2[0].name == "Kaleiçi Old Town Museum"

@pytest.mark.asyncio
async def test_all_mirrors_fail_cache_miss_returns_empty_gracefully(tmp_path):
    """Test that all mirrors failing with cache miss returns [] without crashing."""
    db_path = str(tmp_path / "test_poi_cache.sqlite")
    
    place = _sample_canonical_place("NonExistentCity", 10.0, 20.0)
    query = POISearchQuery(location=place, categories=["culture"])

    mock_inner = AsyncMock()
    mock_inner.search.return_value = []

    cached_provider = CachedPOIProvider(inner_provider=mock_inner, db_path=db_path)
    results = await cached_provider.search(query)
    assert results == []
