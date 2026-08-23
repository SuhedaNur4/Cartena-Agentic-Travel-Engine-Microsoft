import json
import logging
import sqlite3
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)


@dataclass
class GeocodingResult:
    city: str | None
    country: str
    latitude: float
    longitude: float


class GeocodingService:
    """
    Service responsible for converting location strings (e.g. 'Tokyo')
    into coordinates using OpenStreetMap Nominatim with SQLite caching.
    """

    def __init__(self, db_path: str = "backend/data/geocache.sqlite"):
        self.db_path = db_path
        self._init_db()
        self._client = httpx.AsyncClient(
            headers={"User-Agent": "Cartena/1.0 (contact@cartena.app)"}, timeout=5.0
        )

    def _init_db(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS geocache (
                    query TEXT PRIMARY KEY,
                    data TEXT
                )
            """
            )

    async def _fetch_from_api(self, query: str) -> GeocodingResult | None:
        try:
            url = f"https://nominatim.openstreetmap.org/search?format=json&q={urllib.parse.quote(query)}&limit=1&addressdetails=1"
            response = await self._client.get(url)
            response.raise_for_status()
            data = response.json()

            if not data:
                return None

            item = data[0]
            lat = float(item["lat"])
            lon = float(item["lon"])
            address = item.get("address", {})

            city = (
                address.get("city")
                or address.get("town")
                or address.get("village")
                or address.get("state")
            )
            country = address.get("country", "Unknown")

            return GeocodingResult(
                city=city, country=country, latitude=lat, longitude=lon
            )
        except Exception as e:
            logger.warning(f"Nominatim API failed for {query}: {e}")
            return None

    async def search(self, query: str) -> GeocodingResult | None:
        if not query:
            return None

        normalized_query = query.strip().lower()

        # Check cache
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT data FROM geocache WHERE query = ?", (normalized_query,)
            ).fetchone()
            if row:
                data = json.loads(row[0])
                if not data:  # Cached as 'not found'
                    return None
                return GeocodingResult(**data)

        # Fetch from API
        result = await self._fetch_from_api(normalized_query)

        # Save to cache (even if None, to prevent spamming failed queries)
        with sqlite3.connect(self.db_path) as conn:
            val = json.dumps(result.__dict__) if result else "null"
            conn.execute(
                "INSERT OR REPLACE INTO geocache (query, data) VALUES (?, ?)",
                (normalized_query, val),
            )

        return result
