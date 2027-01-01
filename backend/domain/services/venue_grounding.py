"""
Domain service: ties the places an itinerary names to verified venues.

Known venues get their real name and coordinates, repeats and empty slots get another
verified venue, and names that cannot be verified never carry a badge or coordinates.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import timedelta

from backend.domain.models.itinerary import ActivityBlock, Day, Itinerary
from backend.domain.services.evening_rules import is_closed_in_evening, suits_evening
from backend.domain.services.geographic_clustering import is_cafe
from backend.domain.services.grounded_alternative_selector import (
    GroundedAlternativeSelector,
    is_address_fragment,
    is_generic_dining,
    sanitize_dining_notes,
)
from backend.domain.services.poi_processing import _haversine_km
from backend.domain.services.poi_registry import POIRegistry, normalize_poi_name

MEALS = ("breakfast", "lunch", "dinner")
NEARBY_KM = 5.0

# Venue keyword -> (weekday it is closed on, day name)
KNOWN_CLOSED_DAYS = {
    "louvre": (1, "Tuesday"),
    "orsay": (0, "Monday"),
    "pompidou": (1, "Tuesday"),
    "vatican": (6, "Sunday"),
    "uffizi": (0, "Monday"),
    "borghese": (0, "Monday"),
}

# Separates a venue name from its notes. A bare hyphen is not a separator:
# it is part of names such as "Senso-ji" or "Saint-Germain".
_NAME_END = re.compile(r"\s*[—–(~]|\s+-\s+")
_NOTES_START = re.compile(r"\s*[—–]\s*|\s+-\s+")
_TIME_RANGE = re.compile(r"^\s*(\d{1,2}:\d{2}\s*[-–—]\s*\d{1,2}:\d{2})")
_START_TIME = re.compile(r"^\s*(\d{1,2}):\d{2}(?:\s*[-–—]\s*\d{1,2}:\d{2})?")
_DEFAULT_SLOT_TIMES = ("09:00 - 12:00", "13:30 - 17:00", "18:30 - 21:00")


def _fill_activity(act: ActivityBlock, poi, slot_index: int) -> None:
    """
    Points an empty or repeated slot at a verified venue. The text is rebuilt so
    that no detail of a previous venue is attributed to the new one.
    """
    time_match = _TIME_RANGE.match(act.description or "")
    slot_time = time_match.group(1) if time_match else _DEFAULT_SLOT_TIMES[slot_index]
    act.description = f"{slot_time} — {poi.name} — Visit and explore."
    act.why_recommended = ""
    act.duration_estimate = ""
    act.cost_estimate = ""
    act.transport_suggestion = ""
    act.reservation_needed = False
    _ground_activity(act, poi)


def _ground_activity(act: ActivityBlock, poi) -> None:
    act.is_verified = True
    act.lat = poi.latitude
    act.lon = poi.longitude
    act.location = poi.name


def _split_time(description: str) -> tuple[str, str]:
    """The leading time of an activity text (may be empty) and the rest of the text."""
    match = _START_TIME.match(description or "")
    return (match.group(0), description[match.end():]) if match else ("", (description or "").lstrip())


def _with_time(time: str, text: str) -> str:
    if not time:
        return text.lstrip(" \t—–-:")
    return f"{time}{text}" if text[:1] in tuple(" \t—–-:") else f"{time} — {text}"


def _swap_with_evening(day: Day, slot: str) -> None:
    """Exchanges the evening activity with another slot; times stay with the slot."""
    other, evening = getattr(day, slot), day.evening
    other_time, other_text = _split_time(other.description)
    evening_time, evening_text = _split_time(evening.description)
    other.description = _with_time(evening_time, other_text)
    evening.description = _with_time(other_time, evening_text)
    setattr(day, slot, evening)
    day.evening = other


def _pick_restaurant(restaurants: list, day_number: int, meal: str, used: set[str]):
    """First unused restaurant: this day's before other days', cafes only for breakfast."""
    free = [p for p in restaurants if p.name.lower() not in used]
    return min(
        free, key=lambda p: (p.day != day_number, is_cafe(p) != (meal == "breakfast")), default=None
    )


def _set_meal_venue(meals, meal: str, poi) -> None:
    """Attaches a verified venue to a meal; None marks the meal as unverified."""
    setattr(meals, f"{meal}_venue", poi.name if poi else "")
    setattr(meals, f"{meal}_lat", poi.latitude if poi else None)
    setattr(meals, f"{meal}_lon", poi.longitude if poi else None)


def _strip_article(name: str) -> str:
    return re.sub(r"^(?:the|le|la|les|l'|der|die|das)\s+", '', name, flags=re.IGNORECASE).strip()


def _activity_name(location: str, description: str) -> str:
    """The venue an activity is about: its location, or the first name in its text."""
    if location and len(location.strip()) >= 3:
        raw = location.strip()
    elif description:
        # Strip leading time patterns like 09:00 - 12:00 or 09:00-12:00
        without_time = re.sub(r'^\s*(?:[0-2]?[0-9]:[0-5][0-9]\s*[\-\–\—]\s*[0-2]?[0-9]:[0-5][0-9])\s*[\:\-\–\—\s]*', '', description)
        raw = _NAME_END.split(without_time, maxsplit=1)[0].strip()
    else:
        raw = ""
    # Keep apostrophes inside names ("Musée d'Orsay")
    name = re.sub(r"[*_\"`]|(?<!\w)'|'(?!\w)", '', raw).strip()
    name = re.sub(r'^(?:Visit|Explore|Discover|Tour|Walk through|Stroll along|Head to|Spend morning at|Spend afternoon at|Spend evening at|Check out|See|Stop by)\s+', '', name, flags=re.IGNORECASE).strip()
    return _strip_article(name)


def _clean_meal_text(meal_text: str) -> str:
    return re.sub(r'[\*\_\"\`]', '', meal_text or "").strip()


def _meal_name(meal_text: str) -> str:
    """The restaurant a meal is about, without its notes and lead-in words."""
    name = _NAME_END.split(_clean_meal_text(meal_text), maxsplit=1)[0].strip()
    name = re.sub(r'^(?:Have breakfast at|Have lunch at|Have dinner at|Dine at|Eat at|Breakfast at|Lunch at|Dinner at|Grab a bite at|Enjoy breakfast at|Enjoy lunch at|Enjoy dinner at)\s+', '', name, flags=re.IGNORECASE).strip()
    return _strip_article(name)


def venue_names(days: Iterable[Day]) -> list[str]:
    """The names of all places and restaurants these days use."""
    names = [
        name
        for d in days
        for name in (
            *(_activity_name(a.location, a.description) for a in d.stops),
            *(getattr(d.meals, f"{meal}_venue") or _meal_name(getattr(d.meals, meal)) for meal in MEALS),
        )
    ]
    return [n for n in names if n]


def known_venues(registry, names: Iterable[str]) -> set[str]:
    """Lower-case registry names of the venues that these names refer to."""
    if not registry:
        return set()
    matches = [registry.lookup_by_name(n) for n in names if len(n) >= 3 and not is_address_fragment(n)]
    return {match.name.lower() for match in matches if match}


def venues_in_use(pois: Iterable, names: Iterable[str]) -> set[str]:
    """
    Lower-case names of all venues that one of these names may refer to. Unlike
    known_venues this finds both entries of a place that is listed under two names.
    """
    names = [n for n in dict.fromkeys(names) if len(n) >= 3 and not is_address_fragment(n)]
    return {
        p.name.lower() for p in pois
        if any(POIRegistry([p]).lookup_by_name(n) for n in names)
    }


class VenueGrounder:
    """Grounds one itinerary in place. Remembers which venues the trip already uses."""

    def __init__(
        self,
        itinerary: Itinerary,
        registry,
        repeated_meals: set[tuple[int, str]],
        venues_on_other_days: Iterable[str] = (),
        venues_of_replaced_day: Iterable[str] = (),
        planned_days: Iterable[int] = (),
    ) -> None:
        self._itinerary = itinerary
        self._registry = registry
        self._repeated_meals = repeated_meals
        self._planned_days = set(planned_days)
        # Days of the trip that are not part of this itinerary already use these
        used_elsewhere = venues_in_use(registry or (), venues_on_other_days)
        # A regenerated day should bring something new; its old venues are a last resort
        self._avoided = venues_in_use(registry or (), venues_of_replaced_day)
        self._names_before = {normalize_poi_name(n) for n in (*venues_on_other_days, *venues_of_replaced_day)}
        self._used_activities: set[str] = set(used_elsewhere)
        self._used_dining: set[str] = set(used_elsewhere)
        self._meal_venues: set[str] = set()
        self._reserved = self._names_in_plan()
        self._warnings: list[str] = []

    def ground(self) -> list[str]:
        """Grounds every day and returns the warnings about what was changed or not found."""
        for day in self._itinerary.days:
            pois = self._pois_for(day)
            if day.day_number in self._planned_days:
                # day_planner chose these places and restaurants; they are unique and fit their time
                self._used_activities.update(a.location.lower() for a in day.stops if a.location)
            else:
                self._ground_activities(day, pois)
                self._open_the_evening(day, pois)
                self._ground_meals(day, [p for p in pois if p.sub_category == "dining"])
            self._note_closed_days(day)
        return self._warnings

    def _lookup(self, name: str):
        return self._registry.lookup_by_name(name) if self._registry else None

    def _names_in_plan(self) -> set[str]:
        """
        Venues the plan names anywhere are reserved, so that filling an empty slot
        never takes a place the model chose for a later one.
        """
        days = self._itinerary.days
        self._meal_venues = known_venues(
            self._registry, (_meal_name(getattr(d.meals, meal)) for d in days for meal in MEALS)
        )
        return self._meal_venues | known_venues(
            self._registry,
            (
                _activity_name(a.location, a.description)
                for d in days
                for a in d.stops
            ),
        )

    def _pois_for(self, day: Day) -> list:
        """This day's venues, then those of other days in the same city, never another stop's."""
        if not self._registry:
            return []
        same_city_days = {d.day_number for d in self._itinerary.days if d.city == day.city}
        today = [p for p in self._registry.pois if p.day == day.day_number]
        # Venues without a day belong to the city they were found for
        cities = {p.canonical_place_id for p in self._registry.pois if p.day in same_city_days}
        return today + [
            p for p in self._registry.pois
            if p.day in same_city_days - {day.day_number}
            or (p.day is None and (not cities or p.canonical_place_id in cities))
        ]

    # ── Activities ────────────────────────────────────────────────────────────

    def _pick_activity(self, candidates: list, name: str = "landmark", description: str = ""):
        """An unused venue like the named one. A regenerated day takes any new one before an old one."""
        def similar(used: set[str]):
            return GroundedAlternativeSelector.select_alternative(
                requested_name=name,
                slot_description=description,
                target_sub_category="activity",
                available_pois=candidates,
                used_pois=used,
            )

        taken = self._used_activities | self._reserved
        if not self._names_before:
            return similar(taken)
        not_new = taken | self._avoided
        any_new = (p for p in candidates if p.sub_category != "dining" and p.name.lower() not in not_new)
        return similar(not_new) or next(any_new, None) or similar(taken)

    def _ground_activities(self, day: Day, pois: list) -> None:
        """Verifies named venues; fills only empty or repeated slots."""
        for slot_index, act in enumerate((day.morning, day.afternoon, day.evening)):
            name = _activity_name(act.location, act.description)
            has_name = len(name) >= 3 and not is_address_fragment(name)

            act.is_verified = False
            act.lat = None
            act.lon = None

            matched = self._lookup(name) if has_name else None
            # A restaurant that already serves a meal of the trip is no activity on top
            is_meal = (
                matched is not None
                and matched.sub_category == "dining"
                and matched.name.lower() in self._meal_venues
            )
            taken = self._used_activities | self._avoided
            if matched and not is_meal and matched.name.lower() not in taken:
                _ground_activity(act, matched)
                self._used_activities.add(matched.name.lower())
                continue

            if has_name and not matched and normalize_poi_name(name) not in self._names_before:
                # A named venue we cannot verify stays as written. Replacing it would
                # put a verified badge on a place the text does not describe.
                act.location = ""
                self._warnings.append(
                    f"[UNVERIFIED_VENUE Day {day.day_number}] Venue '{name}' unverified."
                )
                continue

            candidates = pois
            if act is day.evening:
                candidates = [p for p in pois if not is_closed_in_evening(p.name, p.category)]
            if is_meal:
                # Stay near the restaurant that is replaced, so the day's route holds
                candidates = [
                    p for p in candidates
                    if _haversine_km(p.latitude, p.longitude, matched.latitude, matched.longitude) <= NEARBY_KM
                ]
            alternative = (
                self._pick_activity(candidates, matched.name, act.description or "")
                if matched and not is_meal
                else self._pick_activity(candidates)
            )
            if alternative:
                _fill_activity(act, alternative, slot_index)
                self._used_activities.add(alternative.name.lower())
            elif matched:
                # Repeated, but still a real place with real coordinates.
                _ground_activity(act, matched)
                self._used_activities.add(matched.name.lower())
            else:
                act.location = ""

    def _name_and_category(self, act: ActivityBlock) -> tuple[str, str]:
        # The text may name more than the matched venue ("Bazaar and Palace")
        name = f"{act.location} {_activity_name('', act.description)}".strip()
        poi = self._lookup(act.location) if act.location else None
        return name, (poi.category or "") if poi else ""

    def _open_the_evening(self, day: Day, pois: list) -> None:
        """Museums, palaces and covered bazaars are closed in the evening: swap, replace or warn."""
        start = _START_TIME.match(day.evening.description or "")
        name, category = self._name_and_category(day.evening)
        if start and int(start.group(1)) < 17:
            return
        if not is_closed_in_evening(name, category, day.evening.description or ""):
            return

        shown_name = day.evening.location or name
        swap_slot = next(
            (s for s in ("afternoon", "morning") if suits_evening(*self._name_and_category(getattr(day, s)))),
            None,
        )
        alternative = None if swap_slot else self._pick_activity(
            [p for p in pois if suits_evening(p.name, p.category)]
        )
        if swap_slot:
            _swap_with_evening(day, swap_slot)
        elif alternative:
            _fill_activity(day.evening, alternative, 2)
            self._used_activities.add(alternative.name.lower())
        else:
            note = f"Note: {shown_name} is usually closed in the evening. Check opening hours or visit earlier."
            if note not in day.tips:
                day.tips.append(note)
        self._warnings.append(
            f"[OPENING_HOURS Day {day.day_number}] {shown_name} is usually closed in the evening."
        )

    def _note_closed_days(self, day: Day) -> None:
        start_date = self._itinerary.trip_request.start_date
        if not start_date:
            return
        weekday = (start_date + timedelta(days=day.day_number - 1)).weekday()
        for act in day.stops:
            for keyword, (closed_day, day_name) in KNOWN_CLOSED_DAYS.items():
                if keyword in (act.location or "").lower() and weekday == closed_day:
                    closed = f"{act.location} is typically closed on {day_name}s."
                    self._warnings.append(f"[OPENING_HOURS Day {day.day_number}] {closed}")
                    note = f"Note: {closed} Confirm opening hours in advance."
                    if note not in day.tips:
                        day.tips.append(note)

    # ── Meals ─────────────────────────────────────────────────────────────────

    def _ground_meals(self, day: Day, restaurants: list) -> None:
        """Verifies named restaurants; replaces placeholders, repeats and unknown names."""
        for meal in MEALS:
            text = _clean_meal_text(getattr(day.meals, meal))
            name = _meal_name(text)
            parts = _NOTES_START.split(text, maxsplit=1)
            notes = sanitize_dining_notes(parts[1]) if len(parts) > 1 else ""

            is_placeholder = not name or is_address_fragment(name) or is_generic_dining(name)
            matched = None if is_placeholder else self._lookup(name)
            if matched and matched.sub_category != "dining":
                matched = None

            is_free = matched is not None and matched.name.lower() not in self._used_dining
            if is_free and matched.name.lower() not in self._avoided:
                self._set_meal(day, meal, matched, f"{matched.name} — {notes}" if notes else matched.name)
                continue

            # The LLM was given restaurants for this trip; an unknown name is replaced by
            # one of them. Its notes described the other place, so they are dropped too.
            taken = self._used_dining | self._reserved
            alternative = _pick_restaurant(restaurants, day.day_number, meal, taken | self._avoided)
            if not alternative and is_free:
                alternative = matched  # nothing new is left: better the old one than none
            alternative = alternative or _pick_restaurant(restaurants, day.day_number, meal, taken)
            is_unknown = not is_placeholder and not matched
            warning = f"[UNVERIFIED_VENUE Day {day.day_number}] {meal.capitalize()} venue '{name}'"
            if alternative:
                if is_unknown:
                    self._warnings.append(f"{warning} replaced with '{alternative.name}'.")
                self._set_meal(day, meal, alternative, alternative.name)
            elif matched:
                # Nothing left to replace the repeat with. Its text described the
                # repeated place, so it is dropped as well.
                self._set_meal(day, meal, None, f"Local restaurant in {day.city}" if day.city else "Local restaurant")
            elif is_placeholder:
                self._set_meal(day, meal, None, notes)
            else:
                # Keep the restaurant the model named; an empty venue marks it unverified.
                self._set_meal(day, meal, None, text)
                if (day.day_number, meal) not in self._repeated_meals:
                    self._warnings.append(f"{warning} unverified.")

    def _set_meal(self, day: Day, meal: str, venue, text: str) -> None:
        _set_meal_venue(day.meals, meal, venue)
        setattr(day.meals, meal, text)
        if venue:
            self._used_dining.add(venue.name.lower())
