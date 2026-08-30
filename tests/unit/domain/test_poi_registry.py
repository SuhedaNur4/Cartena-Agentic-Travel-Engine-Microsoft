import pytest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry

def make_norm_poi(name, sub_cat, day):
    return NormalizedPOI(
        poi_id="1",
        name=name,
        category="cat",
        sub_category=sub_cat,
        latitude=0.0,
        longitude=0.0,
        province="p",
        city="c",
        district="d",
        formatted_address="",
        canonical_place_id="cp",
        business_status="op",
        day=day
    )

def test_registry_filter_by_day_and_category():
    pois = [
        make_norm_poi("A1", "activity", 1),
        make_norm_poi("D1", "dining", 1),
        make_norm_poi("A2", "activity", 2),
    ]
    registry = POIRegistry(pois)
    
    assert len(registry.filter_activities(1)) == 1
    assert registry.filter_activities(1)[0].name == "A1"
    
    assert len(registry.filter_dining(1)) == 1
    assert registry.filter_dining(1)[0].name == "D1"
    
    assert len(registry.filter_by_day(2)) == 1
    assert len(registry.filter_activities(3)) == 0

def test_registry_lookup_by_name():
    pois = [
        make_norm_poi("Antalya Müzesi", "activity", 1),
        make_norm_poi("Vanilla Restaurant", "dining", 1),
    ]
    registry = POIRegistry(pois)
    
    # Exact match
    assert registry.lookup_by_name("Antalya Müzesi").name == "Antalya Müzesi"
    assert registry.lookup_by_name("antalya müzesi").name == "Antalya Müzesi"
    
    # Fuzzy match
    assert registry.lookup_by_name("Antalya Museum", threshold=0.7).name == "Antalya Müzesi"
    assert registry.lookup_by_name("Vanilla Restoran").name == "Vanilla Restaurant"
    
    # No match
    assert registry.lookup_by_name("Yemen Kahvesi") is None
    assert registry.lookup_by_name("Antalya") is None # Too short or different
