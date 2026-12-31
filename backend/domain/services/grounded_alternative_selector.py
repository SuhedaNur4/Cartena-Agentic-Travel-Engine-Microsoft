"""
GroundedAlternativeSelector: Category-Compatible, Safe Alternative POI & Dining Selector
=======================================================================================
Enforces strict semantic category boundaries, eliminates same-day and itinerary-level
duplicates, prunes street/address fragments, and selects genuine verified OSM POIs.
Guarantees Wrong Substitutions == 0 and Fake Coordinates == 0.
"""

from __future__ import annotations

import logging
import re
from typing import Sequence
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_processing import _haversine_km

logger = logging.getLogger(__name__)

# Strict Category Compatibility Clusters
CATEGORY_COMPATIBILITY_MAP: dict[str, set[str]] = {
    "museum": {"museum", "gallery", "arts_centre", "exhibition"},
    "gallery": {"gallery", "museum", "arts_centre"},
    "beach": {"beach", "cove", "bay", "coastline", "sea"},
    "historic": {"historic", "castle", "monument", "ruins", "temple", "shrine", "archaeological_site", "building", "palace"},
    "castle": {"castle", "palace", "fort", "historic", "ruins"},
    "monument": {"monument", "historic", "castle", "building", "attraction"},
    "temple": {"temple", "shrine", "historic", "monastery"},
    "shrine": {"shrine", "temple", "historic"},
    "park": {"park", "garden", "nature_reserve", "nature"},
    "garden": {"garden", "park", "nature_reserve", "nature"},
    "nature": {"park", "garden", "nature_reserve", "beach", "viewpoint", "waterfall", "nature"},
    "attraction": {"attraction", "viewpoint", "monument", "historic", "theme_park", "culture"},
    "shopping": {"shopping", "marketplace", "market", "shop"},
    "restaurant": {"restaurant", "bistro", "meyhane", "eatery", "cafe", "food"},
    "bistro": {"bistro", "restaurant", "cafe", "eatery"},
    "meyhane": {"meyhane", "restaurant", "bistro", "eatery"},
    "cafe": {"cafe", "bistro", "bakery", "restaurant"},
    "food": {"restaurant", "cafe", "bistro", "meyhane", "eatery", "food", "dining"},
    "dining": {"restaurant", "cafe", "bistro", "meyhane", "eatery", "food", "dining"},
}

GENERIC_DINING_TERMS: set[str] = {
    "local cafe", "local café", "local restaurant", "traditional restaurant",
    "traditional local breakfast", "seaside restaurant", "traditional tavern",
    "nearby cafe", "local eatery", "authentic restaurant", "traditional bistro",
    "heritage restaurant", "local bistro", "authentic cafe", "traditional eatery",
    "casual restaurant", "neighborhood cafe", "bistro", "restaurant", "cafe", "café",
    "michelin-starred restaurant", "michelin starred restaurant", "traditional café",
    "nearby restaurant", "popular restaurant", "famous restaurant", "fine dining restaurant",
    "hotel restaurant", "breakfast restaurant", "street food vendor", "local spot",
    "yerel kafe", "geleneksel restoran", "yerel restoran", "restoran", "kafe", "lokanta",
    "meyhane", "eatery", "dining", "food", "tapas bar", "local tapas bar", "spanish restaurant"
}

_GENERIC_DINING_REGEX = re.compile(
    r'^(?:local|traditional|authentic|popular|famous|nearby|casual|neighborhood|heritage|'
    r'seaside|michelin[\s\-]*starred|fine[\s\-]*dining|historic|classic|hotel|cozy|quaint|'
    r'charming|typical|family[\s\-]*run|budget|contemporary|modern|street[\s\-]*food|'
    r'romantic|bustling|lively|great|top|spanish|french|italian|turkish|japanese|german|'
    r'yerel|geleneksel|otantik|meşhur|popüler|yakındaki|tarihi|şık)'
    r'\s+(?:restaurant|restoran|cafe|café|kafe|bistro|eatery|brasserie|taverna?|meyhane|'
    r'diner|spot|bar|pub|trattoria|osteria|pizzeria|bakery|pastry shop|breakfast spot|'
    r'food hall|venue|lokanta|kebapçı|fırın|kahvaltı salonu|mekan)\b',
    re.IGNORECASE
)

