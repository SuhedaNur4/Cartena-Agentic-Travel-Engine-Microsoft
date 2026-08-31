import unicodedata
import re
import difflib
import pytest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry


def test_semantic_poi_matching_rules():
    pois = [
        NormalizedPOI(
            poi_id="overpass:node/1",
            name="Musée de l'Orangerie",
            category="museum",
            sub_category="activity",
            latitude=48.8638,
            longitude=2.3270,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
        NormalizedPOI(
            poi_id="overpass:node/2",
            name="Musée du Louvre",
            category="museum",
            sub_category="activity",
            latitude=48.8606,
            longitude=2.3376,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
        NormalizedPOI(
            poi_id="overpass:node/3",
            name="Musée d'Orsay",
            category="museum",
            sub_category="activity",
            latitude=48.8599,
            longitude=2.3265,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
        NormalizedPOI(
            poi_id="overpass:node/4",
            name="Jardin des Tuileries",
            category="park",
            sub_category="activity",
            latitude=48.8634,
            longitude=2.3275,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
        NormalizedPOI(
            poi_id="overpass:node/5",
            name="Square Nahmani",
            category="park",
            sub_category="activity",
            latitude=48.8331,
            longitude=2.3652,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
        NormalizedPOI(
            poi_id="overpass:node/6",
            name="Musée Adam Mickiewicz",
            category="museum",
            sub_category="activity",
            latitude=48.8513,
            longitude=2.3556,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
    ]

    registry = POIRegistry(pois)

    # 1. MUST PASS: Exact or strong semantic aliases
    assert registry.lookup_by_name("Musée de l'Orangerie") is not None
    assert registry.lookup_by_name("Musée de l'Orangerie").name == "Musée de l'Orangerie"
    assert registry.lookup_by_name("Musee de l'Orangerie").name == "Musée de l'Orangerie"
    assert registry.lookup_by_name("Louvre Museum").name == "Musée du Louvre"
    assert registry.lookup_by_name("Musée d'Orsay").name == "Musée d'Orsay"
    assert registry.lookup_by_name("Jardin des Tuileries").name == "Jardin des Tuileries"

    # 2. MUST REJECT: Unrelated or distant entities
    assert registry.lookup_by_name("Eiffel Tower") is None
    assert registry.lookup_by_name("Centre Pompidou") is None
    # Musée de l'Orangerie should NEVER match Square Nahmani
    m = registry.lookup_by_name("Musée de l'Orangerie")
    assert m.name != "Square Nahmani"
    # Musée d'Orsay should NEVER match Musée Adam Mickiewicz
    m_orsay = registry.lookup_by_name("Musée d'Orsay")
    assert m_orsay.name != "Musée Adam Mickiewicz"
