"""API Router: Itinerary CRUD and export endpoints."""

from __future__ import annotations

import json
import logging
import re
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
    DayDTO,
    ItineraryResponseDTO,
    ItinerarySummaryDTO,
    MealSuggestionDTO,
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
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)
router = APIRouter()


from pathlib import Path
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.poi_normalizer import NormalizedPOI

_CANONICAL_PATH = Path(__file__).resolve().parents[3] / "data" / "canonical_pois.json"
_CANONICAL_REGISTRIES: dict[str, POIRegistry] = {}


def _get_canonical_registry(city_name: str) -> POIRegistry | None:
    if not city_name:
        return None
    norm_city = city_name.lower().split(",")[0].strip()
    if norm_city in _CANONICAL_REGISTRIES:
        return _CANONICAL_REGISTRIES[norm_city]
    if _CANONICAL_PATH.exists():
        try:
            with open(_CANONICAL_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            pois_list = []
            if norm_city in data:
                pois_list = [NormalizedPOI(poi_id=str(i), **p) for i, p in enumerate(data[norm_city])]
            reg = POIRegistry(pois_list)
            _CANONICAL_REGISTRIES[norm_city] = reg
            return reg
        except Exception:
            pass
    return None


def _extract_name_from_slot(loc: str, desc: str) -> str:
    raw = loc.strip() if loc and len(loc.strip()) >= 3 else ""
    if not raw and desc:
        d_clean = re.sub(r'^\s*(?:[0-2]?[0-9]:[0-5][0-9]\s*[\-\–\—]\s*[0-2]?[0-9]:[0-5][0-9])\s*[\:\-\–\—\s]*', '', desc)
        parts = re.split(r'[\—\–\-\(\~]', d_clean)
        raw = parts[0].strip() if parts else ""
    
    if not raw:
        return ""

    name = re.sub(r'[\*\_\"\'\`]', '', raw).strip()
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
) -> ActivityBlockDTO:
    """Domain ActivityBlock -> DTO with strict category-compatible, trip-unique POI resolver."""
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

    if city_name:
        reg = _get_canonical_registry(city_name)
        if reg:
            query = _extract_name_from_slot(location, block.description)
            matched = None
            if query and not is_generic_activity(query):
                matched = reg.lookup_by_name(query)
                # If matched is already used in trip, look for another compatible alternative
                if matched and matched.name.lower() in used_pois:
                    matched = None

            if not matched:
                # Select a category-compatible verified alternative from the same destination
                matched = GroundedAlternativeSelector.select_alternative(
                    requested_name=query or location,
                    slot_description=block.description,
                    target_sub_category="activity",
                    available_pois=reg.pois,
                    used_pois=used_pois,
                )

            if matched and matched.name.lower() not in used_pois:
                lat = matched.latitude
                lon = matched.longitude
                is_verified = True
                location = matched.name
                used_pois.add(matched.name.lower())

                # Synchronize description with verified POI name
                if query and query.lower() != matched.name.lower() and query in desc:
                    desc = desc.replace(query, matched.name)
                elif block.location and block.location != matched.name and block.location in desc:
                    desc = desc.replace(block.location, matched.name)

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
    )


def _sanitize_description(description: str) -> str:
    """
    Final quality gate: strips hallucinated specific prices (¥2000, $15, 240 JPY, etc.),
    unverifiable entry fee claims, and generic padding phrases from activity descriptions.
    Does NOT strip the venue name or general contextual text.
    """
    if not description:
        return ""

    text = description

    # Strip inline price patterns: ¥2000, $15, ~€20/person, approx 1420 JPY, ~$20/person
    text = re.sub(
        r'(?:~?\s*)?(?:[¥\$€£₺]\s*[\d,]+(?:[,\.][\d]+)?|[\d,]+(?:[,\.][\d]+)?\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW))',
        '',
        text,
        flags=re.IGNORECASE
    )

    # Strip "entrance fee: X", "admission: X", "entry fee: X"
    text = re.sub(
        r'(?:entrance|entry|admission)\s*(?:fee)?\s*(?:is|:)?\s*(?:[¥\$€£₺][\d,]*|[\d,]+\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW))?',
        '',
        text,
        flags=re.IGNORECASE
    )

    # Strip hallucinated specific transit fare claims embedded in descriptions
    text = re.sub(
        r'(?:costs?|fare[s]?|ticket[s]?|price[s]?)\s*(?:is|are|of|:)?\s*(?:[¥\$€£₺][\d,]+|[\d,]+\s*(?:JPY|USD|EUR|GBP|AUD|TRY|KRW))',
        '',
        text,
        flags=re.IGNORECASE
    )

    # Strip parenthetical price fragments like "(¥500)", "($20 per person)"
    text = re.sub(
        r'\(\s*(?:~?\s*)?[¥\$€£₺][\d,]+(?:[,\.][\d]+)?(?:\s*/\s*person)?\s*\)',
        '',
        text,
        flags=re.IGNORECASE
    )

    # Clean up double spaces and stray punctuation left by the removals
    text = re.sub(r'\s{2,}', ' ', text)
    text = re.sub(r'(?<=[a-zA-Z])\s*[,\.;:]\s*(?=[,\.;:])', '', text)
    text = re.sub(r'^[\s,\.;:\-\—]+', '', text)
    text = text.strip()

    return text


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


