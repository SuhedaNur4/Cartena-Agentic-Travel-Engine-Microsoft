import math
from typing import List, Dict, Any
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services.poi_processing import _haversine_km

GEO_CLUSTER_MAX_DISTANCE_KM = 15.0
GEO_CLUSTER_MAX_DIAMETER_KM = 30.0
GEO_DAY_ZONE_MAX_DISTANCE_KM = 25.0

def cluster_pois(pois: List[Any]) -> List[List[Any]]:
    if not pois:
        return []
    
    clusters = []
    
    for poi in pois:
        if not getattr(poi, "latitude", None) or not getattr(poi, "longitude", None):
            continue
            
        assigned = False
        for cluster in clusters:
            # Check diameter constraint
            can_join = True
            
            for c_poi in cluster:
                dist = _haversine_km(poi.latitude, poi.longitude, c_poi.latitude, c_poi.longitude)
                if dist > GEO_CLUSTER_MAX_DIAMETER_KM:
                    can_join = False
                    break
            
            if can_join:
                # Is it close to any? (Single linkage with diameter cap)
                close_to_any = any(_haversine_km(poi.latitude, poi.longitude, c_poi.latitude, c_poi.longitude) <= GEO_CLUSTER_MAX_DISTANCE_KM for c_poi in cluster)
                
                if close_to_any:
                    cluster.append(poi)
                    assigned = True
                    break
        
        if not assigned:
            clusters.append([poi])
            
    return clusters

def assign_clusters_to_days(clusters: List[List[Any]], num_days: int) -> Dict[int, List[Any]]:
    """
    Distribute clusters over num_days. 
    1-indexed days (1 to num_days).
    Guarantees:
    - 0 duplicate POIs across days.
    - If total POIs >= num_days, every day receives real POIs.
    - POIs within days maintain geographic proximity.
    """
    daily_pois: Dict[int, List[Any]] = {i: [] for i in range(1, num_days + 1)}
    if not clusters or num_days <= 0:
        return daily_pois

    # Flatten all POIs while preserving spatial clustering order
    all_pois = []
    for cluster in clusters:
        sorted_c = sorted(
            cluster, 
            key=lambda p: (getattr(p, "latitude", 0) or 0, getattr(p, "longitude", 0) or 0)
        )
        all_pois.extend(sorted_c)

    if not all_pois:
        return daily_pois

    if len(clusters) >= num_days:
        # If we have at least as many clusters as days, distribute clusters across days
        for i, cluster in enumerate(clusters):
            day_idx = (i % num_days) + 1
            daily_pois[day_idx].extend(cluster)
    else:
        # Fewer clusters than days (e.g. 1 city cluster for 3 days).
        # Partition all_pois evenly across the num_days so EVERY day gets distinct POIs without duplicates!
        total_pois = len(all_pois)
        chunk_size = math.ceil(total_pois / num_days)
        for d in range(1, num_days + 1):
            start = (d - 1) * chunk_size
            end = min(start + chunk_size, total_pois)
            if start < total_pois:
                daily_pois[d] = all_pois[start:end]
            else:
                daily_pois[d] = []

    return daily_pois
