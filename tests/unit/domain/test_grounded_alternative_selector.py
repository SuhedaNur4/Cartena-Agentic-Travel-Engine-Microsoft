import pytest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.grounded_alternative_selector import (
    GroundedAlternativeSelector,
    is_address_fragment,
    is_generic_dining,
)


def test_address_fragment_detection():
    assert is_address_fragment("3a") is True
    assert is_address_fragment("103a") is True
    assert is_address_fragment("101-103a") is True
    assert is_address_fragment("42") is True
    assert is_address_fragment("12/4") is True
    assert is_address_fragment("No: 15") is True
    assert is_address_fragment("Louvre Museum") is False
    assert is_address_fragment("Kaputaş Beach") is False
    assert is_address_fragment("Curry 36") is False


def test_generic_dining_detection():
    assert is_generic_dining("Local café") is True
    assert is_generic_dining("traditional restaurant") is True
    assert is_generic_dining("Local restaurant") is True
    assert is_generic_dining("heritage restaurant") is True
    assert is_generic_dining("La Tour d'Argent") is False
    assert is_generic_dining("Zaika Ocakbaşı") is False


def test_category_compatible_alternative_selection():
    available_pois = [
        NormalizedPOI(
            poi_id="1",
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
            poi_id="2",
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
            poi_id="3",
            name="La Tour d'Argent",
            category="restaurant",
            sub_category="dining",
            latitude=48.8498,
            longitude=2.3549,
            province=None,
            city="Paris",
            district=None,
            formatted_address=None,
            canonical_place_id="paris",
            business_status="OPERATIONAL",
        ),
    ]

    # 1. Unverified museum request -> should pick Musée d'Orsay (compatible museum)
    alt = GroundedAlternativeSelector.select_alternative(
        requested_name="Unknown Art Gallery",
        slot_description="Admire modern paintings",
        target_sub_category="activity",
        available_pois=available_pois,
        used_pois=set(),
    )
    assert alt is not None
    assert alt.name == "Musée d'Orsay"

    # 2. Used POI avoidance -> if Musée d'Orsay is used, do NOT pick park for museum request
    alt_used = GroundedAlternativeSelector.select_alternative(
        requested_name="Unknown Art Museum",
        slot_description="Paintings",
        target_sub_category="activity",
        available_pois=available_pois,
        used_pois={"musée d'orsay"},
    )
    # Since only Jardin des Tuileries (park) and La Tour d'Argent (dining) remain, must return None
    assert alt_used is None

    # 3. Dining request -> picks La Tour d'Argent
    alt_din = GroundedAlternativeSelector.select_alternative(
        requested_name="Local bistro",
        slot_description="French dinner",
        target_sub_category="dining",
        available_pois=available_pois,
        used_pois=set(),
    )
    assert alt_din is not None
    assert alt_din.name == "La Tour d'Argent"
