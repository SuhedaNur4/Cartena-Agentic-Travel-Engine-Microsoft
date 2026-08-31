"""
Recommendation Quality & Route Geometry Evaluator
=================================================
Evaluates the qualitative and geographic merit of generated itineraries.

Formula:
  Recommendation Quality = 30% Intent Relevance
                         + 25% Destination Fit
                         + 20% Specificity
                         + 15% Diversity
                         + 10% POI Confidence
"""

from __future__ import annotations

import re
from typing import Any
from backend.domain.models.trip_request import Interest
from backend.domain.services.poi_processing import _haversine_km

GENERIC_ACTIVITY_PATTERNS = [
    r"\blocal\s+museum\b",
    r"\bnearby\s+park\b",
    r"\ba\s+traditional\s+restaurant\b",
    r"\beat\s+ramen\s+nearby\b",
    r"\bgeneral\b",
    r"\bcity\s+center\b",
    r"\blocal\s+attraction\b",
    r"\bvarious\s+sites\b",
    r"\bexplore\s+the\s+city\b",
]

GENERIC_DINING_PATTERNS = [
    r"^local\s+caf[eé]$",
    r"^local\s+restaurant$",
    r"^traditional\s+restaurant$",
    r"^traditional\s+local\s+breakfast$",
    r"^seaside\s+restaurant$",
    r"^traditional\s+tavern$",
    r"^nearby\s+cafe$",
]

DESTINATION_SIGNATURE_KEYWORDS: dict[str, list[str]] = {
    "istanbul": ["sultanahmet", "bosphorus", "bazaar", "eminönü", "fatih", "taksim", "galata", "kebab", "meze", "cistern", "mosque", "sarnıç", "kadıköy"],
    "tokyo": ["shrine", "temple", "sensoji", "asakusa", "shinjuku", "shibuya", "ginza", "akihabara", "ramen", "sushi", "izakaya", "yamanote", "sukiyaki"],
    "paris": ["louvre", "seine", "marais", "montmartre", "tuileries", "orsay", "eiffel", "bistro", "croissant", "châtelet", "notre-dame", "conciergerie"],
    "rome": ["colosseum", "vatican", "pantheon", "forum", "trevi", "navona", "trastevere", "trattoria", "pasta", "gelato", "piazza", "basilica"],
    "kas": ["lycian", "antiphellos", "harbor", "kaputaş", "meis", "kekova", "seafood", "meze", "mediterranean", "liman", "marina", "beach"],
    "kaş": ["lycian", "antiphellos", "harbor", "kaputaş", "meis", "kekova", "seafood", "meze", "mediterranean", "liman", "marina", "beach"],
    "berlin": ["wall", "museum island", "reichstag", "brandenburg", "mitte", "kreuzberg", "alexanderplatz", "spree", "wirtshaus", "currywurst", "bundestag"],
}


