import asyncio
import asyncio
import sqlite3
import pytest
import httpx
from backend.infrastructure.adapters.nominatim_place_resolver import NominatimPlaceResolver

pytestmark = pytest.mark.live

@pytest.fixture
async def resolver(tmp_path):
    db_path = tmp_path / "test_place_resolution.sqlite"
    r = NominatimPlaceResolver(db_path=str(db_path), timeout=2.5)
    yield r
    await r._client.aclose()

@pytest.mark.asyncio
async def test_resolve_istanbul(resolver):
    place = await resolver.resolve("Istanbul")
    assert place.is_verified is True
    assert place.country in ("Türkiye", "Turkey")
    assert place.latitude is not None
    assert place.place_type in ("city", "administrative")

@pytest.mark.asyncio
async def test_resolve_kyoto(resolver):
    place = await resolver.resolve("Kyoto")
    assert place.is_verified is True
    assert place.country == "Japan"

@pytest.mark.asyncio
async def test_resolve_akyaka(resolver):
    place = await resolver.resolve("Akyaka, Muğla")
    assert place.is_verified is True
    assert place.country in ("Türkiye", "Turkey")
    assert place.district == "Ula" or place.administrative_area == "Muğla"

@pytest.mark.asyncio
async def test_unresolved_location(resolver):
    place = await resolver.resolve("SomeFakePlaceThatDoesNotExist12345")
    assert place.is_verified is False
    assert place.country == "Unknown"
    assert place.latitude is None
    assert place.place_type == "unresolved"

@pytest.mark.asyncio
async def test_cached_location(resolver):
    # First call hits API
    place1 = await resolver.resolve("Shinjuku")
    assert place1.is_verified is True
    
    # Second call should hit cache (we can verify by changing DB directly)
    with sqlite3.connect(resolver.db_path) as conn:
        conn.execute("UPDATE place_resolution_cache SET data = replace(data, 'Shinjuku', 'CacheHit')")
    
    place2 = await resolver.resolve("Shinjuku")
    assert "CacheHit" in place2.name or "CacheHit" in place2.display_name

@pytest.mark.asyncio
async def test_timeout_fallback(resolver, monkeypatch):
    async def mock_get(*args, **kwargs):
        raise httpx.TimeoutException("Timeout")
    
    monkeypatch.setattr(resolver._client, "get", mock_get)
    
    place = await resolver.resolve("Osmaniye")
    assert place.is_verified is False
    assert place.country == "Unknown"
    assert place.name == "Osmaniye"