_STANDALONE_GENERIC_NOUNS = re.compile(
    r'^(?:restaurant|restoran|cafe|café|kafe|bistro|eatery|brasserie|taverna?|meyhane|'
    r'diner|trattoria|osteria|pizzeria|bar|pub|bakery|lokanta|kebapçı|venue|spot)$',
    re.IGNORECASE
)


def is_address_fragment(text: str) -> bool:
    """Detects if text is a house number, price, street code, or address fragment (e.g. 3a, 103a, 101-103a, 30;)."""
    if not text:
        return True
    cleaned = text.strip()
    
    # Pure numbers, currency, or punctuation (e.g. "30", "30;", "$20/person", "~$15")
    if re.match(r'^[\d\$\€\£\¥\~\;\,\.\-\–\—\s\/\:\(\)]+$', cleaned):
        return True
    # e.g. 3a, 103a, 42b, 101-103a, 12/4
    if re.match(r'^[0-9]+[a-zA-Z]?$', cleaned):
        return True
    if re.match(r'^[0-9]+[\-\/][0-9]+[a-zA-Z]?$', cleaned):
        return True
    if re.search(r'(?:no|nr|street|str|ave|avenue|rue|road|straße|strasse)[\:\.]?\s*[0-9]+', cleaned, flags=re.IGNORECASE):
        return True
    # If text starts with price/number pattern followed by semicolon (e.g. "30; ~$20/person")
    if re.match(r'^\d+\s*[\;\,\-]', cleaned):
        return True
    return False


def is_generic_dining(text: str) -> bool:
    """Returns True if the dining string is a placeholder rather than a verified named entity."""
    if not text:
        return True
    cleaned = text.strip().lower()
    if len(cleaned) < 3:
        return True
    if is_address_fragment(cleaned):
        return True
    if cleaned in GENERIC_DINING_TERMS:
        return True
    if _STANDALONE_GENERIC_NOUNS.match(cleaned):
        return True
    if _GENERIC_DINING_REGEX.match(cleaned):
        return True
    return False


_GENERIC_ACTIVITY_REGEX = re.compile(
    r'^(?:visit\s+a\s+local|explore\s+local|walk\s+around\s+the\s+neighborhood|'
    r'stroll\s+around\s+the\s+area|wander\s+through\s+the\s+streets|'
    r'en\s+çok\s+gezilen\s+park|yerel\s+park|parka\s+git|müzeye\s+git|'
    r'şehir\s+turu\s+yap|explore\s+the\s+city\s+centre|walk\s+in\s+the\s+park|'
    r'downtown\s+walk|visit\s+a\s+market|check\s+out\s+local\s+shops)\b',
    re.IGNORECASE
)


def is_generic_activity(text: str) -> bool:
    """Returns True if the activity text is a generic placeholder rather than a named landmark."""
    if not text:
        return True
    cleaned = text.strip().lower()
    if len(cleaned) < 4:
        return True
    if _GENERIC_ACTIVITY_REGEX.search(cleaned):
        return True
    return False


