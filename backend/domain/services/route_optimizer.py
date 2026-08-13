import math
import random
from dataclasses import replace
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock

def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

class RouteOptimizer:
    """
    Optimizes the geographic layout of an itinerary.
    """
    
    @classmethod
    def optimize(cls, itinerary: Itinerary) -> Itinerary:
        """
        Main entry point for optimizing the itinerary route.
        Performs:
        1. K-Means clustering for days in the same region.
        2. Intra-day TSP optimization for morning/afternoon/evening sequence.
        """
        if not itinerary.days:
            return itinerary

        new_days = list(itinerary.days)
        
        # 1. Group days into contiguous regions (cities)
        # Two days are in the same region if their center points are < 100km apart
        regions = []
        current_region = []
        
        for day in new_days:
            center = cls._get_day_center(day)
            if not center:
                # If a day has no coords, keep it in its own region to avoid messing it up
                if current_region:
                    regions.append(current_region)
                    current_region = []
                regions.append([day])
                continue
                
            if not current_region:
                current_region.append(day)
            else:
                prev_center = cls._get_day_center(current_region[-1])
                if prev_center and haversine(center[0], center[1], prev_center[0], prev_center[1]) < 100:
                    current_region.append(day)
                else:
                    regions.append(current_region)
                    current_region = [day]
                    
        if current_region:
            regions.append(current_region)
            
        optimized_days = []
        
        for region_days in regions:
            if len(region_days) > 1:
                region_days = cls._cluster_region(region_days)
            
            # 2. Intra-day optimization for each day
            for day in region_days:
                optimized_day = cls._optimize_day(day)
                optimized_days.append(optimized_day)
                
        return replace(itinerary, days=optimized_days)
        
    @classmethod
    def _get_day_center(cls, day: Day) -> tuple[float, float] | None:
        points = [p for p in (day.morning, day.afternoon, day.evening) if p.lat is not None and p.lon is not None]
        if not points:
            return None
        return (sum(p.lat for p in points) / len(points), sum(p.lon for p in points) / len(points))

    @classmethod
    def _cluster_region(cls, days: list[Day]) -> list[Day]:
        """
        Extracts all activities in these days, clusters them into K groups (K = len(days)),
        and assigns each group to a day.
        """
        # Extract all activities with their original slot index (to preserve some time logic if possible)
        all_activities = []
        for d in days:
            all_activities.extend([d.morning, d.afternoon, d.evening])
            
        # We need exactly 3 * len(days) activities. 
        # If some are missing lat/lon, clustering is hard.
        valid_activities = [a for a in all_activities if a.lat is not None and a.lon is not None]
        invalid_activities = [a for a in all_activities if a.lat is None or a.lon is None]
        
        K = len(days)
        
        if len(valid_activities) < K:
            return days # Not enough data to cluster
            
        # K-Means
        # 1. Initialize centroids randomly
        centroids = random.sample([(a.lat, a.lon) for a in valid_activities], K)
        clusters: list[list[ActivityBlock]] = [[] for _ in range(K)]
        
        for _ in range(10): # max iterations
            new_clusters = [[] for _ in range(K)]
            for a in valid_activities:
                # Find closest centroid
                best_k = 0
                best_dist = float('inf')
                for k in range(K):
                    d = haversine(a.lat, a.lon, centroids[k][0], centroids[k][1]) # type: ignore
                    if d < best_dist:
                        best_dist = d
                        best_k = k
                new_clusters[best_k].append(a)
                
            clusters = new_clusters
            
            # Update centroids
            for k in range(K):
                if clusters[k]:
                    centroids[k] = (
                        sum(a.lat for a in clusters[k]) / len(clusters[k]), # type: ignore
                        sum(a.lon for a in clusters[k]) / len(clusters[k])  # type: ignore
                    )
                    
        # Now we have K clusters of activities. 
        # But wait, we need EXACTLY 3 activities per day. 
        # K-means doesn't guarantee equal cluster sizes!
        # So we must balance the clusters.
        
        # Simple balancing: sort activities by distance to centroids and greedily assign 3 to each.
        balanced_clusters: list[list[ActivityBlock]] = [[] for _ in range(K)]
        unassigned = list(valid_activities)
        
        for k in range(K):
            while len(balanced_clusters[k]) < 3 and unassigned:
                # Find closest unassigned activity to this centroid
                closest = min(unassigned, key=lambda a: haversine(a.lat, a.lon, centroids[k][0], centroids[k][1])) # type: ignore
                balanced_clusters[k].append(closest)
                unassigned.remove(closest)
                
        # Fill any remaining spots with invalid activities
        for k in range(K):
            while len(balanced_clusters[k]) < 3 and invalid_activities:
                balanced_clusters[k].append(invalid_activities.pop(0))
                
        # If there are still empty spots or leftovers (shouldn't happen if we strictly had 3*K activities)
        # We just reconstruct the days
        new_days = []
        for i, d in enumerate(days):
            group = balanced_clusters[i]
            # group might have less than 3 if we were missing activities initially, pad with empty
            while len(group) < 3:
                group.append(ActivityBlock(description=""))
                
            new_day = replace(d,
                morning=group[0],
                afternoon=group[1],
                evening=group[2]
            )
            new_days.append(new_day)
            
        return new_days

    @classmethod
    def _optimize_day(cls, day: Day) -> Day:
        """
        Reorders morning, afternoon, evening to minimize distance (TSP brute force).
        """
        slots = [day.morning, day.afternoon, day.evening]
        
        # If any is missing coords, we can't reliably TSP, so just return
        if any(s.lat is None or s.lon is None for s in slots):
            return day
            
        import itertools
        perms = list(itertools.permutations(slots))
        
        best_perm = slots
        best_dist = float('inf')
        
        for perm in perms:
            dist = haversine(perm[0].lat, perm[0].lon, perm[1].lat, perm[1].lon) + \
                   haversine(perm[1].lat, perm[1].lon, perm[2].lat, perm[2].lon) # type: ignore
            if dist < best_dist:
                best_dist = dist
                best_perm = perm
                
        # To avoid swapping purely semantic things (like dinner to morning) 
        # unnecessarily, we only swap if it saves a significant amount of travel (e.g., > 3km)
        orig_dist = haversine(slots[0].lat, slots[0].lon, slots[1].lat, slots[1].lon) + \
                    haversine(slots[1].lat, slots[1].lon, slots[2].lat, slots[2].lon) # type: ignore
                    
        if orig_dist - best_dist > 3.0:
            return replace(day,
                morning=best_perm[0],
                afternoon=best_perm[1],
                evening=best_perm[2]
            )
            
        return day