def _dto_to_block(dto: ActivityBlockDTO) -> ActivityBlock:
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
    used_activities_across_days: set[str] = set()

    for d in itinerary.days:
        day_city = getattr(d, "city", "") or itinerary.destination
        
        # Resolve meal coordinates on-the-fly if not already attached
        b_lat = getattr(d.meals, "breakfast_lat", None)
        b_lon = getattr(d.meals, "breakfast_lon", None)
        b_ven = getattr(d.meals, "breakfast_venue", "") or ""
        
        l_lat = getattr(d.meals, "lunch_lat", None)
        l_lon = getattr(d.meals, "lunch_lon", None)
        l_ven = getattr(d.meals, "lunch_venue", "") or ""
        
        d_lat = getattr(d.meals, "dinner_lat", None)
        d_lon = getattr(d.meals, "dinner_lon", None)
        d_ven = getattr(d.meals, "dinner_venue", "") or ""

        if day_city:
            reg = _get_canonical_registry(day_city)
            if reg:
                from backend.domain.services.grounded_alternative_selector import (
                    GroundedAlternativeSelector,
                    is_generic_dining,
                )

                # Breakfast
                query_b = _extract_name_from_slot(b_ven, d.meals.breakfast)
                mb = None
                if query_b and not is_generic_dining(query_b):
                    mb = reg.lookup_by_name(query_b)
                    if mb and mb.name.lower() in used_dining_across_days:
                        mb = None
                if not mb:
                    mb = GroundedAlternativeSelector.select_alternative(
                        requested_name=query_b or "breakfast cafe",
                        slot_description=d.meals.breakfast,
                        target_sub_category="dining",
                        available_pois=reg.pois,
                        used_pois=used_dining_across_days,
                    )
                if mb and mb.name.lower() not in used_dining_across_days:
                    b_ven = mb.name
                    b_lat = mb.latitude
                    b_lon = mb.longitude
                    used_dining_across_days.add(mb.name.lower())

                # Lunch
                query_l = _extract_name_from_slot(l_ven, d.meals.lunch)
                ml = None
                if query_l and not is_generic_dining(query_l):
                    ml = reg.lookup_by_name(query_l)
                    if ml and ml.name.lower() in used_dining_across_days:
                        ml = None
                if not ml:
                    ml = GroundedAlternativeSelector.select_alternative(
                        requested_name=query_l or "lunch restaurant",
                        slot_description=d.meals.lunch,
                        target_sub_category="dining",
                        available_pois=reg.pois,
                        used_pois=used_dining_across_days,
                    )
                if ml and ml.name.lower() not in used_dining_across_days:
                    l_ven = ml.name
                    l_lat = ml.latitude
                    l_lon = ml.longitude
                    used_dining_across_days.add(ml.name.lower())

                # Dinner
                query_d = _extract_name_from_slot(d_ven, d.meals.dinner)
                md = None
                if query_d and not is_generic_dining(query_d):
                    md = reg.lookup_by_name(query_d)
                    if md and md.name.lower() in used_dining_across_days:
                        md = None
                if not md:
                    md = GroundedAlternativeSelector.select_alternative(
                        requested_name=query_d or "dinner restaurant",
                        slot_description=d.meals.dinner,
                        target_sub_category="dining",
                        available_pois=reg.pois,
                        used_pois=used_dining_across_days,
                    )
                if md and md.name.lower() not in used_dining_across_days:
                    d_ven = md.name
                    d_lat = md.latitude
                    d_lon = md.longitude
                    used_dining_across_days.add(md.name.lower())

        loc_trans = getattr(d, "local_transport", "") or _get_city_transport_summary(day_city)

        days_dto.append(
            DayDTO(
                day_number=d.day_number,
                title=d.title,
                morning=_block_to_dto(d.morning, day_city, used_activities_across_days),
                afternoon=_block_to_dto(d.afternoon, day_city, used_activities_across_days),
                evening=_block_to_dto(d.evening, day_city, used_activities_across_days),
                meals=MealSuggestionDTO(
                    breakfast=d.meals.breakfast,
                    lunch=d.meals.lunch,
                    dinner=d.meals.dinner,
                    breakfast_venue=b_ven,
                    lunch_venue=l_ven,
                    dinner_venue=d_ven,
                    breakfast_lat=b_lat,
                    breakfast_lon=b_lon,
                    lunch_lat=l_lat,
                    lunch_lon=l_lon,
                    dinner_lat=d_lat,
                    dinner_lon=d_lon,
                ),
                budget_estimate=d.budget_estimate,
                tips=d.tips,
                city=day_city,
                local_transport=loc_trans,
            )
        )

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
                yield f"data: {json.dumps(event)}\n\n"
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


@router.put(
    "/itineraries/{itinerary_id}/days/{day_number}",
    summary="Update a specific day in an itinerary",
)
async def update_day(
    itinerary_id: str,
    day_number: int,
    day_dto: DayDTO,
    use_case: UpdateDayUseCase = Depends(get_update_day_use_case),
):
    if day_dto.day_number != day_number:
        raise HTTPException(
            status_code=400, detail="Day number in path does not match body."
        )

    domain_day = _dto_to_day(day_dto)
    success = await use_case.execute(itinerary_id, domain_day)
    if not success:
        raise HTTPException(status_code=404, detail="Itinerary or day not found.")
    return {"success": True}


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
) -> StreamingResponse:
    import json

    # We must fetch the original itinerary first
    original_itinerary = await get_itinerary_use_case.execute(itinerary_id)
    if not original_itinerary:
        raise HTTPException(status_code=404, detail="Itinerary not found")

    async def sse_generator():
        try:
            async for event in generate_use_case.execute(
                request=original_itinerary.trip_request,
                planning_mode="PARTIAL",
                original_itinerary=original_itinerary,
                target_days=[day_number],
                user_replan_reason=request.reason,
            ):
                yield f"data: {json.dumps(event)}\n\n"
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
