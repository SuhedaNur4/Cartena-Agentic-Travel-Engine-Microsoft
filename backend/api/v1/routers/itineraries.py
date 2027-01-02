"""API Router: Itinerary CRUD and export endpoints."""

from __future__ import annotations

import dataclasses
import json
import logging
import re
from datetime import date
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.api.dependencies import (
    get_export_use_case,
    get_get_use_case,
    get_list_use_case,
    get_update_day_use_case,
    get_generate_use_case,
    get_mark_completed_use_case,
    get_resume_workflow_use_case,
    get_delete_itinerary_use_case,
    get_toggle_favorite_use_case,
)
from backend.api.schemas.requests import (
    ToggleFavoriteRequestDTO,
    MarkCompletedRequestDTO,
    ReplanRequestDTO,
    ResumeRequestDTO,
)
from backend.api.schemas.responses import (
    ActivityBlockDTO,
    ActivityStopDTO,
    DayDTO,
    ItineraryResponseDTO,
    ItinerarySummaryDTO,
    MealSuggestionDTO,
    RouteStopDTO,
)
from backend.application.use_cases.export_itinerary import ExportItineraryUseCase
from backend.application.use_cases.get_itinerary import GetItineraryUseCase
from backend.application.use_cases.list_itineraries import ListItinerariesUseCase
from backend.application.use_cases.update_day import UpdateDayUseCase
from backend.application.use_cases.generate_itinerary import GenerateItineraryUseCase
from backend.application.use_cases.toggle_favorite import ToggleFavoriteUseCase
from backend.application.use_cases.mark_completed import MarkCompletedUseCase
from backend.application.use_cases.resume_workflow import ResumeWorkflowUseCase
from backend.application.use_cases.delete_itinerary import DeleteItineraryUseCase
from backend.domain.models.itinerary import (
    ActivityBlock,
    Day,
    Itinerary,
    MealSuggestion,
)
from backend.domain.services.day_planner import FREE_TIME
from backend.domain.services.evening_rules import suits_evening
from backend.domain.services.travel import street_km, travel_minutes, travel_mode
from backend.domain.services.venue_grounding import venues_in_use
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)
router = APIRouter()


from pathlib import Path
from backend.domain.services.city import city_key
from backend.domain.services.closures import is_open
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.poi_normalizer import NormalizedPOI

_CANONICAL_PATH = Path(__file__).resolve().parents[3] / "data" / "canonical_pois.json"
_CANONICAL_REGISTRIES: dict[tuple[str, tuple[str, ...]], POIRegistry] = {}


@lru_cache(maxsize=1)
def _load_catalogue() -> dict[str, list[dict]]:
    return json.loads(_CANONICAL_PATH.read_text(encoding="utf-8"))


def _get_canonical_registry(city_name: str, on: date | None = None) -> POIRegistry | None:
    """Catalogue venues of a city, without those still closed on the given date (default: today)."""
    if not city_name:
        return None
    norm_city = city_key(city_name)
    try:
        entries = _load_catalogue().get(norm_city, [])
        closed = tuple(p["name"] for p in entries if not is_open(p, on))
        key = (norm_city, closed)
        if key not in _CANONICAL_REGISTRIES:
            _CANONICAL_REGISTRIES[key] = POIRegistry([
                NormalizedPOI(poi_id=str(i), **{k: v for k, v in p.items() if k != "opens_on"})
                for i, p in enumerate(entries) if p["name"] not in closed
            ])
        return _CANONICAL_REGISTRIES[key]
    except Exception:
        logger.exception("Venue catalogue could not be read for %s", norm_city)
        return None


def _extract_name_from_slot(loc: str, desc: str) -> str:
    raw = loc.strip() if loc and len(loc.strip()) >= 3 else ""
    if not raw and desc:
        d_clean = re.sub(r'^\s*(?:[0-2]?[0-9]:[0-5][0-9]\s*[\-\–\—]\s*[0-2]?[0-9]:[0-5][0-9])\s*[\:\-\–\—\s]*', '', desc)
        # A bare hyphen is part of the name ("Senso-ji"), not a separator
        raw = re.split(r'\s*[—–(~]|\s+-\s+', d_clean, maxsplit=1)[0].strip()

    if not raw:
        return ""

    # Keep apostrophes inside names ("Musée d'Orsay")
    name = re.sub(r"[*_\"`]|(?<!\w)'|'(?!\w)", '', raw).strip()
    name = re.sub(r'^(?:Visit|Explore|Discover|Tour|Walk through|Stroll along|Head to|Spend morning at|Spend afternoon at|Spend evening at|Check out|See|Stop by|Have breakfast at|Have lunch at|Have dinner at|Dine at|Eat at|Breakfast at|Lunch at|Dinner at)\s+', '', name, flags=re.IGNORECASE).strip()
    name = re.sub(r'^(?:the|le|la|les|l\'|der|die|das)\s+', '', name, flags=re.IGNORECASE).strip()

    # Split multi-entity conjunctions or comma pairs (e.g. "The Rocks, Darling Harbour" -> "The Rocks")
    if "," in name:
        first_seg = name.split(",")[0].strip()
        if len(first_seg) >= 3:
            name = first_seg
    if " and " in name.lower():
        first_seg = re.split(r'\s+and\s+', name, flags=re.IGNORECASE)[0].strip()
        if len(first_seg) >= 3:
            name = first_seg

    return name


