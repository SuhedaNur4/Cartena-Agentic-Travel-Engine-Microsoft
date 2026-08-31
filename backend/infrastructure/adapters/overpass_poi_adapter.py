import logging
import httpx
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery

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
    }

    ENDPOINTS = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    ]

    # Cache dead/failed endpoints for 60 seconds to avoid repeating slow timeouts
    _dead_endpoints: dict[str, float] = {}

    def __init__(self, endpoint: str | None = None, timeout: float = 8.0):
        self.endpoints = [endpoint] if endpoint else self.ENDPOINTS
        self.endpoint = self.endpoints[0]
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
        
        return f"""
        [out:json][timeout:12];
        (
        {statements_str}
        );
        out center 50;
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

        import asyncio
        import time
        now = time.time()
        
        # Filter out endpoints that failed within the last 60 seconds
        active_endpoints = [
            ep for ep in self.endpoints
            if ep not in self._dead_endpoints or (now - self._dead_endpoints[ep]) > 60
        ]
        if not active_endpoints:
            # If all are marked dead, reset and try the primary
            self._dead_endpoints.clear()
            active_endpoints = self.endpoints[:2]
        
        # Try at most 2 active endpoints per query to avoid stalling
        active_endpoints = active_endpoints[:2]
        last_error = None
        
        for ep_idx, ep in enumerate(active_endpoints):
            try:
                response = await self._client.post(ep, data=overpass_query)
                if response.status_code == 429 or response.status_code >= 500:
                    self._dead_endpoints[ep] = time.time()
                    next_ep = active_endpoints[ep_idx + 1] if ep_idx + 1 < len(active_endpoints) else "none"
                    logger.warning(
                        "[POI_PROVIDER] provider=overpass mirror=%s destination='%s' status=%d fallback_mirror=%s",
                        ep, place.name, response.status_code, next_ep
                    )
                    from backend.infrastructure.observability.metrics import get_metrics_collector
                    get_metrics_collector().record_fallback(
                        "overpass",
                        reason=f"mirror_http_{response.status_code}",
                        details={"mirror": ep, "destination": place.name, "fallback_mirror": next_ep},
                    )
                    continue
                response.raise_for_status()
                data = response.json()
                
                elements = data.get("elements", [])
                pois = []
                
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

                    lat = el.get("lat") or el.get("center", {}).get("lat")
                    lon = el.get("lon") or el.get("center", {}).get("lon")
                    if lat is None or lon is None:
                        continue

                    # Grounding filter: Exclude memorials, statues of people, busts, and plaques
                    if tags.get("artwork_type") in ("statue", "bust", "plaque") or tags.get("memorial:type") in ("bust", "plaque", "stone", "tombstone"):
                        continue
                    if tags.get("historic") in ("memorial", "tomb", "wayside_cross", "wayside_shrine"):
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
                        business_status="operational"
                    )
                    pois.append(poi)
                    
                from backend.infrastructure.observability.metrics import get_metrics_collector, ProviderHealthMetric
                get_metrics_collector().record_provider_event(
                    ProviderHealthMetric(
                        provider="overpass",
                        status="ONLINE",
                        details={"active_mirror": ep, "destination": place.name, "pois_found": len(pois)},
                    )
                )
                return pois
                
            except Exception as e:
                self._dead_endpoints[ep] = time.time()
                next_ep = active_endpoints[ep_idx + 1] if ep_idx + 1 < len(active_endpoints) else "none"
                logger.warning(
                    "[POI_PROVIDER] provider=overpass mirror=%s destination='%s' error='%s' fallback_mirror=%s",
                    ep, place.name, str(e), next_ep
                )
                from backend.infrastructure.observability.metrics import get_metrics_collector
                get_metrics_collector().record_fallback(
                    "overpass",
                    reason="mirror_exception",
                    details={"mirror": ep, "destination": place.name, "error": str(e), "fallback_mirror": next_ep},
                )
                last_error = e
                continue
                
        logger.error("[POI_PROVIDER_EXHAUSTED] provider=overpass destination='%s' error='%s'", place.name, last_error)
        from backend.infrastructure.observability.metrics import get_metrics_collector, ProviderHealthMetric
        get_metrics_collector().record_provider_event(
            ProviderHealthMetric(
                provider="overpass",
                status="DEGRADED",
                error=str(last_error),
                details={"destination": place.name},
            )
        )
        return []
