"""
Unit tests for Dining Grounding & Strict Restaurant Output.
Verifies hard blocking of generic phrases, malformed address/price fragments,
and deterministic selection of verified canonical restaurants with zero hallucinations.
"""

import pytest
from backend.domain.services.grounded_alternative_selector import (
    is_generic_dining,
    is_address_fragment,
    sanitize_dining_notes,
    GroundedAlternativeSelector,
)
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry


def test_generic_dining_detection():
    # Generic terms must all be flagged as True
    generics = [
        "Local café",
        "Local cafe",
        "Traditional restaurant",
        "Local restaurant",
        "Restaurant",
        "Cafe",
        "Café",
        "Michelin-starred restaurant",
        "Traditional café",
        "Nearby restaurant",
        "Popular restaurant",
        "Famous restaurant",
        "Yerel kafe",
        "Geleneksel restoran",
        "Restoran",
        "Local tapas bar",
        "Spanish restaurant",
    ]
    for g in generics:
        assert is_generic_dining(g) is True, f"Expected '{g}' to be detected as generic dining"


def test_address_and_price_fragment_detection():
    fragments = [
        "3a",
        "103a",
        "101-103a",
        "30",
        "30;",
        "30; ~$20/person",
        "~$15",
        "12/4",
        "No: 15",
        "Friedrichstraße 101-103a",
    ]
    for f in fragments:
        assert is_address_fragment(f) is True, f"Expected '{f}' to be detected as address fragment"
        assert is_generic_dining(f) is True, f"Expected '{f}' to be rejected as generic dining"


def test_valid_named_restaurants_not_generic():
    valid_names = [
        "Casa Botín",
        "Chocolatería San Ginés",
        "Cervecería Catalana",
        "El Xampanyet",
        "Bouillon Chartier",
        "Café de Flore",
        "La Tour d'Argent",
        "Ichiran Shibuya",
        "Pandeli Restaurant",
        "Çiya Sofrası",
        "Zaika Ocakbaşı",
    ]
    for name in valid_names:
        assert is_generic_dining(name) is False, f"Expected '{name}' NOT to be generic dining"


def test_sanitize_dining_notes():
    raw_notes = "30; ~$20/person - Traditional tapas and local wine"
    cleaned = sanitize_dining_notes(raw_notes)
    assert "30;" not in cleaned
    assert "tapas" in cleaned.lower()

    raw_generic_prefix = "Local restaurant — Enjoy fresh paella and sangria"
    cleaned_prefix = sanitize_dining_notes(raw_generic_prefix)
    assert not cleaned_prefix.lower().startswith("local restaurant")
    assert "paella" in cleaned_prefix.lower()


def test_grounded_alternative_selector_dining():
    pois = [
        NormalizedPOI(
            poi_id="node/1",
            name="Cervecería Catalana",
            category="restaurant",
            sub_category="dining",
            latitude=41.3923,
            longitude=2.1607,
            city="Barcelona",
            day=1,
        ),
        NormalizedPOI(
            poi_id="node/2",
            name="El Xampanyet",
            category="tapas",
            sub_category="dining",
            latitude=41.3848,
            longitude=2.1819,
            city="Barcelona",
            day=1,
        ),
        NormalizedPOI(
            poi_id="node/3",
            name="Tickets Bar",
            category="restaurant",
            sub_category="dining",
            latitude=41.3752,
            longitude=2.1584,
            city="Barcelona",
            day=2,
        ),
    ]

    used: set[str] = set()

    # 1. Select alternative for generic "Local restaurant"
    alt1 = GroundedAlternativeSelector.select_alternative(
        requested_name="Local restaurant",
        slot_description="Tapas and sangria",
        target_sub_category="dining",
        available_pois=pois,
        used_pois=used,
    )
    assert alt1 is not None
    assert alt1.name in ("Cervecería Catalana", "El Xampanyet")
    used.add(alt1.name.lower())

    # 2. Select next alternative on day 2 — must not duplicate
    alt2 = GroundedAlternativeSelector.select_alternative(
        requested_name="Traditional restaurant",
        slot_description="Dinner with friends",
        target_sub_category="dining",
        available_pois=pois,
        used_pois=used,
    )
    assert alt2 is not None
    assert alt2.name.lower() != alt1.name.lower()
    used.add(alt2.name.lower())

    # 3. Third selection must return the remaining unused restaurant
    alt3 = GroundedAlternativeSelector.select_alternative(
        requested_name="Popular cafe",
        slot_description="Evening drink",
        target_sub_category="dining",
        available_pois=pois,
        used_pois=used,
    )
    assert alt3 is not None
    assert alt3.name.lower() not in (alt1.name.lower(), alt2.name.lower())
    used.add(alt3.name.lower())

    # 4. When all restaurants are used, must return None (ZERO fallback hallucination)
    alt4 = GroundedAlternativeSelector.select_alternative(
        requested_name="Another restaurant",
        slot_description="Lunch",
        target_sub_category="dining",
        available_pois=pois,
        used_pois=used,
    )
    assert alt4 is None
