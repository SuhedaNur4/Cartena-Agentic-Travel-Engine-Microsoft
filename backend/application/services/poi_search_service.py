"""
POI Search Service — search expansion and orchestration layer.
The adapter only executes the normalized query; expansion logic lives here.
"""
import logging
import unicodedata
from dataclasses import replace
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.core.exceptions import MapUnavailableError
from backend.domain.models.poi import CANONICAL_PROVIDER, LANDMARK_CATEGORY, DiscoveredPOI, POISearchQuery
from backend.domain.services.grounded_alternative_selector import is_generic_dining
from backend.domain.services.poi_processing import (
    POI_CATEGORY_TOP_K,
    _haversine_km,
    normalize_poi_name,
    rank_pois,
    resolve_pois,
)
from backend.domain.services.poi_normalizer import POINormalizer
from backend.domain.services.poi_registry import POIRegistry

logger = logging.getLogger(__name__)

LANDMARK_RADIUS_METERS = 8000
MAX_LANDMARKS = 40
MIN_NOTABLE_LANDMARKS = 10
# An entry this close to a catalogue place is that place under another name ("Blue Mosque",
# "Sultanahmet Camii"). So are two old buildings or columns on the map: they are seen in one visit.
# Other map entries have to be closer, because in old towns museums and churches stand side by side.
SAME_PLACE_KM = 0.1
SAME_MAP_ENTRY_KM = 0.03
_STRUCTURES = {"historic", "monument", "castle"}


def _is_latin(text: str) -> bool:
    """The prompt asks for Latin script, so other scripts could not be matched back."""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all("LATIN" in unicodedata.name(c, "") for c in letters)


def _is_same_place(poi: DiscoveredPOI, other: DiscoveredPOI) -> bool:
    """True when `other` stands for the same sight. A less known neighbour never does."""
    if other.category in POINormalizer.DINING_CATEGORIES:
        return False
    distance = _haversine_km(poi.latitude, poi.longitude, other.latitude, other.longitude)
    if other.provider == CANONICAL_PROVIDER:
        return distance <= SAME_PLACE_KM
    are_structures = {poi.category, other.category} <= _STRUCTURES
    limit = SAME_PLACE_KM if are_structures else SAME_MAP_ENTRY_KM
    return distance <= limit and other.notability >= poi.notability