def evaluate_recommendation_quality(
    itinerary_days: list[dict[str, Any]],
    destination: str,
    interests: list[str | Interest],
) -> dict[str, Any]:
    """
    Computes deterministic recommendation quality score for a generated itinerary.
    """
    total_activities = 0
    total_meals = 0
    specific_activities = 0
    specific_meals = 0
    all_venues: list[str] = []
    dest_fit_matches = 0
    intent_matches = 0
    verified_entities = 0

    dest_key = destination.lower().split(",")[0].strip()
    dest_sig = DESTINATION_SIGNATURE_KEYWORDS.get(dest_key, [dest_key])
    interest_strs = [i.value.lower() if hasattr(i, "value") else str(i).lower() for i in interests]

    for day in itinerary_days:
        # Activities
        for slot in ["morning", "afternoon", "evening"]:
            act = day.get(slot, {})
            total_activities += 1
            loc = act.get("location") or ""
            desc = act.get("description", "")
            full_text = f"{loc} {desc}".lower()

            is_ver = act.get("is_verified", False) or (act.get("lat") is not None and act.get("lon") is not None)
            if is_ver:
                verified_entities += 1

            if loc:
                all_venues.append(loc.lower())

            # Specificity check
            is_generic = any(re.search(p, full_text) for p in GENERIC_ACTIVITY_PATTERNS)
            if loc and not is_generic and len(loc) > 3 and loc.lower() != "general":
                specific_activities += 1

            # Destination Fit check
            if any(sig in full_text for sig in dest_sig):
                dest_fit_matches += 1

            # Intent Relevance check
            if any(intent in full_text for intent in interest_strs):
                intent_matches += 1
            elif "culture" in interest_strs and any(w in full_text for w in ["museum", "history", "ancient", "castle", "temple", "shrine", "monument", "palace"]):
                intent_matches += 1
            elif "nature" in interest_strs and any(w in full_text for w in ["park", "garden", "beach", "viewpoint", "reserve", "lake", "coastal", "mountain"]):
                intent_matches += 1
            elif "food" in interest_strs and any(w in full_text for w in ["market", "food", "tasting", "culinary", "bazaar", "bakery"]):
                intent_matches += 1

        # Meals
        meals = day.get("meals", {})
        for m_type in ["breakfast", "lunch", "dinner"]:
            total_meals += 1
            m_text = meals.get(m_type, "")
            m_ven = meals.get(f"{m_type}_venue") or ""
            m_full = f"{m_text} {m_ven}".lower()

            has_m_coord = meals.get(f"{m_type}_lat") is not None
            if has_m_coord or (m_ven and m_ven.lower() not in {"local cafe", "local restaurant"}):
                verified_entities += 1

            if m_ven:
                all_venues.append(m_ven.lower())

            is_gen_meal = any(re.search(p, m_ven.lower().strip()) for p in GENERIC_DINING_PATTERNS) if m_ven else (not m_ven)
            if not is_gen_meal and len(m_ven) > 2:
                specific_meals += 1

            if any(sig in m_full for sig in dest_sig):
                dest_fit_matches += 1

            if "food" in interest_strs:
                intent_matches += 1

    # Component scores (0.0 to 1.0)
    intent_rel_score = min(1.0, intent_matches / max(1, total_activities + total_meals * 0.5))
    dest_fit_score = min(1.0, dest_fit_matches / max(1, total_activities))
    total_slots = total_activities + total_meals
    specificity_score = (specific_activities + specific_meals) / max(1, total_slots)
    unique_venues = len(set(all_venues))
    diversity_score = unique_venues / max(1, len(all_venues)) if all_venues else 0.0
    poi_confidence_score = verified_entities / max(1, total_slots)

    # Composite Recommendation Quality
    rec_quality = (
        0.30 * intent_rel_score +
        0.25 * dest_fit_score +
        0.20 * specificity_score +
        0.15 * diversity_score +
        0.10 * poi_confidence_score
    )

    return {
        "recommendation_quality_score": round(rec_quality * 100, 1),
        "components": {
            "intent_relevance": round(intent_rel_score * 100, 1),
            "destination_fit": round(dest_fit_score * 100, 1),
            "specificity": round(specificity_score * 100, 1),
            "diversity": round(diversity_score * 100, 1),
            "poi_confidence": round(poi_confidence_score * 100, 1),
        },
        "stats": {
            "total_slots": total_slots,
            "specific_activities": specific_activities,
            "specific_meals": specific_meals,
            "unique_venues": unique_venues,
            "verified_entities": verified_entities,
        }
    }


def evaluate_daily_route_geometry(day: dict[str, Any]) -> dict[str, Any]:
    """
    Evaluates geometric coherence, legs, maximum single jump, and backtracking.
    Returns None/NA if coordinates are missing.
    """
    coords: list[tuple[float, float]] = []
    slots = ["morning", "afternoon", "evening"]
    for s in slots:
        act = day.get(s, {})
        lat = act.get("lat")
        lon = act.get("lon")
        if lat is not None and lon is not None:
            coords.append((float(lat), float(lon)))

    if len(coords) < 2:
        return {
            "is_evaluable": False,
            "route_status": "N/A (Missing coordinates)",
            "total_distance_km": None,
            "max_jump_km": None,
            "backtracking_ratio": None,
            "is_backtracking": False,
            "warnings": ["Insufficient coordinates to evaluate route geometry."],
        }

    jumps: list[float] = []
    for i in range(len(coords) - 1):
        d = _haversine_km(coords[i][0], coords[i][1], coords[i+1][0], coords[i+1][1])
        jumps.append(d)

    total_dist = sum(jumps)
    max_jump = max(jumps)

    # Backtracking check: if len == 3 (Morning -> Afternoon -> Evening)
    is_backtracking = False
    backtracking_ratio = 1.0
    if len(coords) == 3:
        d_direct = _haversine_km(coords[0][0], coords[0][1], coords[2][0], coords[2][1])
        if total_dist > 0:
            backtracking_ratio = round(d_direct / total_dist, 2)
            # If distance from Morning to Evening is very small compared to M->A->E, it looped back
            if total_dist > 4.0 and d_direct < 1.0:
                is_backtracking = True

    warnings = []
    if max_jump > 12.0:
        warnings.append(f"Excessive single jump ({max_jump:.1f} km) across the city.")
    if is_backtracking:
        warnings.append(f"Route backtracks significantly (ratio {backtracking_ratio}).")

    walkability_score = max(0.0, min(100.0, 100.0 - (total_dist - 3.0) * 10.0)) if total_dist > 3.0 else 100.0

    return {
        "is_evaluable": True,
        "route_status": "OPTIMAL" if not warnings else "WARNING",
        "total_distance_km": round(total_dist, 2),
        "leg_distances_km": [round(j, 2) for j in jumps],
        "max_jump_km": round(max_jump, 2),
        "backtracking_ratio": backtracking_ratio,
        "is_backtracking": is_backtracking,
        "walkability_score": round(walkability_score, 1),
        "warnings": warnings,
    }
