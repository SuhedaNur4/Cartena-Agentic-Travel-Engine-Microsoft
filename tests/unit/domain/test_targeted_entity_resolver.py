import pytest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry


def test_targeted_entity_matching_and_rejection():
    # Initial POI list from generic discovery
    initial_pois = [
        NormalizedPOI(
            poi_id="overpass:way/101",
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
            poi_id="overpass:way/102",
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
            poi_id="overpass:way/103",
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
            poi_id="overpass:relation/104",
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
            poi_id="overpass:way/105",
            name="Sainte-Chapelle",
            category="historic",
            sub_category="activity",
            latitude=48.8554,
            longitude=2.3450,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
    ]

    registry = POIRegistry(initial_pois)

    # 1. Exact & alias lookups for requested Paris landmarks
    louvre = registry.lookup_by_name("Louvre Museum")
    assert louvre is not None
    assert louvre.name == "Musée du Louvre"
    assert abs(louvre.latitude - 48.8606) < 0.01

    orangerie = registry.lookup_by_name("Musée de l'Orangerie")
    assert orangerie is not None
    assert orangerie.name == "Musée de l'Orangerie"
    assert abs(orangerie.latitude - 48.8638) < 0.01

    orsay = registry.lookup_by_name("Musée d'Orsay")
    assert orsay is not None
    assert orsay.name == "Musée d'Orsay"
    assert abs(orsay.latitude - 48.8599) < 0.01

    tuileries = registry.lookup_by_name("Jardin des Tuileries")
    assert tuileries is not None
    assert tuileries.name == "Jardin des Tuileries"

    sainte_chapelle = registry.lookup_by_name("Sainte-Chapelle")
    assert sainte_chapelle is not None
    assert sainte_chapelle.name == "Sainte-Chapelle"

    # 2. Must NEVER match unrelated venues
    assert registry.lookup_by_name("Square Nahmani") is None
    assert registry.lookup_by_name("Random Unknown Gallery") is None
