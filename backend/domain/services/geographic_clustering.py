import itertools
import math
from dataclasses import replace
from typing import List, Dict, Any, Set
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services.evening_rules import suits_evening
from backend.domain.services.poi_processing import _haversine_km
from backend.domain.services.travel import distance_km

GEO_CLUSTER_MAX_DISTANCE_KM = 15.0
GEO_CLUSTER_MAX_DIAMETER_KM = 30.0
GEO_DAY_ZONE_MAX_DISTANCE_KM = 25.0
MEALS_PER_DAY = 3
MIN_OFFERED_ACTIVITIES = 3
MAX_OFFERED_ACTIVITIES = 7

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

def assign_clusters_to_days(
    clusters: List[List[Any]], num_days: int, max_per_day: int | None = None
) -> Dict[int, List[Any]]:
    """
    Gives each of the 1-indexed days neighbouring places of one cluster, spread evenly.
    A cluster gets days in proportion to its size, so a few places far from the rest get a
    day of their own only on longer trips and are left out otherwise. No place is used twice.
    With max_per_day the first places of a cluster are kept, among them enough for the evening.
    """
    daily_pois: Dict[int, List[Any]] = {i: [] for i in range(1, num_days + 1)}
    if not clusters or num_days <= 0:
        return daily_pois

    days_of = [0] * len(clusters)
    for _ in range(num_days):
        neediest = max(range(len(clusters)), key=lambda i: len(clusters[i]) / (days_of[i] + 1))
        days_of[neediest] += 1

    groups = []
    for cluster, days in zip(clusters, days_of):
        if days:
            chosen = _choose_places(cluster, days, max_per_day) if max_per_day else cluster
            groups += _split_by_distance(chosen, days)
    for day, group in enumerate(groups, 1):
        daily_pois[day] = group
    return daily_pois

EVENING_PLACES_PER_DAY = 2
# Kilometres a day may gain in width to get a place that is open in the evening
_NO_EVENING_PLACE_KM = 3.0

def _suits_evening(poi: Any) -> bool:
    return suits_evening(poi.name, poi.category or "")

def _choose_places(places: List[Any], days: int, per_day: int) -> List[Any]:
    """The first places that fit into the days, among them the first ones for the evenings."""
    evening = [p for p in places if _suits_evening(p)][:EVENING_PLACES_PER_DAY * days]
    others = [p for p in places if p not in evening][:per_day * days - len(evening)]
    return [p for p in places if p in evening or p in others]

def _split_by_distance(places: List[Any], parts: int) -> List[List[Any]]:
    """
    Splits places into groups of equal size (give or take one) that lie close together:
    starting from strips of the map, places are exchanged as long as that shortens the days.
    """
    if parts == 1 or len(places) <= 1:
        return [list(places)] + [[] for _ in range(parts - 1)]

    count = len(places)
    distance = [
        [distance_km(a.latitude, a.longitude, b.latitude, b.longitude) for b in places] for a in places
    ]
    in_evening = [_suits_evening(p) for p in places]

    def cost(group: List[int]) -> float:
        width = sum(distance[a][b] for n, a in enumerate(group) for b in group[:n]) / max(1, len(group))
        return width + _NO_EVENING_PLACE_KM * (not any(in_evening[i] for i in group))

    def improve(groups: List[List[int]]) -> float:
        costs = [cost(g) for g in groups]
        improved = True
        while improved:
            improved = False
            for g, h in itertools.combinations(range(parts), 2):
                for i, j in itertools.product(range(len(groups[g])), range(len(groups[h]))):
                    groups[g][i], groups[h][j] = groups[h][j], groups[g][i]
                    new_g, new_h = cost(groups[g]), cost(groups[h])
                    if new_g + new_h < costs[g] + costs[h] - 1e-9:
                        costs[g], costs[h] = new_g, new_h
                        improved = True
                    else:
                        groups[g][i], groups[h][j] = groups[h][j], groups[g][i]
        return sum(costs)

    middle_lat = sum(p.latitude for p in places) / count
    middle_lon = sum(p.longitude for p in places) / count
    strips = (
        lambda i: (places[i].latitude, places[i].longitude),
        lambda i: (places[i].longitude, places[i].latitude),
        lambda i: math.atan2(places[i].latitude - middle_lat, places[i].longitude - middle_lon),
    )
    results = []
    for number, strip in enumerate(strips):
        order = sorted(range(count), key=strip)
        cuts = [round(k * count / parts) for k in range(parts + 1)]
        groups = [order[start:end] for start, end in zip(cuts, cuts[1:])]
        results.append((improve(groups), number, groups))
    best = min(results)[2]
    # The day with the best known place comes first
    ordered = sorted((sorted(g) for g in best), key=lambda g: g or [count])
    return [[places[i] for i in g] for g in ordered]