def _block_to_dto(
    block: ActivityBlock,
    city_name: str = "",
    used_pois: set[str] | None = None,
    is_evening: bool = False,
    fill_blank: bool = True,
    on: date | None = None,
) -> ActivityBlockDTO:
    """Domain ActivityBlock -> DTO with coordinates attached for known venues."""
    from backend.domain.services.grounded_alternative_selector import (
        GroundedAlternativeSelector,
        is_generic_activity,
    )

    lat = getattr(block, "lat", None)
    lon = getattr(block, "lon", None)
    is_verified = getattr(block, "is_verified", False)
    location = getattr(block, "location", "")
    desc = block.description

    if used_pois is None:
        used_pois = set()

    reg = _get_canonical_registry(city_name, on)
    if reg and not is_verified and FREE_TIME not in desc:
        query = _extract_name_from_slot(location, desc)
        matched = None
        if query:
            # Same place only: a named venue is never swapped for another one.
            if not is_generic_activity(query):
                matched = reg.lookup_by_name(query)
        elif fill_blank:
            matched = GroundedAlternativeSelector.select_alternative(
                requested_name="landmark",
                target_sub_category="activity",
                available_pois=[
                    p for p in reg.pois
                    if not is_evening or suits_evening(p.name, p.category)
                ],
                used_pois=used_pois,
            )

        if matched:
            lat = matched.latitude
            lon = matched.longitude
            is_verified = True
            location = matched.name

    if location:
        used_pois.add(location.lower())

    filtered_transport = _filter_transport_suggestion(block.transport_suggestion, city_name)
    sanitized_desc = _sanitize_description(desc)

    return ActivityBlockDTO(
        description=sanitized_desc,
        location=location,
        why_recommended=block.why_recommended,
        duration_estimate=block.duration_estimate,
        cost_estimate=block.cost_estimate,
        reservation_needed=block.reservation_needed,
        transport_suggestion=filtered_transport,
        is_verified=is_verified,
        lat=lat,
        lon=lon,
        more_stops=[
            _block_to_dto(stop, city_name, used_pois, is_evening, fill_blank=False, on=on).model_dump()
            for stop in block.more_stops
        ],
    )


def _day_route(day: DayDTO) -> list[RouteStopDTO]:
    """Every place and restaurant of a day in the order of the visits, with the way between them."""
    parts = ("breakfast", "morning", "lunch", "afternoon", "evening", "dinner")
    route: list[RouteStopDTO] = []
    for part in parts:
        if part in ("breakfast", "lunch", "dinner"):
            name = getattr(day.meals, f"{part}_venue")
            # A restaurant that is not verified is on no map
            stops = [(name, getattr(day.meals, f"{part}_lat"), getattr(day.meals, f"{part}_lon"))]
            stops = [s for s in stops if s[0] and s[1] is not None]
        else:
            slot = getattr(day, part)
            stops = [
                (s.location.strip() or _extract_name_from_slot("", s.description), s.lat, s.lon)
                for s in (slot, *slot.more_stops)
            ]
            # Free time is not a place to look for on the map
            stops = [s for s in stops if s[0] and not s[0].startswith(FREE_TIME)]
        for name, lat, lon in stops:
            stop = RouteStopDTO(part=part, name=name, lat=lat, lon=lon)
            before = route[-1] if route else None
            if before and None not in (before.lat, before.lon, lat, lon):
                km = street_km(before.lat, before.lon, lat, lon)
                stop.km, stop.minutes, stop.mode = round(km, 1), travel_minutes(km), travel_mode(km)
            route.append(stop)
    return route


