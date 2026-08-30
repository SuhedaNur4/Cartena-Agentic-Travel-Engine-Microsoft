import pytest
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services.geographic_clustering import cluster_pois, assign_clusters_to_days

def test_generic_clustering_no_chaining():
    # Test that diameter prevents A-B-C chaining over 30km
    # 1 degree of latitude is ~111km. 
    
    poi_a = DiscoveredPOI(name="A", latitude=36.0, longitude=30.0, category="nature", provider="test")
    # B is 0.15 degrees North (~16.6 km)
    poi_b = DiscoveredPOI(name="B", latitude=36.15, longitude=30.0, category="nature", provider="test")
    # C is 0.15 degrees North of B (~16.6 km from B, ~33.2 km from A)
    poi_c = DiscoveredPOI(name="C", latitude=36.3, longitude=30.0, category="nature", provider="test")
    
    clusters = cluster_pois([poi_a, poi_b, poi_c])
    
    # Should not be a single cluster because A and C are > 30km apart.
    assert len(clusters) > 1

def test_generic_day_assignment():
    # 3 clusters, 2 days
    poi_1 = DiscoveredPOI(name="Zone 1", latitude=36.0, longitude=30.0, category="test", provider="test")
    poi_2 = DiscoveredPOI(name="Zone 2", latitude=37.0, longitude=30.0, category="test", provider="test") # 111km away
    poi_3 = DiscoveredPOI(name="Zone 3", latitude=38.0, longitude=30.0, category="test", provider="test") # another 111km away
    
    clusters = [[poi_1], [poi_2], [poi_3]]
    
    # Try to assign to 2 days
    daily_pois = assign_clusters_to_days(clusters, 2)
    
    # Day 1 and Day 2 should both have at least one POI
    assert len(daily_pois[1]) > 0
    assert len(daily_pois[2]) > 0
    
    # Since they are distributed across 2 days:
    assert len(daily_pois[1]) >= 1
    assert len(daily_pois[2]) >= 1

def test_single_cluster_multi_day_partition_no_duplicates():
    # 6 POIs in 1 dense city cluster for a 3-day trip
    pois = [
        DiscoveredPOI(name=f"POI_{i}", latitude=36.88 + (i * 0.005), longitude=30.70 + (i * 0.005), category="culture", provider="test")
        for i in range(6)
    ]
    clusters = [pois] # 1 single cluster

    daily_pois = assign_clusters_to_days(clusters, 3)

    # 1. All 3 days must have POIs
    assert len(daily_pois[1]) == 2
    assert len(daily_pois[2]) == 2
    assert len(daily_pois[3]) == 2

    # 2. Absolutely 0 duplicate POIs across days
    all_assigned_names = [p.name for day_pois in daily_pois.values() for p in day_pois]
    assert len(all_assigned_names) == 6
    assert len(set(all_assigned_names)) == 6
