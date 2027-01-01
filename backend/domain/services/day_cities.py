"""Domain service: finds the city of the days in plans that were saved without one."""

from __future__ import annotations

import re

from backend.domain.models.itinerary import Day
from backend.domain.models.trip_request import TripRequest
from backend.domain.services.city import city_key, fold_text, spellings


def fill_day_cities(days: list[Day], request: TripRequest) -> None:
    """
    Sets the city of each day that has none, for a trip with several stops.

    What the day itself says comes first, as the models did not always keep to the allocation.
    A day that names no stop continues where the day before was.
    """
    stops = _stops(request)
    if len(stops) < 2 or all(day.city for day in days):
        return

    named = {day.day_number: day.city or _named_stop(day, stops) for day in days}
    allocated = [stop for stop in stops for _ in range(request.allocations.get(stop, 0))]
    current = ""
    for index, day in enumerate(days):
        current = named[day.day_number] or current
        planned = allocated[index] if index < len(allocated) else ""
        day.city = current or planned or stops[0]


def _stops(request: TripRequest) -> list[str]:
    if len(request.destinations) > 1:
        return list(request.destinations)
    # "Tokyo, Osaka, Kyoto" typed as one destination; two parts are a place and its country
    parts = [part.strip() for part in request.destinations[0].split(",") if part.strip()]
    return parts if len(parts) > 2 else []


def _named_stop(day: Day, stops: list[str]) -> str:
    """The stop named in the title, else the one the activities name most often."""
    slots = day.stops
    for text in (day.title, "\n".join(f"{slot.location}\n{slot.description}" for slot in slots)):
        folded = fold_text(text)
        counts = {stop: _mentions(stop, folded) for stop in stops}
        best = max(stops, key=counts.__getitem__)
        if counts[best]:
            return best
    return ""


def _mentions(stop: str, folded_text: str) -> int:
    names = "|".join(re.escape(name) for name in spellings(city_key(stop)))
    return len(re.findall(rf"\b(?:{names})\b", folded_text))