def _resolve_meal_venue(
    meals: MealSuggestion,
    meal: str,
    city_name: str,
    used_dining: set[str],
    fill_blank: bool = True,
    on: date | None = None,
) -> tuple[str, float | None, float | None]:
    """
    Returns (venue, lat, lon) for a meal. A named restaurant is only matched to
    itself; an empty venue tells the client that the name is unverified. Only a
    meal with no text at all is filled from the curated catalog.
    """
    from backend.domain.services.grounded_alternative_selector import (
        GroundedAlternativeSelector,
        is_generic_dining,
    )

    text = getattr(meals, meal) or ""
    venue = getattr(meals, f"{meal}_venue", "") or ""
    lat = getattr(meals, f"{meal}_lat", None)
    lon = getattr(meals, f"{meal}_lon", None)

    reg = _get_canonical_registry(city_name, on)
    if reg and lat is None:
        matched = None
        query = _extract_name_from_slot(venue, text)
        if query:
            if not is_generic_dining(query):
                matched = reg.lookup_by_name(query)
        elif fill_blank and not text.strip():
            matched = GroundedAlternativeSelector.select_alternative(
                requested_name="cafe" if meal == "breakfast" else "restaurant",
                target_sub_category="dining",
                available_pois=reg.pois,
                used_pois=used_dining,
            )
        if matched and matched.sub_category == "dining":
            venue, lat, lon = matched.name, matched.latitude, matched.longitude

    if venue:
        used_dining.add(venue.lower())
    return venue, lat, lon


_NUMBER = r"\d+(?:[.,]\d+)*"
_AMOUNT = (
    rf"~?\s*(?:[¥$€£₺]\s*~?\s*{_NUMBER}|{_NUMBER}\s*(?:[¥$€£₺]|(?:JPY|USD|EUR|GBP|AUD|TRY|KRW)\b))"
    r"(?:-cents?\b)?"
)
# "$10-15" is a range, but in "$17 - 2h" and "$20 - 3 temples" the second number is no price
_RANGE_END = (
    rf"{_NUMBER}(?![.,]?\d)(?![^\W\d_])(?!\s*(?:hrs?|hours?|mins?|minutes?|days?|nights?)\b)"
)
_RANGE = (
    rf"(?:\s*[-–]\s*{_AMOUNT}|[-–]{_RANGE_END}"
    rf"|\s*[-–]\s*{_RANGE_END}(?!\s+(?!(?:per|for|each|and|or)\b)[^\W\d_]))"
)
# An amount or range together with its unit, so that no "/person" is left behind
_PRICE = (
    rf"{_AMOUNT}{_RANGE}?"
    r"(?:\s*(?:/|per\b)\s*(?:person|pax|adult|night|day|ticket)\b)?"
)
_PRICE_LABEL = r"\b(?:(?:entrance|entry|admission)(?:\s+fees?)?|costs?|fares?|tickets?|prices?)\s*(?:is\b|are\b|of\b|:)?"
_PRICE_CLAIM = re.compile(rf"(?:{_PRICE_LABEL})?\s*{_PRICE}", re.IGNORECASE)


def _tidy_prices(text: str) -> str:
    """Writes prices one way: "$~10" and "~~$10" become "~$10"."""
    text = re.sub(r"([$€£¥₺₹])\s*~+\s*(?=\d)", r"~\1", text or "")
    return re.sub(r"~(?:\s*~)+", "~", text)


_PRICED = re.compile(_PRICE, re.IGNORECASE)
_IN_BRACKETS = re.compile(r"\([^()]*\)")
# What a sentence looks like once the figure is gone: "which costs around", "a fee of about."
_LEFT_HANGING = re.compile(
    r"\b(?:around|about|approximately|approx|costs?|costing|is|are|of|for|total|from)\s*"
    r"(?:[.,;!?]|$|(?:per|including|for|if|with|plus)\b)",
    re.IGNORECASE,
)


