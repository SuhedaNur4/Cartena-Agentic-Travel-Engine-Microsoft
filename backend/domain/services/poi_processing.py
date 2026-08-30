"""
Domain service for POI normalization, entity resolution (deduplication), and candidate ranking.
"""
import re
import math
import unicodedata
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery

# Constants for Entity Resolution
POI_DEDUP_RADIUS_KM = 0.05  # Approx 50 meters

# Constants for Ranking
SCORE_CATEGORY_MATCH = 40.0
SCORE_INTENT_MATCH = 30.0
SCORE_DISTANCE_MAX = 20.0
SCORE_RATING_MAX = 10.0
SCORE_REVIEW_MAX = 5.0

POI_DEFAULT_TOP_K = 10
POI_CATEGORY_TOP_K = 5


def normalize_poi_name(name: str) -> str:
    """
    Deterministically normalize a POI name for comparison.
    - lowercase
    - NFD unicode normalization (removes diacritics)
    - strip punctuation
    - normalize whitespace
    """
    if not name:
        return ""
    
    # 1. Lowercase
    name = name.lower()
    
    # 2. Unicode normalization (decompose and remove non-spacing marks)
    name = unicodedata.normalize('NFD', name)
    name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
    
    # 3. Replace common separators (hyphens, underscores, slashes) with space
    name = re.sub(r'[-_/\\]', ' ', name)
    
    # 4. Remove all other punctuation
    name = re.sub(r'[^\w\s]', '', name)
    
    # 5. Normalize whitespace
    name = re.sub(r'\s+', ' ', name).strip()
    
    return name


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in kilometers between two points on the earth."""
    R = 6371.0
    
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    
    return R * c


def resolve_pois(pois: list[DiscoveredPOI]) -> list[DiscoveredPOI]:
    """
    Entity Resolution / Deduplication.
    Uses conservative hierarchy:
    A. Same provider + same ID -> duplicate
    B. Same provider + normalized name + distance <= 50m -> duplicate
    C. Different provider + normalized name + distance <= 50m -> duplicate
    D. Similar name alone -> NEVER MERGE
    
    Preserves the surviving POI object as-is (including exact original coordinates).
    """
    resolved: list[DiscoveredPOI] = []
    
    for poi in pois:
        norm_name = normalize_poi_name(poi.name)
        is_duplicate = False
        
        poi_provider = getattr(poi, 'provider', None)
        poi_id = getattr(poi, 'id', None)
        
        for i, existing in enumerate(resolved):
            # A. Same provider + same ID
            existing_provider = getattr(existing, 'provider', None)
            existing_id = getattr(existing, 'id', None)
            
            if poi_provider and existing_provider and poi_id and existing_id:
                if poi_provider == existing_provider and poi_id == existing_id:
                    is_duplicate = True
                    break
            
            # Check geographic distance and name
            existing_norm = normalize_poi_name(existing.name)
            distance_km = _haversine_km(poi.latitude, poi.longitude, existing.latitude, existing.longitude)
            
            # B & C. Same/Different provider + same normalized name + distance <= 50m
            if norm_name == existing_norm and distance_km <= POI_DEDUP_RADIUS_KM:
                # Merge into existing. Prefer the one with more metadata if needed, 
                # but for conservatism, just keep the first one we found.
                is_duplicate = True
                
                # If new POI has rating and existing doesn't, we could merge metadata, 
                # but we are instructed: "Do not reconstruct POIs after ranking" and 
                # "Preserve original object". So we just skip the duplicate.
                break
                
        if not is_duplicate:
            resolved.append(poi)
            
    return resolved


def rank_pois(pois: list[DiscoveredPOI], query: POISearchQuery) -> list[DiscoveredPOI]:
    """
    Deterministically rank POIs based on available metadata and geographic proximity.
    """
    def score_poi(poi: DiscoveredPOI) -> float:
        score = 0.0
        norm_poi_name = normalize_poi_name(poi.name)
        
        # 1. Category match
        if poi.category and query.categories:
            poi_cat_norm = poi.category.lower()
            if any(q_cat.lower() in poi_cat_norm or poi_cat_norm in q_cat.lower() for q_cat in query.categories):
                score += SCORE_CATEGORY_MATCH
                
        # 2. Intent Keyword match
        if query.intent_keywords:
            for intent in query.intent_keywords:
                intent_norm = normalize_poi_name(intent)
                if intent_norm in norm_poi_name or (poi.category and intent_norm in poi.category.lower()) or (poi.description and intent_norm in poi.description.lower()):
                    score += SCORE_INTENT_MATCH
                    
        # 3. Distance
        # We need the center point from query.location
        if query.location.latitude is not None and query.location.longitude is not None:
            dist_km = _haversine_km(poi.latitude, poi.longitude, query.location.latitude, query.location.longitude)
            # Max score for 0 distance. Score goes to 0 at 10km (for example).
            # We use a simple linear decay or exponential decay.
            # E.g., dist_km = 0 -> SCORE_DISTANCE_MAX
            # dist_km >= query.radius_meters/1000 -> 0
            radius_km = max(query.radius_meters / 1000.0, 1.0)
            if dist_km <= radius_km:
                distance_ratio = 1.0 - (dist_km / radius_km)
                score += (SCORE_DISTANCE_MAX * distance_ratio)
                
        # 4. Rating
        poi_rating = getattr(poi, 'rating', None)
        if poi_rating is not None:
            # Assuming rating is 0-5
            rating_ratio = min(max(poi_rating, 0.0) / 5.0, 1.0)
            score += SCORE_RATING_MAX * rating_ratio
            
        # 5. Review Count
        poi_review_count = getattr(poi, 'review_count', None)
        if poi_review_count is not None and poi_review_count > 0:
            # Logarithmic scaling for reviews up to 1000
            review_ratio = min(math.log10(poi_review_count + 1) / 3.0, 1.0)
            score += SCORE_REVIEW_MAX * review_ratio
            
        return score

    # Sort descending by score, tie-break by ID or Name to remain deterministic
    return sorted(pois, key=lambda p: (-score_poi(p), p.name, getattr(p, 'id', None) or ""))