class POISearchService:
    """
    Orchestrates POI discovery with search expansion and fallback.

    The provider adapter is kept deliberately thin: it only executes the
    exact query it receives. This service is responsible for deciding
    *what* to query, broadening the search when zero results are returned.
    """

    # Expansion ladder: each step progressively drops specificity
    EXPANSION_LADDER: list[dict] = [
        # Step 0: original query (no changes)
        {},
        # Step 1: drop intent keywords, keep categories
        {"clear_intents": True},
        # Step 2: widen radius ×2
        {"clear_intents": True, "radius_factor": 2},
        # Step 3: widen radius ×3 (last resort)
        {"clear_intents": True, "radius_factor": 3},
    ]

    def __init__(self, provider: IPOIDiscovery):
        self._provider = provider
        self.map_failed = False  # True once a search got no answer, so places may be missing

    async def find_venues(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        """
        Execute a POI search per category, expanding the query progressively if 0 results
        are returned by the provider for that category. LLM never fabricates venues; we return
        an empty list if all expansion steps fail for all categories.
        """
        categories = query.categories or []
        if not categories:
            logger.warning(f"POISearchService: No categories requested for {query.location.name}")
            return []

        all_final_results = []
        
        for category in categories:
            cat_query = replace(query, categories=[category])
            cat_final_results = []
            
            for step_idx, expansion in enumerate(self.EXPANSION_LADDER):
                adapted_query = self._apply_expansion(cat_query, expansion)
                try:
                    results = await self._provider.search(adapted_query)
                except MapUnavailableError:
                    self.map_failed = True
                    break
                except Exception as exc:
                    import httpx
                    import asyncio
                    if isinstance(exc, httpx.HTTPError):
                        status = getattr(exc.response, "status_code", 500) if hasattr(exc, "response") else 500
                        if status == 429 or status >= 500:
                            logger.error("POISearchService: API returned %d, aborting expansion for category '%s'", status, category)
                            # Abort expansion for this category and add backoff before next category
                            await asyncio.sleep(5.0)
                            break
                    logger.warning("POISearchService: search failed for category '%s' at step %d: %s", category, step_idx, exc)
                    # For other errors, abort expansion
                    break
                
                if results:
                    # Apply Phase 7C logic: Dedup, Rank, Top-K (Per Category)
                    deduped = resolve_pois(results)
                    ranked = rank_pois(deduped, adapted_query)
                    # The curated catalog is already small and vetted; Top-K would drop landmarks.
                    curated = [p for p in ranked if p.provider == CANONICAL_PROVIDER]
                    cat_final_results = curated or ranked[:POI_CATEGORY_TOP_K]
                    
                    if step_idx > 0:
                        logger.info(
                            "POISearchService: expanded to step %d for category '%s' in %s — found %d venues, returned top %d",
                            step_idx,
                            category,
                            query.location.name,
                            len(results),
                            len(cat_final_results)
                        )
                    break # Stop expanding for this category

            if cat_final_results:
                all_final_results.extend(cat_final_results)
            else:
                logger.warning(
                    "POISearchService: no venues found for category '%s' in %s",
                    category,
                    query.location.name,
                )

        # The same venue can be returned for several categories.
        return resolve_pois(all_final_results)

    async def find_more_restaurants(
        self, query: POISearchQuery, known: list[DiscoveredPOI]
    ) -> list[DiscoveredPOI]:
        """
        Real restaurants beyond the curated ones, for trips with more meals than the
        catalog covers. Returns [] when the live provider is unreachable.
        """
        live_query = replace(
            query, categories=["restaurant", "cafe"], intent_keywords=[], skip_catalog=True
        )
        try:
            results = await self._provider.search(live_query)
        except Exception as exc:
            self.map_failed = self.map_failed or isinstance(exc, MapUnavailableError)
            logger.warning("Restaurant top-up failed for %s: %s", query.location.name, exc)
            return []

        seen = {normalize_poi_name(p.name) for p in known}
        extra = []
        for poi in rank_pois(resolve_pois(results), live_query):
            name = normalize_poi_name(poi.name)
            if not _is_latin(poi.name) or is_generic_dining(poi.name):
                continue
            # A shared name ("Roscioli" / "Roscioli Caffè") would be ambiguous to match later
            if any(name in other or other in name for other in seen):
                continue
            seen.add(name)
            extra.append(poi)
        return extra

    async def find_landmarks(
        self, query: POISearchQuery, known: list[DiscoveredPOI]
    ) -> list[DiscoveredPOI]:
        """
        The best known sights that are not among the known venues, for trips with more time
        than those fill. Returns [] when the live provider is unreachable.
        """
        live_query = replace(
            query, categories=[LANDMARK_CATEGORY], intent_keywords=[], skip_catalog=True,
            radius_meters=LANDMARK_RADIUS_METERS,
        )
        try:
            results = await self._provider.search(live_query)
        except Exception as exc:
            self.map_failed = self.map_failed or isinstance(exc, MapUnavailableError)
            logger.warning("Landmark search failed for %s: %s", query.location.name, exc)
            return []

        # Obscure entries only where a town has little else
        notable = [p for p in results if p.notability]
        results = notable if len(notable) >= MIN_NOTABLE_LANDMARKS else results
        taken = list(known)
        landmarks: list[DiscoveredPOI] = []
        for poi in sorted(results, key=lambda p: (-p.notability, p.name)):
            if len(landmarks) == MAX_LANDMARKS:
                break
            if not _is_latin(poi.name) or POIRegistry(taken).lookup_by_name(poi.name):
                continue
            if any(_is_same_place(poi, p) for p in taken):
                continue
            taken.append(poi)
            landmarks.append(poi)
        return landmarks

    # ── Private ──────────────────────────────────────────────────────────────

    def _apply_expansion(self, query: POISearchQuery, expansion: dict) -> POISearchQuery:
        """Return a new POISearchQuery with expansion rules applied."""
        intent_keywords = query.intent_keywords
        radius = query.radius_meters

        if expansion.get("clear_intents"):
            intent_keywords = []
        if factor := expansion.get("radius_factor"):
            radius = query.radius_meters * factor

        return POISearchQuery(
            location=query.location,
            categories=query.categories,
            intent_keywords=intent_keywords,
            radius_meters=radius,
            min_rating=query.min_rating,
            visit_date=query.visit_date,
        )