def _drop_priced_clauses(description: str) -> str:
    """
    Cuts a sentence before the clause that cannot stand without its price: "a palace; the
    entrance fee is around $20" ends after "a palace". Other prices are removed on their own.
    """
    def shorten(sentence: str) -> str:
        if not _PRICED.search(_IN_BRACKETS.sub("", sentence)):
            return sentence
        if not _LEFT_HANGING.search(_IN_BRACKETS.sub("", _PRICE_CLAIM.sub("", sentence))):
            return sentence
        kept = ""
        for clause in re.findall(r"[^,;]*(?:\([^()]*\)[^,;]*)*[,;]?", sentence):
            price = _PRICED.search(_IN_BRACKETS.sub(lambda m: " " * len(m.group()), clause))
            if price:
                # "Dinner by the river (~$20 for" was cut off: what precedes the bracket is whole
                before = clause[:price.start()]
                kept += before[:before.rfind("(")] if before.count("(") > before.count(")") else ""
                break
            kept += clause
        if kept.count("(") > kept.count(")"):
            kept = kept[:kept.rfind("(")]
        kept = kept.strip(" ,;")
        return f"{kept}." if kept and kept[-1] not in ".!?" else kept

    return "\n".join(
        " ".join(filter(None, map(shorten, re.split(r"(?<=[.!?])\s+", line))))
        for line in description.split("\n")
    )


def _sanitize_description(description: str) -> str:
    """
    Final quality gate: strips prices the model made up (¥2000, ~$15/person, 240 JPY,
    "entry fee: €20") from activity descriptions and keeps the rest of the text.
    """
    if not description:
        return ""

    text = _PRICE_CLAIM.sub("", _drop_priced_clauses(description))
    # Brackets that only held a price, and the commas next to it
    text = re.sub(r"\(\s*[,;]?\s+|\(\s*[,;]", "(", text)
    text = re.sub(r"\(\s*[-–](?:\s+|(?=\d+\s?(?:h|min)))", "(", text)
    text = re.sub(r"\s*[,;]\s*\)", ")", text)
    text = re.sub(r"\s*\(\s*\)", "", text)

    # Clean up double spaces and stray punctuation left by the removals
    text = re.sub(r'\s{2,}', ' ', text)
    text = re.sub(r'(?<=[a-zA-Z])\s*[,\.;:]\s*(?=[,\.;:])', '', text)
    text = re.sub(r'^[\s,\.;:\-\–\—]+', '', text)
    text = text.rstrip(" \n,;")

    return text


def _tidy_meal_text(text: str) -> str:
    """Tidies the prices of a meal and drops brackets that were never opened."""
    kept, open_brackets = [], 0
    for char in _tidy_prices(text):
        if char == ")" and not open_brackets:
            continue  # it was never opened
        open_brackets += (char == "(") - (char == ")")
        kept.append(char)
    return "".join(kept)


