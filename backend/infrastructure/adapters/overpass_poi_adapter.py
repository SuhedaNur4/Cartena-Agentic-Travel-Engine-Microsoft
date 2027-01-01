import asyncio
import logging
import re
import time
from typing import Any

import httpx
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import LANDMARK_CATEGORY, DiscoveredPOI, POISearchQuery
from backend.core.exceptions import MapUnavailableError
from backend.domain.services.poi_processing import _haversine_km
from backend.infrastructure.observability.metrics import ProviderHealthMetric, get_metrics_collector

logger = logging.getLogger(__name__)

EXCLUDED_BRANDS = {
    "mcdonald's",
    "mcdonalds",
    "burger king",
    "kfc",
    "domino's",
    "dominos",
    "pizza hut",
    "subway",
    "starbucks",
    "simit sarayı",
    "simit sarayi",
    "popeyes",
    "tavuk dünyası",
    "little caesars",
}

# Entries that carry a sight's tags but are not open to visitors
_NOT_VISITABLE = {"embassy", "school", "hospital", "townhall", "police", "courthouse"}

_CLOSED_ACCESS = {"private", "no"}
_CASTLES = {"castle", "palace", "fort"}
_WORSHIP = {"church", "cathedral", "chapel", "monastery", "mosque", "temple", "synagogue", "shrine"}
# Larger "castles" are walled towns with sights of their own
_MAX_CASTLE_KM = 3.0
_LANGUAGE = re.compile(r"name:([a-z]{2,3})(?:-\w+)*")


def _notability(tags: dict) -> int:
    """
    Famous places have their name in many languages. Two scripts of one language count once,
    and "name:etymology" or "name:start_date" is no language.
    """
    return len({m.group(1) for m in map(_LANGUAGE.fullmatch, tags) if m})


def _position(element: dict) -> tuple[float | None, float | None]:
    if bounds := element.get("bounds"):
        return (bounds["minlat"] + bounds["maxlat"]) / 2, (bounds["minlon"] + bounds["maxlon"]) / 2
    center = element.get("center", {})
    return element.get("lat") or center.get("lat"), element.get("lon") or center.get("lon")


def _is_castle_part(poi: DiscoveredPOI, tags: dict) -> bool:
    if tags.get("amenity") == "place_of_worship" or _WORSHIP & {tags.get("historic"), tags.get("building")}:
        return False
    return poi.category in ("castle", "historic", "monument")


def _one_per_castle(entries: list[tuple[DiscoveredPOI, dict]]) -> list[DiscoveredPOI]:
    """
    The halls, gates and ruins on the grounds of a castle are one sight, so only the best known
    of them stays. Museums, parks and churches there are visits of their own. Entries that are
    closed to the public are left out, but their grounds still count.
    """
    def size_km(element: dict) -> float:
        b = element["bounds"]
        return _haversine_km(b["minlat"], b["minlon"], b["maxlat"], b["maxlon"])

    is_open = [e["tags"].get("access") not in _CLOSED_ACCESS for _, e in entries]
    castles = [e for _, e in entries if "bounds" in e and e["tags"].get("historic") in _CASTLES]
    for castle in sorted(castles, key=size_km, reverse=True):
        if size_km(castle) > _MAX_CASTLE_KM:
            continue
        b = castle["bounds"]
        parts = [
            i for i, (poi, element) in enumerate(entries)
            if is_open[i] and (element is castle or _is_castle_part(poi, element["tags"]))
            and b["minlat"] <= poi.latitude <= b["maxlat"] and b["minlon"] <= poi.longitude <= b["maxlon"]
        ]
        for i in sorted(parts, key=lambda i: -entries[i][0].notability)[1:]:
            is_open[i] = False
    return [poi for (poi, _), stays in zip(entries, is_open) if stays]


def _landmark_category(tags: dict) -> str:
    """The catalogue's word for the kind of place."""
    tourism, historic = tags.get("tourism"), tags.get("historic")
    if tourism in ("museum", "gallery", "viewpoint"):
        return tourism
    if historic in ("castle", "palace", "fort"):
        return "castle"
    if tags.get("amenity") == "place_of_worship":
        return "historic"
    if tags.get("leisure") in ("park", "garden"):
        return "park"
    if tags.get("natural") == "beach":
        return "beach"
    if historic in ("monument", "city_gate"):
        return "monument"
    if historic:
        return "historic"
    return "attraction"


