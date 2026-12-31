"""
Service: POI Registry
====================
An in-memory, request-scoped registry that holds all verified POIs (NormalizedPOI)
for a given generation session. Ensures LLM only picks from this verified pool.
Supports semantic fuzzy & token-overlap lookup for strict grounding validation.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from backend.domain.services.poi_normalizer import NormalizedPOI


GENERIC_STOPWORDS = {
    "museum", "musee", "musée", "museo", "müze", "muze", "jardin", "garden", "park", "parque", "bahçe", "bahce", "square", "plaza", "place", "platz", "meydan",
    "cafe", "café", "kafe", "restaurant", "restoran", "bistro", "trattoria", "osteria", "taberna", "bar", "monument",
    "theatre", "theater", "teatro", "tiyatro", "gallery", "galerie", "galeria", "church", "cathedral", "basilica", "basilique", "basilica", "temple", "shrine", "cami", "mosque",
    "tower", "tour", "torre", "kule", "bridge", "pont", "puente", "brücke", "brucke", "köprü", "kopru",
    "de", "del", "della", "dello", "degli", "delle", "du", "des", "la", "le", "les", "l", "d", "the", "a", "an", "of", "and", "in", "at", "to",
    "der", "die", "das", "den", "dem", "und", "im", "am", "el", "los", "las", "il", "lo", "y", "en", "di", "da", "ve", "ile",
}


def normalize_poi_name(text: str) -> str:
    """
    Normalizes a venue name for semantic comparison:
    1. Unicode NFKD decomposition (strips accents: é -> e, ç -> c, etc.)
    2. Lowercase
    3. Strips leading verbs/articles
    4. Strips punctuation
    5. Normalizes whitespace
    """
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    t = "".join([c for c in nfkd if not unicodedata.combining(c)]).lower()
    t = re.sub(
        r"^(?:visit|explore|discover|tour|walk through|stroll along|head to|spend morning at|spend afternoon at|spend evening at|check out|the|le|la|les|l'|un|une|der|die|das|el|il|lo)\s+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"[\'\"’`\-_.,!?:;()\[\]{}/\\#*]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def extract_content_tokens(norm_text: str) -> set[str]:
    """Extracts distinctive content words excluding generic stops."""
    tokens = set(norm_text.split())
    content = {t for t in tokens if t not in GENERIC_STOPWORDS and len(t) > 2}
    return content


def are_tokens_semantically_equivalent(t1: str, t2: str) -> bool:
    if t1 == t2:
        return True
    if len(t1) >= 4 and len(t2) >= 4 and difflib.SequenceMatcher(None, t1, t2).ratio() >= 0.78:
        return True
    synonyms = {
        "royal": "real", "real": "royal",
        "palace": "palacio", "palacio": "palace",
        "palais": "palace", "palace": "palais",
        "tower": "torre", "torre": "tower",
        "tour": "tower", "tower": "tour",
        "bridge": "puente", "puente": "bridge",
        "pont": "bridge", "bridge": "pont",
        "square": "plaza", "plaza": "square",
        "place": "square", "square": "place",
        "castle": "castillo", "castillo": "castle",
        "chateau": "castle", "castle": "chateau",
        "beach": "playa", "playa": "beach",
        "plage": "beach", "beach": "plage",
        "church": "iglesia", "iglesia": "church",
        "eglise": "church", "church": "eglise",
    }
    return synonyms.get(t1) == t2


def _single_word_match_is_safe(cand_norm: str, norm_query: str) -> bool:
    """
    Extra check for candidates with one distinctive word ("Blue Mosque" -> "blue").
    Loose similarity alone would accept "opera" for "Perla", and one shared word
    would accept "Blue Note Jazz Club" for "Blue Mosque".
    """
    word = next(iter(extract_content_tokens(cand_norm)))
    query_content = extract_content_tokens(norm_query)
    if not any(
        q == word or (q[:3] == word[:3] and are_tokens_semantically_equivalent(word, q))
        for q in query_content
    ):
        return False
    if len(query_content) == 1:
        return True
    # The query says more than the name does, so its type word must agree as well.
    type_words = {t for t in cand_norm.split() if t in GENERIC_STOPWORDS and len(t) > 3}
    query_words = norm_query.split()
    return all(
        any(are_tokens_semantically_equivalent(t, q) for q in query_words) for t in type_words
    )


# "Upper Belvedere" is not "Lower Belvedere", however alike the names are
_OPPOSITES = (
    ("upper", "lower"), ("north", "south"), ("east", "west"), ("old", "new"), ("eski", "yeni"),
    ("grand", "petit"), ("great", "little"), ("great", "small"), ("buyuk", "kucuk"),
)


def _are_opposites(norm_a: str, norm_b: str) -> bool:
    a, b = set(norm_a.split()), set(norm_b.split())
    return any((x in a - b and y in b - a) or (y in a - b and x in b - a) for x, y in _OPPOSITES)


class POIRegistry:
    def __init__(self, pois: list[NormalizedPOI]):
        self._pois = list(pois) if pois else []

    @property
    def pois(self) -> list[NormalizedPOI]:
        return self._pois

    def __iter__(self):
        return iter(self._pois)

    def __len__(self) -> int:
        return len(self._pois)

    def __getitem__(self, index):
        return self._pois[index]

    def all(self) -> list[NormalizedPOI]:
        return self._pois

    def is_empty(self) -> bool:
        return len(self._pois) == 0

    def filter_by_day(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self._pois if p.day == day]

    def filter_activities(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self.filter_by_day(day) if p.sub_category == "activity"]

    def filter_dining(self, day: int) -> list[NormalizedPOI]:
        return [p for p in self.filter_by_day(day) if p.sub_category == "dining"]

    def lookup_by_name(self, name: str, threshold: float = 0.78) -> NormalizedPOI | None:
        """
        Look up a POI by semantic name matching.
        Strictly enforces entity equivalence to prevent random candidate substitution.
        """
        if not name or len(name) < 3:
            return None

        norm_query = normalize_poi_name(name)
        if not norm_query or len(norm_query) < 3:
            return None

        query_content = extract_content_tokens(norm_query)
        pois = [p for p in self._pois if not _are_opposites(normalize_poi_name(p.name), norm_query)]

        # 1. Exact raw or exact normalized match
        for p in pois:
            if p.name.lower().strip() == name.lower().strip():
                return p
            if normalize_poi_name(p.name) == norm_query:
                return p

        CITY_NAMES = {
            "paris", "tokyo", "istanbul", "rome", "berlin", "kas", "antalya",
            "madrid", "barcelona", "london", "vienna", "amsterdam", "prague"
        }

        # 2. Distinctive content token overlap & cross-lingual equivalence
        # Example: "Louvre Museum" (content: {"louvre"}) vs "Musée du Louvre" (content: {"louvre"})
        # Example: "Royal Palace of Madrid" vs "Palacio Real de Madrid"
        if query_content and norm_query not in CITY_NAMES:
            for p in pois:
                cand_norm = normalize_poi_name(p.name)
                cand_content = extract_content_tokens(cand_norm)
                if cand_content:
                    # Check semantic equivalence across tokens
                    matched_cand_tokens = {
                        c_tok for c_tok in cand_content
                        if any(are_tokens_semantically_equivalent(c_tok, q_tok) for q_tok in query_content)
                    }
                    if len(matched_cand_tokens) == len(cand_content) and (
                        len(cand_content) > 1 or _single_word_match_is_safe(cand_norm, norm_query)
                    ):
                        # Ensure candidate content is not just a generic city name
                        if not (len(cand_content) == 1 and next(iter(cand_content)) in CITY_NAMES):
                            return p
                    if query_content.issubset(cand_content) and len(query_content) >= 2:
                        return p

        # 3. High-confidence substring match (requires significant length ratio)
        for p in pois:
            cand_norm = normalize_poi_name(p.name)
            if len(norm_query) >= 6 and len(cand_norm) >= 6:
                ratio = min(len(norm_query), len(cand_norm)) / max(len(norm_query), len(cand_norm))
                if ratio >= 0.70 and (norm_query in cand_norm or cand_norm in norm_query):
                    return p

        # 4. Strict fuzzy match
        poi_map = {normalize_poi_name(p.name): p for p in pois}
        poi_norm_names = list(poi_map.keys())
        matches = difflib.get_close_matches(norm_query, poi_norm_names, n=1, cutoff=threshold)

        if matches:
            best_match_norm = matches[0]
            matched_poi = poi_map[best_match_norm]
            # Ensure at least one content token is shared if both have content tokens
            cand_content = extract_content_tokens(best_match_norm)
            if query_content and cand_content:
                if not (query_content & cand_content):
                    return None  # Discard false positive fuzzy match across unrelated names
            return matched_poi

        # 5. Multi-entity conjunction sub-segment resolution (e.g. "St. Michan's Church and Market")
        for sep in [" and ", " & ", " / ", " with ", " + "]:
            if sep in name.lower():
                parts = re.split(re.escape(sep), name, flags=re.IGNORECASE)
                for part in parts:
                    clean_part = part.strip()
                    if len(clean_part) >= 4 and clean_part.lower() not in CITY_NAMES:
                        norm_sub = normalize_poi_name(clean_part)
                        sub_content = extract_content_tokens(norm_sub)
                        for p in pois:
                            if p.name.lower().strip() == clean_part.lower() or normalize_poi_name(p.name) == norm_sub:
                                return p
                            p_content = extract_content_tokens(normalize_poi_name(p.name))
                            if sub_content and p_content and sub_content == p_content:
                                return p

        return None

    def lookup_by_id(self, poi_id: str) -> NormalizedPOI | None:
        """
        Look up a POI by its canonical provider ID (e.g., 'overpass:node/123456').
        """
        if not poi_id:
            return None
        for p in self._pois:
            if getattr(p, "poi_id", None) == poi_id:
                return p
        return None
