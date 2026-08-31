import json
import logging
import sqlite3
import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery
from backend.domain.models.place import CanonicalPlace

logger = logging.getLogger(__name__)

class CachedPOIProvider(IPOIDiscovery):
    """
    SQLite-backed cache for POI discovery.
    Persists across restarts. Has TTL expiration.
    """
    
    def __init__(self, inner_provider: IPOIDiscovery, db_path: str = "./data/poi_cache.sqlite", ttl_days: int = 7):
        self.inner = inner_provider
        self.db_path = db_path
        self.ttl_days = ttl_days
        self._init_db()
        
    def _init_db(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path, timeout=15.0) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS poi_cache (
                    cache_key     TEXT PRIMARY KEY,
                    data_json     TEXT NOT NULL,
                    fetched_at    TEXT NOT NULL,
                    destination   TEXT
                )
                """
            )

    def _generate_cache_key(self, query: POISearchQuery) -> str:
        cat_str = ",".join(sorted(query.categories)) if query.categories else ""
        intent_str = ",".join(sorted(query.intent_keywords)) if query.intent_keywords else ""
        lat = round(query.location.latitude, 4) if query.location.latitude else 0.0
        lon = round(query.location.longitude, 4) if query.location.longitude else 0.0
        return f"{lat}_{lon}_{cat_str}_{intent_str}_{query.radius_meters}"

    def _load(self, key: str, query: POISearchQuery) -> list[DiscoveredPOI] | None:
        try:
            with sqlite3.connect(self.db_path, timeout=15.0) as conn:
                row = conn.execute("SELECT data_json, fetched_at FROM poi_cache WHERE cache_key = ?", (key,)).fetchone()
                if not row:
                    return None
                    
                data_json, fetched_at_str = row
                fetched_at = datetime.fromisoformat(fetched_at_str)
                if fetched_at.tzinfo is None:
                    fetched_at = fetched_at.replace(tzinfo=timezone.utc)
                now = datetime.now(timezone.utc)
                
                # Check TTL
                if now - fetched_at > timedelta(days=self.ttl_days):
                    logger.debug(f"Cache EXPIRED for query: {key}")
                    conn.execute("DELETE FROM poi_cache WHERE cache_key = ?", (key,))
                    return None
                    
                raw_list = json.loads(data_json)
                results = []
                for item in raw_list:
                    kwargs = item.copy()
                    kwargs.pop("canonical_place", None)
                    poi = DiscoveredPOI(**kwargs, canonical_place=query.location)
                    results.append(poi)
                return results
        except Exception as e:
            logger.error(f"Error loading POI cache: {e}")
            return None

    def _save(self, key: str, results: list[DiscoveredPOI], destination: str):
        try:
            data_list = []
            for r in results:
                d = r.__dict__.copy()
                d.pop("canonical_place", None)
                data_list.append(d)
                
            data_json = json.dumps(data_list)
            fetched_at = datetime.now(timezone.utc).isoformat()
            
            with sqlite3.connect(self.db_path, timeout=15.0) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO poi_cache (cache_key, data_json, fetched_at, destination) VALUES (?, ?, ?, ?)",
                    (key, data_json, fetched_at, destination)
                )
        except Exception as e:
            logger.error(f"Error saving POI cache: {e}")

    def _load_canonical(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        try:
            import json
            import unicodedata
            from pathlib import Path
            seed_file = Path("backend/data/canonical_pois.json")
            if not seed_file.exists():
                return []
            with open(seed_file, "r", encoding="utf-8") as f:
                seed_data = json.load(f)
            dest_raw = query.location.name.lower()
            dest_clean = "".join([c for c in unicodedata.normalize("NFKD", dest_raw) if not unicodedata.combining(c)])
            canonical_items = []
            for key, items in seed_data.items():
                if key in dest_raw or key in dest_clean or any(part.strip() == key for part in dest_raw.split(",")):
                    canonical_items.extend(items)
                    break
            results = []
            for item in canonical_items:
                poi = DiscoveredPOI(
                    id=f"canonical:{dest_clean}/{item['name'].lower().replace(' ', '_')}",
                    provider="canonical_osm",
                    name=item["name"],
                    category=item.get("category", "attraction"),
                    latitude=float(item["latitude"]),
                    longitude=float(item["longitude"]),
                    address=None,
                    rating=None,
                    review_count=None,
                    price_level=None,
                    opening_hours=None,
                    description=f"Verified canonical entity in {query.location.name}",
                    canonical_place=query.location,
                    city=item.get("city", query.location.name),
                    district=None,
                    country_code=None,
                    business_status="operational",
                )
                results.append(poi)
            return results
        except Exception as exc:
            logger.debug("Failed loading canonical seed: %s", exc)
            return []

    async def search(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        cache_key = self._generate_cache_key(query)
        
        cached = self._load(cache_key, query)
        if cached is not None and len(cached) > 0:
            logger.info(f"POI cache HIT: {cache_key}")
            return cached
            
        # Fast path: check verified canonical catalog first
        canonical = self._load_canonical(query)
        if canonical and len(canonical) >= 5:
            logger.info(f"Canonical catalog HIT for {query.location.name} ({len(canonical)} items)")
            self._save(cache_key, canonical, query.location.name)
            return canonical

        logger.info(f"POI cache MISS: {cache_key}")
        
        try:
            results = await self.inner.search(query)
            if results:
                self._save(cache_key, results, query.location.name)
                return results
            if canonical:
                self._save(cache_key, canonical, query.location.name)
            return canonical or []
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (429, 503, 504):
                logger.warning(f"Overpass rate-limited ({e.response.status_code}). Using canonical seed fallback.")
                return canonical or []
            raise
        except Exception as e:
            logger.warning(f"Provider search failed ({e}). Using canonical seed fallback.")
            return canonical or []
