import json
import logging
import sqlite3
import statistics
import urllib.parse
from pathlib import Path
import httpx
from backend.application.ports.place_resolver_port import IPlaceResolver
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.services.city import city_key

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

# What a traveller means by a name that a city shares with its province or country
_SETTLEMENTS = {"city", "town", "village", "municipality"}

_CATALOGUE_PATH = Path(__file__).resolve().parents[2] / "data" / "canonical_pois.json"


def _city_rather_than_area(found: list[dict]) -> dict:
    """
    The first answer, or the city of the same name inside it. The middle of the province of
    Mardin is 14 km from the city; for Van it is 32 km.
    """
    area = found[0]
    if area.get("addresstype", "city") in _SETTLEMENTS or "boundingbox" not in area:
        return area
    south, north, west, east = map(float, area["boundingbox"])
    return next(
        (
            item for item in found[1:]
            if item.get("addresstype") in _SETTLEMENTS and item.get("name") == area.get("name")
            and south <= float(item["lat"]) <= north and west <= float(item["lon"]) <= east
        ),
        area,
    )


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
            url = f"https://nominatim.openstreetmap.org/search?format=json&q={urllib.parse.quote(search_query)}&limit=5&addressdetails=1"
            response = await self._client.get(url)
            response.raise_for_status()
            data = response.json()

            if not data:
                return self._create_fallback(original_query)

            item = _city_rather_than_area(data)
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

    def _from_catalogue(self, query: str) -> CanonicalPlace | None:
        """The middle of a catalogue city's venues, for when the lookup gives no answer."""
        key = city_key(query)
        venues = json.loads(_CATALOGUE_PATH.read_text(encoding="utf-8")).get(key)
        if not venues:
            return None
        name = venues[0]["city"]
        return CanonicalPlace(
            raw_query=query,
            name=name,
            display_name=name,
            country="Unknown",
            country_code="",
            administrative_area=None,
            district=None,
            # The median, so that one far beach does not move the centre
            latitude=statistics.median(v["latitude"] for v in venues),
            longitude=statistics.median(v["longitude"] for v in venues),
            place_type="city",
            is_verified=True,
            provider="catalogue",
        )

    async def resolve(self, query: str) -> CanonicalPlace:
        """
        Finds a place. Only an answer of the service is remembered: a lookup that failed
        is tried again next time, also when an older version stored the failure. So is an
        area that an older version stored without looking for the city in it.
        """
        if not query or not query.strip():
            return self._create_fallback(query or "")

        normalized_query = query.strip().lower()
        unchecked_area = None

        # 1. Check cache
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT data FROM place_resolution_cache WHERE query_normalized = ?", (normalized_query,)
            ).fetchone()
            if row:
                data = json.loads(row[0])
                city_checked = data.pop("city_checked", False)
                if data.get("is_verified"):
                    data["raw_query"] = query
                    if data.get("bbox") and isinstance(data["bbox"], dict):
                        data["bbox"] = BoundingBox(**data["bbox"])
                    known = CanonicalPlace(**data)
                    if city_checked or known.place_type != "administrative":
                        return known
                    unchecked_area = known

        # 2. Fetch from API
        result = await self._fetch_from_api(normalized_query, query)
        if not result.is_verified:
            return unchecked_area or self._from_catalogue(query) or result

        # 3. Save to cache
        with sqlite3.connect(self.db_path) as conn:
            cache_data = {**result.__dict__, "city_checked": True}
            if result.bbox and hasattr(result.bbox, "__dict__"):
                cache_data["bbox"] = result.bbox.__dict__.copy()
            conn.execute(
                "INSERT OR REPLACE INTO place_resolution_cache (query_normalized, data) VALUES (?, ?)",
                (normalized_query, json.dumps(cache_data)),
            )

        return result
