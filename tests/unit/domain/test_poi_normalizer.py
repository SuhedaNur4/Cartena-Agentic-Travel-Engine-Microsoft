import pytest
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services.poi_normalizer import POINormalizer

@pytest.fixture
def antalya_bbox():
    return BoundingBox(
        min_lat=36.0,
        max_lat=37.5,
        min_lon=29.0,
        max_lon=32.5
    )

@pytest.fixture
def central_antalya_bbox():
    # Only covers the city center
    return BoundingBox(
        min_lat=36.85,
        max_lat=36.95,
        min_lon=30.65,
        max_lon=30.75
    )

@pytest.fixture
def antalya_canonical(antalya_bbox):
    return CanonicalPlace(
        raw_query="antalya",
        name="Antalya",
        display_name="Antalya, Türkiye",
        country="Türkiye",
        country_code="tr",
        administrative_area="Antalya",
        district=None,
        latitude=36.8969,
        longitude=30.7133,
        place_type="city",
        bbox=antalya_bbox
    )

@pytest.fixture
def normalizer():
    return POINormalizer()

def make_poi(lat, lon, province=None, city=None, category="museum"):
    return DiscoveredPOI(
        name="Test Venue",
        category=category,
        latitude=lat,
        longitude=lon,
        province=province,
        city=city,
    )

def test_poi_normalizer_assigns_sub_category(normalizer, antalya_canonical):
    poi_activity = make_poi(36.9, 30.7, category="museum")
    poi_dining = make_poi(36.9, 30.7, category="restaurant")

    norm_activity = normalizer.normalize(poi_activity, antalya_canonical)
    norm_dining = normalizer.normalize(poi_dining, antalya_canonical)

    assert norm_activity.sub_category == "activity"
    assert norm_dining.sub_category == "dining"

def test_antakya_poi_rejected_for_antalya(normalizer, antalya_canonical, antalya_bbox):
    # Antakya POI - outside bbox and different province
    poi = make_poi(36.2, 36.16, province="Hatay")
    norm = normalizer.normalize(poi, antalya_canonical)
    assert not normalizer.is_valid_for_destination(norm, antalya_canonical, antalya_bbox)

def test_kemer_poi_rejected_for_central_antalya(normalizer, antalya_canonical, central_antalya_bbox):
    # Kemer (lat=36.60, lon=30.56) is outside central_antalya_bbox
    poi = make_poi(36.60, 30.56, province="Antalya")
    norm = normalizer.normalize(poi, antalya_canonical)
    # Even though province matches, strict bbox should reject it
    assert not normalizer.is_valid_for_destination(norm, antalya_canonical, central_antalya_bbox)

def test_province_fuzzy_match(normalizer, antalya_canonical, antalya_bbox):
    poi = make_poi(36.9, 30.7, province="Antalya İli")
    norm = normalizer.normalize(poi, antalya_canonical)
    assert normalizer.is_valid_for_destination(norm, antalya_canonical, antalya_bbox)

def test_fallback_distance_if_no_bbox(normalizer):
    canonical_no_bbox = CanonicalPlace(
        raw_query="test",
        name="Test",
        display_name="Test",
        country="TR",
        country_code="tr",
        administrative_area=None,
        district=None,
        latitude=36.0,
        longitude=30.0,
        place_type="city",
        bbox=None
    )
    # 29km away (should be valid)
    poi_close = make_poi(36.0, 30.25) # approx 22-25km
def test_kas_and_kemer_rejected_for_antalya_city(normalizer, antalya_canonical, antalya_bbox):
    # Kaş (lat=36.20, lon=29.64) - 130km away - inside province bbox, but must be REJECTED for Antalya city!
    poi_kas = DiscoveredPOI(name="Kaputaş Beach", category="nature", latitude=36.20, longitude=29.64, province="Antalya", district="Kaş")
    norm_kas = normalizer.normalize(poi_kas, antalya_canonical)
    assert not normalizer.is_valid_for_destination(norm_kas, antalya_canonical, antalya_bbox)

    # Kemer (lat=36.60, lon=30.56) - 42km away - inside province bbox, but must be REJECTED for Antalya city!
    poi_kemer = DiscoveredPOI(name="Olympos Teleferik", category="nature", latitude=36.54, longitude=30.43, province="Antalya", district="Kemer")
    norm_kemer = normalizer.normalize(poi_kemer, antalya_canonical)
    assert not normalizer.is_valid_for_destination(norm_kemer, antalya_canonical, antalya_bbox)

    # Kaleiçi (lat=36.8848, lon=30.7040) - 1km from center - must PASS!
    poi_kaleici = DiscoveredPOI(name="Kaleiçi", category="culture", latitude=36.8848, longitude=30.7040, province="Antalya", district="Muratpaşa")
    norm_kaleici = normalizer.normalize(poi_kaleici, antalya_canonical)
    assert normalizer.is_valid_for_destination(norm_kaleici, antalya_canonical, antalya_bbox)