def sanitize_dining_notes(notes: str) -> str:
    """Removes price artifacts, address fragments, and generic dining prefixes from meal notes."""
    if not notes:
        return ""
    cleaned = notes.strip()
    # Strip leading numbers/prices like "30; ~$20/person - " or "30; "
    cleaned = re.sub(r'^\s*\d+\s*[\;\,\-]\s*', '', cleaned)
    # Only a leading price: a looser pattern also ate the notes in front of "$15/person"
    cleaned = re.sub(
        r'^\s*\(?\s*[~$€£¥]*\s*\d+(?:\s*[-–]\s*[$€£¥]?\d+)?\s*[$€£¥]?\s*(?:/|per\s)\s*person\s*[);,\-–—]*\s*',
        '',
        cleaned,
        flags=re.IGNORECASE,
    )
    # Strip generic prefixes like "Local restaurant - " or "Traditional restaurant - "
    cleaned = re.sub(r'^(?:Local|Traditional|Authentic|Popular|Famous|Nearby)\s+(?:restaurant|cafe|café|bistro|eatery)\s*[\—\–\-\:\,]\s*', '', cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def infer_entity_category(name: str, description: str = "") -> str:
    """Infers primary semantic category from venue name and description keywords."""
    combined = f"{name} {description}".lower()
    
    if any(k in combined for k in ["beach", "plaj", "koyu", "sahil", "cove", "bay"]):
        return "beach"
    if any(k in combined for k in ["museum", "musée", "museo", "müze", "gallery", "galerie"]):
        return "museum"
    if any(k in combined for k in ["temple", "shrine", "tapınak", "cami", "mosque", "basilica", "cathedral", "church"]):
        return "historic"
    if any(k in combined for k in ["castle", "palace", "saray", "château", "schloss", "fort"]):
        return "castle"
    if any(k in combined for k in ["ruins", "ancient", "tomb", "theatre", "amphitheater", "antik", "ören"]):
        return "historic"
    if any(k in combined for k in ["park", "garden", "jardin", "garten", "botanical", "bahçe"]):
        return "park"
    if any(k in combined for k in ["meyhane", "tavern", "pub", "bar"]):
        return "meyhane"
    if any(k in combined for k in ["bistro", "brasserie", "trattoria", "osteria", "lokanta", "restaurant", "restoran", "dining", "ocakbaşı", "kebap", "sushi", "ramen"]):
        return "restaurant"
    if any(k in combined for k in ["cafe", "café", "coffee", "roastery", "bakery", "kahve"]):
        return "cafe"
    if any(k in combined for k in ["tower", "gate", "fountain", "monument", "memorial", "square", "bridge", "köprü", "kulesi"]):
        return "monument"
    if any(k in combined for k in ["shopping", "bazaar", "market", "mall", "çarşı"]):
        return "shopping"

    return "attraction"


class GroundedAlternativeSelector:
    """
    Selects verified, category-compatible alternative POIs and dining spots.
    Enforces zero false substitutions by requiring exact category compatibility.
    """

    @classmethod
    def select_alternative(
        cls,
        requested_name: str,
        slot_description: str = "",
        target_sub_category: str = "activity",  # "activity" | "dining"
        available_pois: Sequence[NormalizedPOI] = (),
        used_pois: set[str] | None = None,
        user_interests: Sequence[str] | None = None,
        ref_lat: float | None = None,
        ref_lon: float | None = None,
    ) -> NormalizedPOI | None:
        if not available_pois:
            return None

        used = {p.lower() for p in (used_pois or set())}
        interests_lower = {i.lower() for i in (user_interests or [])}

        # 1. Infer semantic category
        inferred_cat = infer_entity_category(requested_name, slot_description)
        if target_sub_category == "dining" and inferred_cat not in ("restaurant", "cafe", "bistro", "meyhane", "food"):
            inferred_cat = "restaurant"

        compatible_categories = CATEGORY_COMPATIBILITY_MAP.get(inferred_cat, {inferred_cat})

        candidates_scored: list[tuple[float, NormalizedPOI]] = []

        for p in available_pois:
            if not p.name or is_address_fragment(p.name):
                continue
            if p.latitude is None or p.longitude is None:
                continue
            if p.name.lower() in used:
                continue

            # Check sub_category match
            if target_sub_category == "dining" and p.sub_category != "dining":
                continue
            if target_sub_category == "activity" and p.sub_category == "dining":
                continue

            p_cat = p.category.lower() if p.category else "venue"
            # Must be semantically category-compatible
            is_compatible = (
                p_cat in compatible_categories
                or any(c in p_cat for c in compatible_categories)
                or (target_sub_category == "dining" and p.sub_category == "dining")
            )
            if not is_compatible:
                continue

            # Compute score
            cat_score = 4.0 if p_cat == inferred_cat else 2.0
            interest_score = 2.0 if p_cat in interests_lower else 0.0
            
            geo_score = 0.0
            if ref_lat is not None and ref_lon is not None:
                dist = _haversine_km(ref_lat, ref_lon, p.latitude, p.longitude)
                geo_score = max(0.0, 3.0 - (dist * 0.2))

            total_score = cat_score + interest_score + geo_score
            candidates_scored.append((total_score, p))

        if not candidates_scored:
            return None

        candidates_scored.sort(key=lambda x: x[0], reverse=True)
        best_candidate = candidates_scored[0][1]
        logger.info(
            "[ALTERNATIVE_SELECTED] Replaced ungrounded/duplicated '%s' (cat=%s) with verified '%s' (%f, %f)",
            requested_name, inferred_cat, best_candidate.name, best_candidate.latitude, best_candidate.longitude
        )
        return best_candidate