def _filter_transport_suggestion(suggestion: str, city_name: str) -> str:
    """
    Validates transport suggestions against verified city transit records.
    Suppresses hallucinated cards/passes and specific fabricated fares.
    If a city has verified data, returns only the generic card name (no hallucinated fares).
    If the city is NOT in city_transport.json, suppress any specific transit claims.
    Walk/taxi/bike are always safe.
    """
    if not suggestion:
        return ""

    cleaned = suggestion.strip()

    # Generic modes are always legitimate across any city
    GENERIC_SAFE_MODES = [
        "walk", "walking", "stroll", "on foot",
        "taxi", "rideshare", "uber", "cab",
        "bike", "bicycle", "cycling",
    ]
    if any(cleaned.lower().startswith(mode) for mode in GENERIC_SAFE_MODES):
        # Even for safe modes, strip specific price claims (e.g. "Walk 10 min — 240 JPY")
        cleaned = re.sub(
            r'(?:[¥\$€£₺]\s*[\d,]+|[\d,]+\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW))',
            '', cleaned, flags=re.IGNORECASE
        ).strip().rstrip('—–-').strip()
        return cleaned

    # Load verified city transport data
    global _CITY_TRANSPORT_DATA
    if _CITY_TRANSPORT_DATA is None and _CITY_TRANSPORT_PATH.exists():
        try:
            with open(_CITY_TRANSPORT_PATH, "r", encoding="utf-8") as f:
                _CITY_TRANSPORT_DATA = json.load(f)
        except Exception:
            _CITY_TRANSPORT_DATA = {}

    matched_city_data = None
    if _CITY_TRANSPORT_DATA and city_name:
        for k, v in _CITY_TRANSPORT_DATA.items():
            if k.lower() in city_name.lower() or city_name.lower() in k.lower():
                matched_city_data = v
                break

    # City NOT in verified database: suppress all specific transit claims
    if not matched_city_data:
        if re.search(r'\b(?:pass|card|ticket|metro|subway|tram|bus|train|line|ferry)\b', cleaned, re.IGNORECASE):
            return ""
        # Strip any price numbers from safe generic text
        cleaned = re.sub(r'[¥\$€£₺][\d,]+|[\d,]+\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW)', '', cleaned, flags=re.IGNORECASE).strip()
        return cleaned

    # City HAS verified data
    verified_card = (matched_city_data.get("transport_card") or "").lower()

    # Cross-city card hallucination detection
    KNOWN_CARDS_MAP = {
        "octopus": ["hong kong"],
        "oyster": ["london"],
        "suica": ["tokyo", "japan"],
        "pasmo": ["tokyo", "japan"],
        "navigo": ["paris"],
        "iarnród": ["dublin", "ireland"],
        "tarjeta multi": ["madrid"],
        "t-casual": ["barcelona"],
        "leap": ["dublin"],
        "taptapcap": ["edinburgh"],
        "icoca": ["kyoto", "osaka", "japan"],
        "opal": ["sydney"],
    }

    city_lower = city_name.lower()
    for card_kw, valid_cities in KNOWN_CARDS_MAP.items():
        if card_kw in cleaned.lower() and card_kw not in verified_card:
            if not any(vc in city_lower for vc in valid_cities):
                return ""

    # Strip hallucinated specific fares from the suggestion text (keep line/card name only)
    cleaned = re.sub(
        r'(?:[¥\$€£₺]\s*[\d,]+(?:[,\.][\d]+)?|[\d,]+(?:[,\.][\d]+)?\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW))\b',
        '', cleaned, flags=re.IGNORECASE
    )
    # Strip "~X per ride", "X single", etc.
    cleaned = re.sub(
        r'(?:~?\s*)?(?:\d+(?:\.\d+)?\s*(?:per\s+)?(?:ride|trip|journey|person|single|return|way))\b',
        '', cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip().rstrip('—–-,.').strip()

    return cleaned if cleaned else ""

    return cleaned


def _dto_to_block(dto: ActivityStopDTO) -> ActivityBlock:
    """DTO -> Domain ActivityBlock."""
    return ActivityBlock(
        description=dto.description,
        location=dto.location,
        why_recommended=dto.why_recommended,
        duration_estimate=dto.duration_estimate,
        cost_estimate=dto.cost_estimate,
        reservation_needed=dto.reservation_needed,
        transport_suggestion=dto.transport_suggestion,
        is_verified=dto.is_verified,
        lat=dto.lat,
        lon=dto.lon,
        more_stops=[_dto_to_block(stop) for stop in getattr(dto, "more_stops", ())],
    )


def _dto_to_day(dto: DayDTO) -> Day:
    """DTO -> Domain Day."""
    return Day(
        day_number=dto.day_number,
        title=dto.title,
        morning=_dto_to_block(dto.morning),
        afternoon=_dto_to_block(dto.afternoon),
        evening=_dto_to_block(dto.evening),
        meals=MealSuggestion(
            breakfast=dto.meals.breakfast,
            lunch=dto.meals.lunch,
            dinner=dto.meals.dinner,
            breakfast_venue=dto.meals.breakfast_venue,
            lunch_venue=dto.meals.lunch_venue,
            dinner_venue=dto.meals.dinner_venue,
            breakfast_lat=dto.meals.breakfast_lat,
            breakfast_lon=dto.meals.breakfast_lon,
            lunch_lat=dto.meals.lunch_lat,
            lunch_lon=dto.meals.lunch_lon,
            dinner_lat=dto.meals.dinner_lat,
            dinner_lon=dto.meals.dinner_lon,
        ),
        budget_estimate=dto.budget_estimate,
        tips=dto.tips,
        city=dto.city,
        local_transport=dto.local_transport,
    )


_CITY_TRANSPORT_PATH = Path(__file__).resolve().parents[3] / "data" / "city_transport.json"
_CITY_TRANSPORT_DATA: dict | None = None


def _get_city_transport_summary(city_name: str) -> str:
    global _CITY_TRANSPORT_DATA
    if not city_name:
        return ""
    if _CITY_TRANSPORT_DATA is None and _CITY_TRANSPORT_PATH.exists():
        try:
            with open(_CITY_TRANSPORT_PATH, "r", encoding="utf-8") as f:
                _CITY_TRANSPORT_DATA = json.load(f)
        except Exception:
            _CITY_TRANSPORT_DATA = {}
    if _CITY_TRANSPORT_DATA:
        for k, v in _CITY_TRANSPORT_DATA.items():
            if k.lower() in city_name.lower() or city_name.lower() in k.lower():
                card = v.get("transport_card", "")
                info = v.get("card_info", "")
                if card and info:
                    return f"{card}: {info}"
                elif card:
                    return f"Recommended transit pass: {card}"
    return ""


def _places_in_plan(itinerary: Itinerary) -> set[str]:
    """Lower-case catalogue names of the places that any slot of the plan already names."""
    slots = [
        ((day.city or itinerary.destination, itinerary.trip_request.date_of_day(day.day_number)), slot)
        for day in itinerary.days for slot in day.stops
    ]
    names = [_extract_name_from_slot(slot.location, slot.description) for _, slot in slots]
    if all(names):
        return set()  # No blank slot, so nothing will be filled in

    text = "\n".join(f"{slot.location}\n{slot.description}" for _, slot in slots).lower()
    places: set[str] = set()
    for city, on in {city_and_date for city_and_date, _ in slots}:
        pois = getattr(_get_canonical_registry(city, on), "pois", ())
        places |= venues_in_use(pois, names) | {p.name.lower() for p in pois if p.name.lower() in text}
    return places


def _to_dto(itinerary: Itinerary) -> ItineraryResponseDTO:
    travel_legs_dto = []
    if itinerary.trip_request.trip_context:
        from backend.api.schemas.requests import TravelLegDTO

        travel_legs_dto = [
            TravelLegDTO(
                from_destination=leg.from_destination,
                from_country=leg.from_country,
                to_destination=leg.to_destination,
                to_country=leg.to_country,
                transport_mode=leg.transport_mode,
                departure_airport=leg.departure_airport,
                arrival_airport=leg.arrival_airport,
            )
            for leg in itinerary.trip_request.trip_context.travel_legs
        ]

    days_dto = []
    used_dining_across_days: set[str] = set()
    used_activities_across_days = _places_in_plan(itinerary)

    for d in itinerary.days:
        day_city = getattr(d, "city", "") or itinerary.destination
        fill_blank = not d.venues_fixed
        on = itinerary.trip_request.date_of_day(d.day_number)
        
        # Attach coordinates of known restaurants to meals saved without a venue
        meal_venues = {
            m: _resolve_meal_venue(d.meals, m, day_city, used_dining_across_days, fill_blank, on)
            for m in ("breakfast", "lunch", "dinner")
        }

        loc_trans = getattr(d, "local_transport", "") or _get_city_transport_summary(day_city)

        days_dto.append(
            DayDTO(
                day_number=d.day_number,
                title=d.title,
                morning=_block_to_dto(d.morning, day_city, used_activities_across_days, fill_blank=fill_blank, on=on),
                afternoon=_block_to_dto(d.afternoon, day_city, used_activities_across_days, fill_blank=fill_blank, on=on),
                evening=_block_to_dto(
                    d.evening, day_city, used_activities_across_days, is_evening=True, fill_blank=fill_blank, on=on
                ),
                meals=MealSuggestionDTO(
                    breakfast=_tidy_meal_text(d.meals.breakfast),
                    lunch=_tidy_meal_text(d.meals.lunch),
                    dinner=_tidy_meal_text(d.meals.dinner),
                    breakfast_venue=meal_venues["breakfast"][0],
                    lunch_venue=meal_venues["lunch"][0],
                    dinner_venue=meal_venues["dinner"][0],
                    breakfast_lat=meal_venues["breakfast"][1],
                    breakfast_lon=meal_venues["breakfast"][2],
                    lunch_lat=meal_venues["lunch"][1],
                    lunch_lon=meal_venues["lunch"][2],
                    dinner_lat=meal_venues["dinner"][1],
                    dinner_lon=meal_venues["dinner"][2],
                ),
                budget_estimate=d.budget_estimate,
                tips=d.tips,
                city=day_city,
                local_transport=_tidy_prices(loc_trans),
            )
        )
        days_dto[-1].route = _day_route(days_dto[-1])

    return ItineraryResponseDTO(
        id=itinerary.id,
        destination=itinerary.destination,
        duration_days=itinerary.duration_days,
        budget=itinerary.trip_request.budget,
        start_date=(
            itinerary.trip_request.start_date.isoformat()
            if itinerary.trip_request.start_date
            else None
        ),
        interests=list(itinerary.trip_request.interests),
        notes=itinerary.trip_request.notes,
        model_used=itinerary.model_used,
        created_at=itinerary.created_at,
        day_count=len(itinerary.days),
        is_complete=itinerary.is_complete(),
        kb_miss=itinerary.kb_miss,
        is_favorite=itinerary.is_favorite,
        is_completed_trip=itinerary.is_completed_trip,
        travel_legs=travel_legs_dto,
        days=days_dto,
    )


@router.get(
    "/itineraries",
    response_model=list[ItinerarySummaryDTO],
    summary="List saved itineraries",
)
async def list_itineraries(
    limit: int = Query(default=100, ge=1, le=200),
    use_case: ListItinerariesUseCase = Depends(get_list_use_case),
) -> list[ItinerarySummaryDTO]:
    summaries = await use_case.execute(limit=limit)
    return [
        ItinerarySummaryDTO(
            id=s.id,
            destination=s.destination,
            duration_days=s.duration_days,
            budget=s.budget,
            model_used=s.model_used,
            created_at=s.created_at,
            day_count=s.day_count,
            is_favorite=s.is_favorite,
        )
        for s in summaries
    ]


@router.get(
    "/itineraries/{itinerary_id}",
    response_model=ItineraryResponseDTO,
    summary="Get a saved itinerary by ID",
)
async def get_itinerary(
    itinerary_id: str,
    use_case: GetItineraryUseCase = Depends(get_get_use_case),
) -> ItineraryResponseDTO:
    itinerary = await use_case.execute(itinerary_id)
    if not itinerary:
        raise HTTPException(
            status_code=404, detail=f"Itinerary '{itinerary_id}' not found."
        )
    return _to_dto(itinerary)


@router.get(
    "/itineraries/{itinerary_id}/export",
    summary="Export itinerary as Markdown, JSON, or print-ready HTML (PDF)",
)
async def export_itinerary(
    itinerary_id: str,
    fmt: Literal["json", "md", "html"] = Query(default="json"),
    use_case: ExportItineraryUseCase = Depends(get_export_use_case),
) -> Response:
    result = await use_case.execute(itinerary_id=itinerary_id, fmt=fmt)
    if not result:
        raise HTTPException(
            status_code=404, detail=f"Itinerary '{itinerary_id}' not found."
        )

    content, mime_type = result

    if fmt == "html":
        # Open inline so the browser renders it; user can File → Print → Save as PDF
        return Response(
            content=content.encode("utf-8"),
            media_type=mime_type,
            headers={
                "Content-Disposition": f'inline; filename="itinerary_{itinerary_id[:8]}.html"'
            },
        )

    ext = {"json": "json", "md": "md"}.get(fmt, fmt)
    filename = f"itinerary_{itinerary_id[:8]}.{ext}"
    return Response(
        content=content.encode("utf-8"),
        media_type=mime_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/itineraries/{itinerary_id}/toggle-favorite",
    summary="Toggle favorite status of an itinerary",
)
async def toggle_favorite(
    itinerary_id: str,
    body: ToggleFavoriteRequestDTO,
    use_case: ToggleFavoriteUseCase = Depends(get_toggle_favorite_use_case),
):
    success = await use_case.execute(itinerary_id, body.is_favorite)
    if not success:
        raise HTTPException(status_code=404, detail="Itinerary not found.")
    return {"success": True}


@router.post(
    "/itineraries/{itinerary_id}/mark-completed",
    summary="Mark an itinerary as completed (user actually went)",
)
async def mark_completed(
    itinerary_id: str,
    body: MarkCompletedRequestDTO,
    use_case: MarkCompletedUseCase = Depends(get_mark_completed_use_case),
):
    success = await use_case.execute(itinerary_id, body.is_completed)
    if not success:
        raise HTTPException(status_code=404, detail="Itinerary not found.")
    return {"success": True}


@router.delete(
    "/itineraries/{itinerary_id}",
    summary="Soft delete an itinerary",
)
async def delete_itinerary(
    itinerary_id: str,
    use_case: DeleteItineraryUseCase = Depends(get_delete_itinerary_use_case),
):
    success = await use_case.execute(itinerary_id)
    if not success:
        raise HTTPException(status_code=404, detail="Itinerary not found.")
    return {"success": True}


@router.post(
    "/workflows/{workflow_id}/resume",
    summary="Resume a paused workflow with user decision (HITL)",
)
@router.delete(
    "/workflows/{workflow_id}/resume",
    summary="Resume a paused workflow with user decision (HITL - legacy)",
    include_in_schema=False,
)
async def resume_workflow(
    workflow_id: str,
    request: ResumeRequestDTO,
    resume_use_case: ResumeWorkflowUseCase = Depends(get_resume_workflow_use_case),
) -> StreamingResponse:
    import json

    async def sse_generator():
        try:
            async for event in resume_use_case.execute(
                workflow_id, request.resolution_id
            ):
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except Exception as e:
            logger.exception("Error during resume workflow stream")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Internal Server Error'})}\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def _read_day(
    use_case: GetItineraryUseCase, itinerary_id: str, day_number: int
) -> dict | None:
    """A saved day in the form the client shows, the same as after a reload."""
    itinerary = await use_case.execute(itinerary_id)
    days = _to_dto(itinerary).days if itinerary else []
    return next((d.model_dump(mode="json") for d in days if d.day_number == day_number), None)


