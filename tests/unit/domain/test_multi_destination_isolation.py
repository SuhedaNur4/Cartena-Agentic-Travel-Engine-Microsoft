import pytest
from datetime import date
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services.poi_normalizer import POINormalizer
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.geographic_clustering import cluster_pois, assign_clusters_to_days

def _create_canonical_place(name: str, lat: float, lon: float) -> CanonicalPlace:
    return CanonicalPlace(
        raw_query=name,
        name=name,
        display_name=f"{name}, Country",
        country="Country",
        country_code="tr",
        administrative_area=name,
        district=name,
        latitude=lat,
        longitude=lon,
        place_type="city",
        is_verified=True,
    )

def test_multi_destination_poi_isolation():
    """Verify that POIs discovered for Istanbul and Ankara are strictly isolated to their allocated days."""
    istanbul = _create_canonical_place("Istanbul", 41.0082, 28.9784)
    ankara = _create_canonical_place("Ankara", 39.9334, 32.8597)

    # 4 raw POIs for Istanbul
    ist_pois = [
        DiscoveredPOI(id=f"overpass:node/ist_{i}", provider="overpass", name=f"Istanbul Landmark {i}", category="museum", latitude=41.01 + i*0.01, longitude=28.98 + i*0.01, canonical_place=istanbul)
        for i in range(1, 5)
    ]
    # 4 raw POIs for Ankara
    ank_pois = [
        DiscoveredPOI(id=f"overpass:node/ank_{i}", provider="overpass", name=f"Ankara Landmark {i}", category="museum", latitude=39.93 + i*0.01, longitude=32.86 + i*0.01, canonical_place=ankara)
        for i in range(1, 5)
    ]

    normalizer = POINormalizer()
    ist_norm = [normalizer.normalize(p, istanbul) for p in ist_pois]
    ank_norm = [normalizer.normalize(p, ankara) for p in ank_pois]

    # Destination allocations: Istanbul -> Days 1, 2; Ankara -> Days 3, 4
    ist_clusters = cluster_pois(ist_norm)
    ist_daily = assign_clusters_to_days(ist_clusters, 2)
    
    ank_clusters = cluster_pois(ank_norm)
    ank_daily = assign_clusters_to_days(ank_clusters, 2)

    all_assigned = []
    # Assign Istanbul to global days 1, 2
    for local_day, pois in ist_daily.items():
        global_day = local_day  # 1, 2
        for p in pois:
            import dataclasses
            all_assigned.append(dataclasses.replace(p, day=global_day))

    # Assign Ankara to global days 3, 4
    for local_day, pois in ank_daily.items():
        global_day = local_day + 2  # 3, 4
        for p in pois:
            import dataclasses
            all_assigned.append(dataclasses.replace(p, day=global_day))

    registry = POIRegistry(all_assigned)

    # Assert Day 1 and 2 POIs strictly belong to Istanbul
    day1_pois = registry.filter_by_day(1)
    day2_pois = registry.filter_by_day(2)
    assert all(p.city == "Istanbul" for p in day1_pois)
    assert all(p.city == "Istanbul" for p in day2_pois)

    # Assert Day 3 and 4 POIs strictly belong to Ankara
    day3_pois = registry.filter_by_day(3)
    day4_pois = registry.filter_by_day(4)
    assert all(p.city == "Ankara" for p in day3_pois)
    assert all(p.city == "Ankara" for p in day4_pois)

    # Assert zero cross-contamination
    assert not any(p.city == "Ankara" for p in day1_pois + day2_pois)
    assert not any(p.city == "Istanbul" for p in day3_pois + day4_pois)
