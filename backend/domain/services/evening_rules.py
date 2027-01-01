"""
Domain service: evening opening rules.

No provider gives us opening hours, so venues are judged by type and name:
museums, palaces and covered bazaars are treated as closed in the evening slot.
"""

from __future__ import annotations

import re

_CLOSED_CATEGORIES = {"museum", "gallery", "castle", "palace"}
_CLOSED_NAME = re.compile(
    r"museums?\b|\b(?:mus[eé]e|museo|museu|m[uü]zesi|m[uü]ze|art gallery|national gallery|"
    r"palace|palacio|palazzo|palais|palau|schloss|saray\w*)\b",
    re.IGNORECASE,
)
# Covered bazaars and market halls shut around 18:00-19:00. Listed by name, because
# open shopping streets and food markets stay lively in the evening.
_COVERED_BAZAAR = re.compile(
    r"\b(?:grand bazaar|spice bazaar|egyptian bazaar|covered (?:bazaar|market)|"
    r"kapal[ıi]\s?[çc]ar[şs][ıi]|m[ıi]s[ıi]r [çc]ar[şs][ıi]s[ıi]|bedesten\w*|arasta|"
    r"nishiki market|kuromon(?: ichiba)? market)\b",
    re.IGNORECASE,
)
# Museums that are regularly open until late
_OPEN_LATE = re.compile(r"mori art museum|teamlab", re.IGNORECASE)
# The visit does not depend on daytime entry
_NIGHT_VISIT = re.compile(
    r"\b(?:concert|opera|ballet|light show|night tour|night view|illuminat\w*)\b", re.IGNORECASE
)
_SEEN_FROM_OUTSIDE = re.compile(r"\b(?:near|outside|exterior)\b", re.IGNORECASE)

_EVENING_CATEGORIES = {"attraction", "monument", "viewpoint", "beach", "nature", "market"}
_EVENING_NAME = re.compile(
    r"\b(?:mosque|camii?|square|plaza|piazza|platz|meydan\w*|street|quarter|district|barri|mile|"
    r"old town|waterfront|promenade|marina|harbou?r|bridge|tower|viewpoint)\b",
    re.IGNORECASE,
)
_DAYTIME_ATTRACTION = re.compile(r"\b(?:zoo|aquarium|storehouse|cemetery|cimeti[eè]re|catacombs|botanical)\b", re.IGNORECASE)


def is_closed_in_evening(name: str, category: str = "", description: str = "") -> bool:
    """True for a museum, palace or covered bazaar visit that would find the doors closed."""
    if _OPEN_LATE.search(name) or _SEEN_FROM_OUTSIDE.search(name):
        return False
    if _NIGHT_VISIT.search(f"{name} {description}"):
        return False
    return (
        category.lower() in _CLOSED_CATEGORIES
        or bool(_CLOSED_NAME.search(name))
        or bool(_COVERED_BAZAAR.search(name))
    )


def suits_evening(name: str, category: str = "") -> bool:
    """True when we can move a venue into the evening without a new closing-time problem."""
    if is_closed_in_evening(name, category) or _DAYTIME_ATTRACTION.search(name):
        return False
    return category.lower() in _EVENING_CATEGORIES or bool(_EVENING_NAME.search(name))