def _fix_shown_venues(itinerary: Itinerary) -> list[Day]:
    """
    Older plans have blank slots, which the client sees filled with venues the plan does not
    use yet. A change to one day would therefore change what the others show: this writes the
    shown venues into the blank slots, fixes them, and returns the days that had any.
    """
    changed = []
    for day, shown in zip(itinerary.days, _to_dto(itinerary).days):
        if day.venues_fixed:
            continue
        for slot in ("morning", "afternoon", "evening"):
            activity, dto = getattr(day, slot), getattr(shown, slot)
            if not _extract_name_from_slot(activity.location, activity.description):
                activity.location, activity.is_verified = dto.location, dto.is_verified
                activity.lat, activity.lon = dto.lat, dto.lon
                day.venues_fixed = True
        for meal in ("breakfast", "lunch", "dinner"):
            if not getattr(day.meals, f"{meal}_venue") and not getattr(day.meals, meal).strip():
                for field in ("venue", "lat", "lon"):
                    setattr(day.meals, f"{meal}_{field}", getattr(shown.meals, f"{meal}_{field}"))
                day.venues_fixed = True
        if day.venues_fixed:
            changed.append(day)
    return changed


def _as_shown(itinerary: Itinerary) -> Itinerary:
    """The plan with the venues the client shows; older plans have slots that are blank when saved."""
    shown_days = _to_dto(itinerary).days
    return dataclasses.replace(itinerary, days=[
        dataclasses.replace(_dto_to_day(shown), city=saved.city)
        for shown, saved in zip(shown_days, itinerary.days)
    ])


