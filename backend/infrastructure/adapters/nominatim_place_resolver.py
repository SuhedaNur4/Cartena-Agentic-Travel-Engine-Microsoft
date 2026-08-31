import json
import logging
import sqlite3
import urllib.parse
from pathlib import Path
import httpx
from backend.application.ports.place_resolver_port import IPlaceResolver
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.bounding_box import BoundingBox

logger = logging.getLogger(__name__)

KNOWN_DESTINATION_ALIASES = {
    "kas": "Kaş, Antalya, Türkiye",
    "kaş": "Kaş, Antalya, Türkiye",
    "alacati": "Alaçatı, Çeşme, İzmir, Türkiye",
    "alaçatı": "Alaçatı, Çeşme, İzmir, Türkiye",
    "cesme": "Çeşme, İzmir, Türkiye",
    "çeşme": "Çeşme, İzmir, Türkiye",
    "fethiye": "Fethiye, Muğla, Türkiye",
    "bodrum": "Bodrum, Muğla, Türkiye",
    "marmaris": "Marmaris, Muğla, Türkiye",
    "kemer": "Kemer, Antalya, Türkiye",
    "cappadocia": "Göreme, Nevşehir, Türkiye",
    "kapadokya": "Göreme, Nevşehir, Türkiye",
    "pamukkale": "Pamukkale, Denizli, Türkiye",
    "alanya": "Alanya, Antalya, Türkiye",
    "side": "Side, Manavgat, Antalya, Türkiye",
    "didim": "Didim, Aydın, Türkiye",
    "kusadasi": "Kuşadası, Aydın, Türkiye",
    "kuşadası": "Kuşadası, Aydın, Türkiye",
    "datca": "Datça, Muğla, Türkiye",
    "datça": "Datça, Muğla, Türkiye",
    "istanbul": "Istanbul, Türkiye",
    "ıstanbul": "Istanbul, Türkiye",
    "rome": "Rome, Lazio, Italy",
    "roma": "Rome, Lazio, Italy",
    "paris": "Paris, Île-de-France, France",
    "tokyo": "Tokyo, Japan",
    "berlin": "Berlin, Germany",
}

class NominatimPlaceResolver(IPlaceResolver):
    """
    Nominatim-based Place Resolver with SQLite caching and geographic safety.
    """
    def __init__(self, db_path: str = "backend/data/place_resolution_cache.sqlite", timeout: float = 4.0):
        self.db_path = db_path
        self._init_db()
        self._client = httpx.AsyncClient(
            headers={
                "User-Agent": "Cartena/1.0 (contact@cartena.app)",
                "Accept-Language": "en"
            }, 
            timeout=timeout
        )

    def _init_db(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS place_resolution_cache (
                    query_normalized TEXT PRIMARY KEY,
                    data TEXT
                )
                """
            )

    async def _fetch_from_api(self, normalized_query: str, original_query: str) -> CanonicalPlace:
        try:
            # Use canonical alias if available for ambiguous destination names
            search_query = KNOWN_DESTINATION_ALIASES.get(normalized_query, normalized_query)
            url = f"https://nominatim.openstreetmap.org/search?format=json&q={urllib.parse.quote(search_query)}&limit=1&addressdetails=1"
            response = await self._client.get(url)
            response.raise_for_status()
            data = response.json()

            if not data:
                return self._create_fallback(original_query)

            item = data[0]
            lat = float(item["lat"])
            lon = float(item["lon"])
            address = item.get("address", {})

            # Extract fields
            country = address.get("country", "Unknown")
            country_code = address.get("country_code", "")
            
            # Administrative area (State / Region / Province)
            admin_area = address.get("state") or address.get("province") or address.get("region")
            
            # City/Town/Village
            city = address.get("city") or address.get("town") or address.get("village") or address.get("municipality")
            
            # District / Suburb
            district = address.get("suburb") or address.get("city_district") or address.get("borough")
            
            name = item.get("name", city or normalized_query.title())
            display_name = item.get("display_name", f"{name}, {country}")
            place_type = item.get("type", "unknown")
            
            bbox_obj = None
            if "boundingbox" in item:
                from backend.domain.models.bounding_box import BoundingBox
                try:
                    bbox_obj = BoundingBox.from_nominatim(item["boundingbox"])
                except Exception as e:
                    logger.warning(f"Failed to parse boundingbox {item['boundingbox']}: {e}")

            return CanonicalPlace(
                raw_query=original_query,
                name=name,
                display_name=display_name,
                country=country,
                country_code=country_code,
                administrative_area=admin_area,
                district=district,
                latitude=lat,
                longitude=lon,
                place_type=place_type,
                is_verified=True,
                provider="nominatim",
                bbox=bbox_obj
            )

        except Exception as e:
            logger.warning(f"Nominatim API failed for {normalized_query}: {e}")
            return self._create_fallback(original_query)

    def _create_fallback(self, query: str) -> CanonicalPlace:
        return CanonicalPlace(
            raw_query=query,
            name=query.title(),
            display_name=query.title(),
            country="Unknown",
            country_code="",
            administrative_area=None,
            district=None,
            latitude=None,
            longitude=None,
            place_type="unresolved",
            is_verified=False,
            provider="fallback"
        )

    async def resolve(self, query: str) -> CanonicalPlace:
        if not query or not query.strip():
            return self._create_fallback(query or "")

        normalized_query = query.strip().lower()

        # 1. Check cache
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT data FROM place_resolution_cache WHERE query_normalized = ?", (normalized_query,)
            ).fetchone()
            if row:
                data = json.loads(row[0])
                data["raw_query"] = query
                if data.get("bbox") and isinstance(data["bbox"], dict):
                    data["bbox"] = BoundingBox(**data["bbox"])
                return CanonicalPlace(**data)

        # 2. Fetch from API
        result = await self._fetch_from_api(normalized_query, query)

        # 3. Save to cache (cache even fallbacks to avoid spamming the API on bad queries)
        with sqlite3.connect(self.db_path) as conn:
            cache_data = result.__dict__.copy()
            if result.bbox and hasattr(result.bbox, "__dict__"):
                cache_data["bbox"] = result.bbox.__dict__.copy()
            conn.execute(
                "INSERT OR REPLACE INTO place_resolution_cache (query_normalized, data) VALUES (?, ?)",
                (normalized_query, json.dumps(cache_data)),
            )

        return result
