import pytest
import httpx
from backend.domain.models.place import CanonicalPlace
from backend.infrastructure.adapters.overpass_poi_adapter import OverpassPOIAdapter

@pytest.fixture
async def adapter():
    a = OverpassPOIAdapter(timeout=10.0)
    yield a
    await a._client.aclose()

@pytest.fixture
def kyoto_place():
    return CanonicalPlace(
        raw_query="Kyoto",
        name="Kyoto",
        display_name="Kyoto, Japan",
        country="Japan",
        country_code="jp",
        administrative_area="Kyoto Prefecture",
        district=None,
        latitude=35.0116,
        longitude=135.7681,
        place_type="city",
        is_verified=True,
        provider="test"
    )

@pytest.mark.live
@pytest.mark.asyncio
async def test_discover_venues_kyoto(adapter, kyoto_place):
    # Test for museum and cafe around Kyoto
    venues = await adapter.discover_venues(kyoto_place, ["museum", "cafe"])
    
    assert len(venues) > 0
    
    museums = [v for v in venues if v.category == "museum"]
    cafes = [v for v in venues if v.category == "cafe"]
    
    assert len(museums) > 0 or len(cafes) > 0
    
    # Check that a specific venue has required fields
    venue = venues[0]
    assert venue.name is not None
    assert venue.latitude is not None
    assert venue.longitude is not None
    assert venue.rating is None  # OSM rarely gives ratings, and we hardcoded it to None

@pytest.mark.asyncio
async def test_discover_venues_empty_place(adapter):
    # Place without coordinates
    bad_place = CanonicalPlace(
        raw_query="Nowhere",
        name="Nowhere",
        display_name="Nowhere",
        country="Unknown",
        country_code="",
        administrative_area=None,
        district=None,
        latitude=None,
        longitude=None,
        place_type="unresolved",
        is_verified=False,
        provider="test"
    )
    
    venues = await adapter.discover_venues(bad_place, ["cafe"])
    assert len(venues) == 0

@pytest.mark.asyncio
async def test_timeout_fallback(adapter, kyoto_place, monkeypatch):
    async def mock_post(*args, **kwargs):
        raise httpx.TimeoutException("Timeout from Overpass")
        
    monkeypatch.setattr(adapter._client, "post", mock_post)
    
    venues = await adapter.discover_venues(kyoto_place, ["cafe"])
    assert len(venues) == 0