class _ServerBusy(Exception):
    """A server answered, but not with a result."""

    def __init__(self, status: int):
        super().__init__(f"status {status}")
        self.status = status


class OverpassPOIAdapter(IPOIDiscovery):
    """
    Overpass API (OpenStreetMap) implementation for POI Discovery.
    Free, no API key required, with strict grounding filters against generic busts and fast food.
    """
    
    # Map generic Cartena categories to OSM key-value pairs (filtered for visitable POIs across nodes & ways)
    CATEGORY_MAPPING = {
        "culture": [
            'node["tourism"="museum"]',
            'way["tourism"="museum"]',
            'node["tourism"="gallery"]',
            'way["tourism"="gallery"]',
            'node["historic"="castle"]',
            'way["historic"="castle"]',
            'node["tourism"="attraction"]',
            'way["tourism"="attraction"]',
        ],
        "history": [
            'node["historic"="castle"]',
            'way["historic"="castle"]',
            'node["historic"="monument"]',
            'way["historic"="monument"]',
            'node["historic"="ruins"]',
            'node["tourism"="museum"]',
            'way["tourism"="museum"]',
        ],
        "architecture": [
            'node["historic"="castle"]',
            'way["historic"="castle"]',
            'node["historic"="building"]',
            'way["historic"="building"]',
            'node["tourism"="viewpoint"]',
            'node["tourism"="attraction"]',
            'way["tourism"="attraction"]',
        ],
        "art": [
            'node["tourism"="museum"]',
            'way["tourism"="museum"]',
            'node["tourism"="gallery"]',
            'way["tourism"="gallery"]',
            'node["amenity"="arts_centre"]',
        ],
        "food": [
            'node["amenity"="restaurant"]',
            'node["amenity"="cafe"]',
        ],
        "nature": [
            'node["leisure"="park"]',
            'way["leisure"="park"]',
            'node["leisure"="garden"]',
            'way["leisure"="garden"]',
            'node["natural"="beach"]',
            'node["natural"="peak"]',
        ],
        "relaxation": [
            'node["leisure"="spa"]',
            'node["amenity"="public_bath"]',
            'node["natural"="beach"]',
            'node["leisure"="garden"]',
            'way["leisure"="garden"]',
        ],
        "adventure": [
            'node["leisure"="marina"]',
            'node["tourism"="theme_park"]',
            'node["tourism"="viewpoint"]',
        ],
        "nightlife": [
            'node["amenity"="nightclub"]',
            'node["amenity"="bar"]',
            'node["amenity"="pub"]',
        ],
        "shopping": [
            'node["shop"="department_store"]',
            'node["amenity"="marketplace"]',
        ],
        # Specific subcategories
        "cafe": ['node["amenity"="cafe"]'],
        "restaurant": ['node["amenity"="restaurant"]'],
        "museum": ['node["tourism"="museum"]', 'way["tourism"="museum"]'],
        "park": ['node["leisure"="park"]', 'way["leisure"="park"]'],
        "garden": ['node["leisure"="garden"]', 'way["leisure"="garden"]'],
        "club": ['node["amenity"="nightclub"]'],
        "bar": ['node["amenity"="bar"]', 'node["amenity"="pub"]'],
        "monument": ['node["historic"="castle"]', 'way["historic"="castle"]', 'node["historic"="monument"]'],
        "historical": ['node["historic"="castle"]', 'way["historic"="castle"]', 'node["historic"="monument"]'],
        "attraction": ['node["tourism"="attraction"]', 'way["tourism"="attraction"]'],
        "spa": ['node["leisure"="spa"]', 'node["amenity"="public_bath"]'],
        # Only what has a Wikidata entry: the first 50 museums of a big city are mostly unknown ones
        LANDMARK_CATEGORY: [
            'nwr["tourism"~"^(attraction|museum|gallery|viewpoint)$"]["wikidata"]',
            'nwr["historic"~"^(castle|palace|fort|monument|monastery|church|city_gate|archaeological_site|ruins)$"]["wikidata"]',
            'nwr["leisure"~"^(park|garden)$"]["wikidata"]',
            'nwr["natural"="beach"]["wikidata"]',
        ],
    }
    # The search reads all of them to find the best known ones, so it takes longer
    LANDMARK_LIMIT = 500
    LANDMARK_TIMEOUT = 30.0

    ENDPOINTS = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]

    # A server that failed is asked last for a while. When all failed, searches fail at once meanwhile.
    REST_SECONDS = 60.0
    CONNECT_SECONDS = 5.0
    # Servers that were only busy or slow are asked a second time, unless the search took this long
    PAUSE_SECONDS = 2.0
    PATIENT_SECONDS = 30.0
    GIVE_UP_SECONDS = 60.0

    _failed_at: dict[str, float] = {}
    _last_working: str | None = None

    def __init__(self, endpoint: str | None = None, timeout: float = 8.0):
        self.endpoints = [endpoint] if endpoint else self.ENDPOINTS
        self.endpoint = self.endpoints[0]
        self.timeout = timeout
        self._client = httpx.AsyncClient(
            headers={"User-Agent": "Cartena/1.0 (contact@cartena.app)"}, 
            timeout=timeout
        )

    def _build_query(self, lat: float, lon: float, categories: list[str], radius_meters: int = 5000) -> str:
        """
        Builds an Overpass QL query to search for categories within a radius.
        """
        tags_to_query = []
        for cat in categories:
            normalized = cat.lower()
            tags = self.CATEGORY_MAPPING.get(normalized)
            if tags:
                tags_to_query.extend(tags)
        
        # If categories are unknown or not mapped, we do NOT use a generic fallback.
        if not tags_to_query:
            logger.warning(f"No mapped OSM tags for categories: {categories}. Returning empty query.")
            return ""

        statements = []
        for tag in tags_to_query:
            statements.append(f"  {tag}(around:{radius_meters},{lat},{lon});")
            
        statements_str = "\n".join(statements)
        is_landmarks = LANDMARK_CATEGORY in categories

        return f"""
        [out:json][timeout:{25 if is_landmarks else 12}];
        (
        {statements_str}
        );
        out {f"bb {self.LANDMARK_LIMIT}" if is_landmarks else "center 50"};
        """

    async def search(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        place = query.location
        if place.latitude is None or place.longitude is None:
            logger.warning(f"Cannot discover POIs for {place.name}: missing coordinates")
            return []
            
        categories_to_search = query.categories or []
        overpass_query = self._build_query(place.latitude, place.longitude, categories_to_search, radius_meters=query.radius_meters)
        
        if not overpass_query:
            return []
        
        # Build reverse mapping for tags
        tag_to_category = {}
        for cat in categories_to_search:
            normalized = cat.lower()
            tags = self.CATEGORY_MAPPING.get(normalized, [])
            for tag in tags:
                clean_tag = tag.replace('nwr["', '').replace('node["', '').replace('"]', '').replace('"="', '=')
                tag_to_category[clean_tag] = normalized

        seconds = self.LANDMARK_TIMEOUT if LANDMARK_CATEGORY in categories_to_search else self.timeout
        elements = await self._ask_servers(overpass_query, place.name, seconds)
        entries = []
        
        for el in elements:
            el_type = el.get("type")
            if el_type not in ("node", "way", "relation"):
                continue
                
            tags = el.get("tags", {})
            name = (
                tags.get("name:en")
                or tags.get("int_name")
                or tags.get("name:latin")
                or tags.get("alt_name:en")
                or tags.get("name:roman")
                or tags.get("name")
            )
            
            if not name or len(name.strip()) < 2:
                continue

            lat, lon = _position(el)
            if lat is None or lon is None:
                continue

            # Grounding filter: Exclude memorials, statues of people, busts, and plaques
            if tags.get("artwork_type") in ("statue", "bust", "plaque") or tags.get("memorial:type") in ("bust", "plaque", "stone", "tombstone"):
                continue
            if tags.get("historic") in ("memorial", "tomb", "wayside_cross", "wayside_shrine"):
                continue

            if tags.get("amenity") in _NOT_VISITABLE or "diplomatic" in tags or "embassy" in name.lower():
                continue

            # Grounding filter: Exclude fast food chains
            name_lower = name.lower()
            if any(brand in name_lower for brand in EXCLUDED_BRANDS):
                continue
                
            # Determine category from tags deterministically
            cat = "venue"
            for k, v in tags.items():
                tag_str = f"{k}={v}"
                if tag_str in tag_to_category:
                    cat = tag_to_category[tag_str]
                    break
                if k in tag_to_category:
                    cat = tag_to_category[k]
                    break
            
            if cat == "venue" and categories_to_search:
                cat = categories_to_search[0]
            if cat == LANDMARK_CATEGORY:
                cat = _landmark_category(tags)

            # Parse administrative tags
            addr_city = tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village")
            addr_district = tags.get("addr:suburb") or tags.get("addr:district")
            addr_country = tags.get("addr:country")
            
            poi = DiscoveredPOI(
                id=f"overpass:{el_type}/{el['id']}",
                provider="overpass",
                name=name,
                category=cat,
                latitude=float(lat),
                longitude=float(lon),
                address=tags.get("addr:street"),
                rating=None,
                review_count=None,
                price_level=None,
                opening_hours=None,
                description=tags.get("description") or tags.get("wikipedia"),
                canonical_place=place,
                city=addr_city,
                district=addr_district,
                country_code=addr_country,
                business_status="operational",
                notability=_notability(tags),
            )
            entries.append((poi, el))
            
        return _one_per_castle(entries)

    async def _ask_servers(self, overpass_query: str, destination: str, seconds: float) -> list[dict[str, Any]]:
        """
        Asks one server after another until one answers, beginning with the last one that did.
        Raises MapUnavailableError when none of them does.
        """
        start = time.monotonic()
        resting = {ep for ep, failed_at in self._failed_at.items() if start - failed_at < self.REST_SECONDS}
        waiting = sorted(self.endpoints, key=lambda ep: (ep in resting, ep != self._last_working))
        if resting.issuperset(self.endpoints):
            waiting = []
        for is_second_round, patience in enumerate((seconds, max(seconds, self.PATIENT_SECONDS))):
            if is_second_round:
                await asyncio.sleep(self.PAUSE_SECONDS)
            busy = []
            for ep in waiting:
                try:
                    elements = await self._ask(ep, overpass_query, patience)
                except (httpx.HTTPError, _ServerBusy, ValueError) as exc:
                    self._failed_at[ep] = time.monotonic()
                    self._report_failure(ep, destination, exc)
                    if isinstance(exc, (_ServerBusy, httpx.ReadTimeout)):
                        busy.append(ep)
                    continue
                self._failed_at.pop(ep, None)
                OverpassPOIAdapter._last_working = ep
                get_metrics_collector().record_provider_event(ProviderHealthMetric(
                    provider="overpass", status="ONLINE",
                    details={"active_mirror": ep, "destination": destination, "elements_found": len(elements)},
                ))
                return elements
            waiting = busy
            if not waiting or time.monotonic() - start > self.GIVE_UP_SECONDS:
                break

        logger.error("[POI_PROVIDER_EXHAUSTED] provider=overpass destination='%s'", destination)
        get_metrics_collector().record_provider_event(ProviderHealthMetric(
            provider="overpass", status="DEGRADED", error="no server answered", details={"destination": destination},
        ))
        raise MapUnavailableError("The map service did not answer.")

    async def _ask(self, endpoint: str, overpass_query: str, seconds: float) -> list[dict[str, Any]]:
        response = await self._client.post(
            endpoint, data=overpass_query, timeout=httpx.Timeout(seconds, connect=self.CONNECT_SECONDS)
        )
        if response.status_code == 429 or response.status_code >= 500:
            raise _ServerBusy(response.status_code)
        response.raise_for_status()
        data = response.json()
        elements = data.get("elements", [])
        # A search that ran out of time or memory is answered with status 200 and a remark
        if not elements and "error" in str(data.get("remark", "")).lower():
            raise _ServerBusy(response.status_code)
        return elements

    @staticmethod
    def _report_failure(endpoint: str, destination: str, exc: Exception) -> None:
        logger.warning(
            "[POI_PROVIDER] provider=overpass mirror=%s destination='%s' error=%r", endpoint, destination, exc
        )
        get_metrics_collector().record_fallback(
            "overpass",
            reason=f"mirror_http_{exc.status}" if isinstance(exc, _ServerBusy) else "mirror_exception",
            details={"mirror": endpoint, "destination": destination, "error": repr(exc)},
        )
