"""
POI Search Service — search expansion and orchestration layer.
The adapter only executes the normalized query; expansion logic lives here.
"""
import logging
from dataclasses import replace
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery
from backend.domain.services.poi_processing import resolve_pois, rank_pois, POI_DEFAULT_TOP_K, POI_CATEGORY_TOP_K

logger = logging.getLogger(__name__)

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
                    cat_final_results = ranked[:POI_CATEGORY_TOP_K]
                    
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
            
        # Merge canonical high-fidelity POIs if available for this destination
        try:
            import json
            from pathlib import Path
            seed_file = Path("backend/data/canonical_pois.json")
            if seed_file.exists():
                import unicodedata
                dest_raw = query.location.name.lower()
                dest_clean = "".join([c for c in unicodedata.normalize("NFKD", dest_raw) if not unicodedata.combining(c)])
                
                canonical_items = []
                for key, items in seed_data.items():
                    if key in dest_raw or key in dest_clean or any(part.strip() == key for part in dest_raw.split(",")):
                        canonical_items.extend(items)
                        break

                existing_names = {p.name.lower() for p in all_final_results}
                for item in canonical_items:
                    if item["name"].lower() not in existing_names:
                        poi = DiscoveredPOI(
                            id=f"canonical:{dest_key}/{item['name'].lower().replace(' ', '_')}",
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
                            business_status="operational"
                        )
                        all_final_results.append(poi)
                        existing_names.add(item["name"].lower())
        except Exception as exc:
            logger.debug("Canonical seed lookup: %s", exc)

        return all_final_results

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
        )
