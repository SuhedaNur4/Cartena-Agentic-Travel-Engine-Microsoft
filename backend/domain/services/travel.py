"""Domain service: how far two stops of a day are apart and how to get from one to the other."""

from __future__ import annotations

from backend.domain.services.poi_processing import _haversine_km

# Streets are longer than the straight line
_DETOUR = 1.3
_WALKING_KMH = 4.8
WALKING_LIMIT_KM = 2.0
# City transport including the way to the stop and the wait
_RIDE_KMH = 18.0
_RIDE_WAIT_MINUTES = 12


# The middle of the Bosphorus from south to north. Its shores look close, but can only be
# reached by ferry, train or a road bridge.
_BOSPHORUS = (
    (40.95, 28.990), (41.00, 28.997), (41.02, 28.997), (41.04, 29.018), (41.045, 29.034),
    (41.075, 29.052), (41.085, 29.061), (41.11, 29.070), (41.13, 29.080), (41.17, 29.072), (41.23, 29.110),
)
_CROSSING_KM = 3.0


def _is_in_asian_istanbul(lat: float, lon: float) -> bool | None:
    """None outside Istanbul."""
    if not (_BOSPHORUS[0][0] <= lat <= _BOSPHORUS[-1][0] and 28.6 <= lon <= 29.5):
        return None
    for (south, west), (north, east) in zip(_BOSPHORUS, _BOSPHORUS[1:]):
        if lat <= north:
            return lon > west + (east - west) * (lat - south) / (north - south)
    return None


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight distance, with the detour to a crossing for places on both sides of the Bosphorus."""
    sides = {_is_in_asian_istanbul(lat1, lon1), _is_in_asian_istanbul(lat2, lon2)}
    return _haversine_km(lat1, lon1, lat2, lon2) + (_CROSSING_KM if sides == {True, False} else 0)


def street_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Estimated length of the way between two points."""
    return distance_km(lat1, lon1, lat2, lon2) * _DETOUR


def travel_mode(km: float) -> str:
    return "walk" if km <= WALKING_LIMIT_KM else "transit"


def travel_minutes(km: float) -> int:
    """Estimated minutes for the way, on foot or by city transport when it is too far to walk."""
    if travel_mode(km) == "walk":
        return max(1, round(km / _WALKING_KMH * 60))
    return round(_RIDE_WAIT_MINUTES + km / _RIDE_KMH * 60)