@router.put(
    "/itineraries/{itinerary_id}/days/{day_number}",
    summary="Update a specific day in an itinerary",
)
async def update_day(
    itinerary_id: str,
    day_number: int,
    day_dto: DayDTO,
    use_case: UpdateDayUseCase = Depends(get_update_day_use_case),
    get_itinerary_use_case: GetItineraryUseCase = Depends(get_get_use_case),
):
    if day_dto.day_number != day_number:
        raise HTTPException(
            status_code=400, detail="Day number in path does not match body."
        )

    saved = await get_itinerary_use_case.execute(itinerary_id)
    if saved and any(d.day_number == day_number for d in saved.days):
        await use_case.save_days(itinerary_id, _fix_shown_venues(saved))

    domain_day = _dto_to_day(day_dto)
    success = await use_case.execute(itinerary_id, domain_day)
    if not success:
        raise HTTPException(status_code=404, detail="Itinerary or day not found.")
    return {
        "success": True,
        "day": await _read_day(get_itinerary_use_case, itinerary_id, day_number),
    }


@router.post(
    "/itineraries/{itinerary_id}/days/{day_number}/regenerate",
    summary="Regenerate a specific day in an itinerary using State Graph",
)
async def regenerate_day(
    itinerary_id: str,
    day_number: int,
    request: ReplanRequestDTO,
    generate_use_case: GenerateItineraryUseCase = Depends(get_generate_use_case),
    get_itinerary_use_case: GetItineraryUseCase = Depends(get_get_use_case),
    update_day_use_case: UpdateDayUseCase = Depends(get_update_day_use_case),
) -> StreamingResponse:
    import json

    # We must fetch the original itinerary first
    original_itinerary = await get_itinerary_use_case.execute(itinerary_id)
    if not original_itinerary:
        raise HTTPException(status_code=404, detail="Itinerary not found")
    await update_day_use_case.save_days(itinerary_id, _fix_shown_venues(original_itinerary))

    async def sse_generator():
        try:
            async for event in generate_use_case.execute(
                request=original_itinerary.trip_request,
                planning_mode="PARTIAL",
                original_itinerary=_as_shown(original_itinerary),
                target_days=[day_number],
                user_replan_reason=request.reason,
            ):
                if event.get("type") == "done":
                    event["day"] = await _read_day(get_itinerary_use_case, itinerary_id, day_number)
                yield f"data: {json.dumps(event, default=str)}\n\n"
        except Exception as e:
            logger.exception("Error during regenerate day stream")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Internal Server Error'})}\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