def share_out_dining(daily_pois: Dict[int, List[Any]], restaurants: List[Any]) -> Dict[int, List[Any]]:
    """Adds each restaurant to the day whose places are closest, then evens out the numbers."""
    shared = {day: list(places) for day, places in daily_pois.items()}
    planned = {day: places for day, places in daily_pois.items() if places} or daily_pois
    for poi in restaurants:
        shared[min(planned, key=lambda day: distance_to_places(poi, planned[day]))].append(poi)
    return balance_dining(shared)

def distance_to_places(poi: Any, places: List[Any]) -> float:
    """Distance to the closest of the given places; 0 when there are none."""
    return min(
        (distance_km(poi.latitude, poi.longitude, p.latitude, p.longitude) for p in places),
        default=0.0,
    )

def is_cafe(poi: Any) -> bool:
    return poi.sub_category == "dining" and "cafe" in (poi.category or "")

def balance_dining(daily_pois: Dict[int, List[Any]], meals_per_day: int = MEALS_PER_DAY) -> Dict[int, List[Any]]:
    """
    Moves restaurants from days with many to nearby days with fewer than meals_per_day.
    Clustering looks only at location, so a day could get five restaurants and the next
    one none; the LLM then invents names for the meals it has no candidates for.
    """
    balanced = {day: list(pois) for day, pois in daily_pois.items()}

    def dining(day: int) -> List[Any]:
        return [p for p in balanced[day] if p.sub_category == "dining"]

    while True:
        moves = [
            (len(dining(receiver)), -len(dining(donor)), distance_to_places(poi, balanced[receiver]), donor, receiver, i)
            for receiver in balanced
            if len(dining(receiver)) < meals_per_day
            for donor in balanced
            if len(dining(donor)) - len(dining(receiver)) >= 2
            for i, poi in enumerate(balanced[donor])
            if poi.sub_category == "dining"
            and distance_to_places(poi, balanced[receiver]) <= GEO_CLUSTER_MAX_DISTANCE_KM
        ]
        if not moves:
            break
        *_, donor, receiver, index = min(moves)
        balanced[receiver].append(balanced[donor].pop(index))

    _spread_cafes(balanced)
    return balanced

def _spread_cafes(daily_pois: Dict[int, List[Any]]) -> None:
    """Swaps restaurants so that days without a cafe get one for breakfast."""
    for receiver, places in daily_pois.items():
        restaurants = [p for p in places if p.sub_category == "dining"]
        if not restaurants or any(is_cafe(p) for p in restaurants):
            continue
        swaps = [
            (distance_to_places(cafe, places), donor, i)
            for donor, donor_places in daily_pois.items()
            if sum(map(is_cafe, donor_places)) >= 2
            for i, cafe in enumerate(donor_places)
            if is_cafe(cafe) and distance_to_places(cafe, places) <= GEO_CLUSTER_MAX_DISTANCE_KM
        ]
        if not swaps:
            continue
        _, donor, index = min(swaps)
        given = min(restaurants, key=lambda p: distance_to_places(p, daily_pois[donor]))
        cafe = daily_pois[donor][index]
        daily_pois[donor][index] = given
        places[places.index(given)] = cafe

def renew_day(pois: List[Any], day: int, kept: Set[str], replaced: Set[str]) -> List[Any]:
    """
    Chooses the venues offered for a day that is planned again: nearby ones the trip does
    not use yet, then the day's old ones if too few are left. Never one of another day.
    `kept` and `replaced` are the lower-case names on the other days and on the old day.
    """
    area = [p for p in pois if p.day == day]
    nearby = sorted(
        (
            p for p in pois
            if p.name.lower() not in kept and distance_to_places(p, area) <= GEO_CLUSTER_MAX_DISTANCE_KM
        ),
        key=lambda p: (p.name.lower() in replaced, distance_to_places(p, area)),
    )
    restaurants = [p for p in nearby if p.sub_category == "dining"]
    activities = [p for p in nearby if p.sub_category != "dining"]
    fresh = [p for p in activities if p.name.lower() not in replaced]
    if len(fresh) >= MIN_OFFERED_ACTIVITIES:
        activities = _choose_places(fresh, 1, MAX_OFFERED_ACTIVITIES)
    else:
        activities = activities[:MIN_OFFERED_ACTIVITIES]

    breakfast = [p for p in restaurants if is_cafe(p) and p.name.lower() not in replaced][:1]
    others = sorted(
        (p for p in restaurants if p not in breakfast),
        key=lambda p: (p.name.lower() in replaced, is_cafe(p)),
    )
    offered = [
        *activities,
        *breakfast,
        *others[:MEALS_PER_DAY - len(breakfast)],
    ]
    # Without a day a venue is still recognised by name, but no longer offered
    rest = [replace(p, day=None) if p.day == day else p for p in pois if p not in offered]
    return [replace(p, day=day) for p in offered] + rest
