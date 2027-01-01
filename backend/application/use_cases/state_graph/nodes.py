"""
State Graph: Node Implementations

Each node is a pure async function that receives the shared WorkflowState,
mutates it in-place, and returns it.  Nodes never call each other directly;
the Router decides which node executes next.

Node catalogue:
    planner_node           — Resolves online context stubs; emits stage event.
    constraint_node        — Derives the ConstraintMap from the TripRequest.
    retriever_node         — Embeds query and fetches RAG chunks from ChromaDB.
    generator_node         — Streams LLM output; stores full text in state.
    parser_node            — Parses raw LLM text into an Itinerary domain model.
    validator_node         — Runs deterministic ItineraryValidator; sets status.
    repair_node            — Formats violation report into a targeted repair prompt.
    finalize_node          — Persists the Itinerary to SQLite; emits done event.
"""

from __future__ import annotations

from contextlib import aclosing
import collections
import dataclasses
import itertools
import logging
import time
from datetime import datetime, timezone

from backend.application.ports.embedding_port import IEmbeddingClient
from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.application.ports.llm_port import ILLMClient
from backend.application.ports.online_adapter_port import IOnlineAdapter
from backend.application.ports.poi_discovery_port import IPOIDiscovery
from backend.application.ports.vector_store_port import IVectorStore
from backend.application.use_cases.state_graph.state import TraceEvent, WorkflowState
from backend.application.services.transport_research_service import (
    TransportResearchService,
)
from backend.application.services.knowledge_service import DestinationResolutionError
from backend.application.services.route_leg_builder import RouteLegBuilder
from backend.application.services.poi_search_service import POISearchService
from backend.core.exceptions import MapUnavailableError
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.models.itinerary import Day, Itinerary
from backend.domain.models.poi import CANONICAL_PROVIDER, DiscoveredPOI, POISearchQuery
from backend.domain.services import constraint_map as constraint_map_svc
from backend.domain.services import itinerary_parser, prompt_builder
from backend.domain.services.day_planner import MAX_PLACES_PER_DAY, SLOTS, DayPlan, compose_day, plan_day
from backend.domain.services.geographic_clustering import (
    MEALS_PER_DAY,
    assign_clusters_to_days,
    cluster_pois,
    distance_to_places,
    is_cafe,
    renew_day,
    share_out_dining,
)
from backend.domain.services.poi_normalizer import NormalizedPOI, POINormalizer
from backend.domain.services.poi_processing import resolve_pois
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.city import normalize_city
from backend.domain.services.travel import distance_km
from backend.domain.services.validator import ItineraryValidator
from backend.domain.services.venue_grounding import venue_names, venues_in_use
from backend.domain.services.route_optimizer import RouteOptimizer

logger = logging.getLogger(__name__)


# ── Node 0.5: Transport Research ─────────────────────────────────────────────


async def transport_research_node(
    state: WorkflowState,
    transport_service: TransportResearchService | None = None,
    route_leg_builder: RouteLegBuilder | None = None,
) -> WorkflowState:
    """
    Evidence-based transport research node.

    1. Uses RouteLegBuilder to build deterministic legs (if not already set).
    2. Calls TransportResearchService for each leg → TransportOption[].
    3. Fetches CityTransportFact per destination from static DB.
    4. Stores results in state for planner_node to inject into prompt.

    This node NEVER delegates transport decisions to LLM.
    """
    t0 = time.monotonic()
    state.enter_node("transport_research")
    state.emit({"type": "stage", "name": "Researching transport options"})

    if not transport_service or not state.request:
        logger.warning("transport_research_node: no service or request — skipping")
        return state

    req = state.request
    destinations = list(req.destinations)

    # Step 1: Build deterministic legs if trip_context doesn't already have them
    if req.trip_context and not req.trip_context.travel_legs:
        if route_leg_builder:
            try:
                built_legs = await route_leg_builder.build(
                    req.trip_context, destinations
                )
                import dataclasses

                new_context = dataclasses.replace(
                    req.trip_context, travel_legs=built_legs
                )
                state.request = dataclasses.replace(req, trip_context=new_context)
                logger.info(
                    "transport_research_node: built %d legs deterministically",
                    len(built_legs),
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("transport_research_node: leg builder failed: %s", exc)

    # Step 2: Research each leg
    legs = state.request.trip_context.travel_legs if state.request.trip_context else []
    transport_opts: dict[str, list] = {}
    for leg in legs:
        key = f"{leg.from_destination}→{leg.to_destination}"
        try:
            options = await transport_service.research_leg(leg)
            transport_opts[key] = options
            logger.info("transport_research_node: %s → %d options", key, len(options))
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "transport_research_node: research failed for %s: %s", key, exc
            )
    state.transport_options = transport_opts

    # Step 3: Fetch city transport facts for each destination
    facts = []
    for city in destinations:
        try:
            fact = transport_service.get_city_transport_fact(city)
            if fact:
                facts.append(fact)
                logger.info("transport_research_node: loaded city facts for %s", city)
            else:
                logger.debug("transport_research_node: no city facts for %s", city)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "transport_research_node: city fact failed for %s: %s", city, exc
            )
    state.city_transport_facts = facts

    state.record_trace(
        TraceEvent(
            node="transport_research",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={
                "legs_researched": len(transport_opts),
                "city_facts_loaded": len(facts),
            },
        )
    )
    return state


# ── Node 1: Planner ───────────────────────────────────────────────────────────


_INTEREST_CATEGORIES = {
    "culture": ["culture"],
    "history": ["culture"],
    "food": ["food"],
    "entertainment": ["nightlife", "culture"],
    "nightlife": ["nightlife"],
    "nature": ["nature"],
    "shopping": ["shopping"],
    "adventure": ["nature"],
    "wellness": ["relaxation"],
    "relaxation": ["relaxation"],
}


# What the search for the best known sights finds as well, and better
_SIGHT_CATEGORIES = {"culture", "nature", "history", "architecture", "art"}


def _search_categories(interests) -> list[str]:
    """Venue categories for the user's interests, plus the basics every trip needs."""
    categories = {"food", "culture", "nature"}
    for interest in interests or []:
        key = str(getattr(interest, "value", interest)).lower()
        categories.update(_INTEREST_CATEGORIES.get(key, [key]))
    return sorted(categories)


# For a planned day the model only writes captions, about 1000 characters. Small models sometimes
# repeat themselves without end.
MAX_ANSWER_CHARS_PER_DAY = 2000
MAX_MUSEUMS_PER_DAY = 2
# A sight known in this many languages is worth a trip of its own
WORTH_A_TRIP = 5
DETOUR_KM = 3.0
MAX_LOCAL_PARKS_PER_DAY = 1
# A restaurant this close to one of the day's places needs no detour
NEAR_RESTAURANT_KM = 1.5
NEARBY_SEARCH_METERS = 2000

_INTEREST_PLACES = {
    "culture": {"museum", "gallery", "castle", "historic", "monument", "temple", "shrine"},
    "history": {"museum", "castle", "historic", "monument", "temple", "shrine"},
    "architecture": {"castle", "historic", "monument", "temple", "shrine"},
    "art": {"museum", "gallery"},
    "nature": {"park", "nature", "beach", "viewpoint"},
    "adventure": {"nature", "beach", "viewpoint"},
    "relaxation": {"park", "beach", "nature"},
    "shopping": {"shopping", "market"},
}


def _worth_visiting(
    places: list[NormalizedPOI], venues: dict[str, DiscoveredPOI], interests, days: int
) -> list[NormalizedPOI]:
    """
    Leaves out little known sights from the map that have no other sight around them (nobody
    crosses the city for a small fountain) and neighbourhood parks beyond one a day. Nature
    stays when the user asked for it. Expects the best known places first.
    """
    wanted_nature = _wanted_places(interests) & {"nature", "beach", "viewpoint", "park"}
    parks_left = MAX_LOCAL_PARKS_PER_DAY * days
    kept = places[:1]
    for place in places[1:]:
        venue = venues[place.name]
        if venue.provider != CANONICAL_PROVIDER and place.category not in wanted_nature:
            is_alone = not any(p is not place and distance_to_places(place, [p]) <= DETOUR_KM for p in places)
            if is_alone and venue.notability < WORTH_A_TRIP:
                continue
            if place.category in ("park", "nature") and not venue.notability:
                if not parks_left:
                    continue
                parks_left -= 1
        kept.append(place)
    return kept


def _wanted_places(interests) -> set[str]:
    return set().union(*(_INTEREST_PLACES.get(getattr(i, "value", i), set()) for i in interests or []))


def _by_interest(places: list[NormalizedPOI], interests, days: int) -> list[NormalizedPOI]:
    """
    Two places of the user's interests, then one other sight, and so on; best known first.
    Museums that are too many for the days come last.
    """
    museums = [p for p in places if p.category in ("museum", "gallery")][MAX_MUSEUMS_PER_DAY * days:]
    places = [p for p in places if p not in museums]
    wanted = _wanted_places(interests)
    matching = [p for p in places if p.category in wanted]
    others = [p for p in places if p.category not in wanted]
    turns = itertools.zip_longest(matching[::2], matching[1::2], others)
    return [p for turn in turns for p in turn if p is not None] + museums


def _days_in_city(state: WorkflowState, city: str) -> list[int]:
    """Global day numbers allocated to a city."""
    mapping = state.constraints.get("expected_day_mapping", {})
    days = [
        day for day, name in mapping.items()
        if name.lower() in city.lower() or city.lower() in name.lower()
    ]
    is_only_city = 1 in (len(state.request.destinations), len(state.request.resolved_destinations))
    if not days and is_only_city:
        days = list(range(1, state.request.duration_days + 1))
    return days


def _venues_in_plan(state: WorkflowState) -> tuple[list[str], list[str]]:
    """Regeneration of one day: venue names on the days that stay, and on the replaced day."""
    if state.planning_mode != "PARTIAL" or not state.original_itinerary:
        return [], []
    days = state.original_itinerary.days
    return (
        venue_names(d for d in days if d.day_number not in state.target_days),
        venue_names(d for d in days if d.day_number in state.target_days),
    )


async def _discover_city_venues(
    state: WorkflowState, service: POISearchService, place, city: str, categories: list[str]
) -> list[NormalizedPOI]:
    """Finds a city's verified venues and assigns each to one of the city's days."""
    days = _days_in_city(state, city)
    query = POISearchQuery(
        location=place, categories=categories, intent_keywords=[],
        visit_date=state.request.date_of_day(min(days, default=1)),
    )
    bbox = place.bbox or BoundingBox.from_center(place.latitude, place.longitude, radius_km=30.0)
    normalizer = POINormalizer()

    def verified(venues) -> list[NormalizedPOI]:
        accepted = []
        for venue in venues:
            poi = normalizer.normalize(venue, place)
            if normalizer.is_valid_for_destination(poi, place, bbox):
                accepted.append(poi)
                state.discovered_pois[poi.name] = venue
        return accepted

    def search_for(wanted: list[str]) -> POISearchQuery:
        return dataclasses.replace(query, categories=wanted)

    venues = await service.find_venues(search_for([c for c in categories if c not in _SIGHT_CATEGORIES]))

    kept_names, replaced_names = _venues_in_plan(state)
    renewed_day = next((d for d in days if d in state.target_days), None) if replaced_names else None
    planned_days = 1 if renewed_day else len(days)

    def unused(places: list[NormalizedPOI]) -> list[NormalizedPOI]:
        used = venues_in_use(places, kept_names + replaced_names)
        return [p for p in places if p.name.lower() not in used]

    def has_enough() -> bool:
        return len(unused(_activities(verified(venues)))) >= MAX_PLACES_PER_DAY * planned_days

    # The catalogue lists the best known sights. Elsewhere they come first, and other places from
    # the map, which knows no order of importance, only when those do not fill the days.
    in_catalogue = any(v.provider == CANONICAL_PROVIDER for v in venues)
    if not in_catalogue or not has_enough():
        venues = venues + await service.find_landmarks(query, venues)
    if not in_catalogue and not has_enough():
        others = await service.find_venues(search_for([c for c in categories if c in _SIGHT_CATEGORIES]))
        venues = resolve_pois(venues + others)
    # The catalogue first, then what is best known
    venues = sorted(venues, key=lambda v: (v.provider != CANONICAL_PROVIDER, -v.notability))
    pois = _without_doubles(verified(venues))

    # Fewer restaurants than meals makes the LLM repeat or invent them
    free = unused(pois)
    missing = MEALS_PER_DAY * planned_days - sum(p.sub_category == "dining" for p in free)
    if missing > 0:
        extra = unused(verified(await service.find_more_restaurants(query, venues)))
        pois += _first_restaurants(extra, missing, cafes=planned_days - sum(map(is_cafe, free)))

    if not days:
        return []
    interests = state.request.interests
    sensible = _worth_visiting(_activities(pois), state.discovered_pois, interests, len(days))
    activities = _by_interest(sensible, interests, len(days))
    sights = assign_clusters_to_days(cluster_pois(activities), len(days), MAX_PLACES_PER_DAY)
    restaurants = [p for p in pois if p.sub_category == "dining"]
    daily = share_out_dining(sights, restaurants)

    # The known restaurants are often all in the centre, far from the sights of some days
    nearby: list[NormalizedPOI] = []
    for local_day, places in sights.items():
        if not places or (renewed_day and days[local_day - 1] != renewed_day):
            continue
        close = unused([
            p for p in daily[local_day]
            if p.sub_category == "dining" and distance_to_places(p, places) <= NEAR_RESTAURANT_KM
        ])
        needs_cafe = not any(map(is_cafe, close))
        around = _query_around(query, places)
        # On a wide day all restaurants can be at one end, with lunch in the middle far away
        needs_lunch = not any(
            _distance_from(around, p) <= NEARBY_SEARCH_METERS / 1000
            for p in daily[local_day] if p.sub_category == "dining" and not is_cafe(p)
        )
        if len(close) < MEALS_PER_DAY or needs_cafe or needs_lunch:
            found = unused(verified(await service.find_more_restaurants(
                around, [state.discovered_pois[p.name] for p in pois + nearby],
            )))
            count = max(MEALS_PER_DAY - len(close), needs_cafe + needs_lunch)
            nearby += _first_restaurants(found, count, needs_cafe)
    if nearby:
        pois += nearby
        daily = share_out_dining(sights, restaurants + nearby)
    placed = [
        dataclasses.replace(poi, day=days[local_day - 1])
        for local_day, day_pois in daily.items()
        for poi in day_pois
    ]
    # The rest has no day: still recognised by name, but not offered
    names = {p.name for p in placed}
    placed += [p for p in pois if p.name not in names]
    if renewed_day:
        kept = venues_in_use(placed, kept_names)
        return renew_day(placed, renewed_day, kept, venues_in_use(placed, replaced_names) - kept)
    return placed


def _activities(pois: list[NormalizedPOI]) -> list[NormalizedPOI]:
    return [p for p in pois if p.sub_category != "dining"]


def _first_restaurants(found: list[NormalizedPOI], count: int, cafes: int) -> list[NormalizedPOI]:
    """The cafes still needed for breakfast, then the best ranked of the rest."""
    breakfast = [p for p in found if is_cafe(p)][:max(0, cafes)]
    return (breakfast + [p for p in found if not is_cafe(p)])[:count]


def _query_around(query: POISearchQuery, places: list[NormalizedPOI]) -> POISearchQuery:
    """The same search in the middle of a day's places."""
    middle = dataclasses.replace(
        query.location,
        latitude=sum(p.latitude for p in places) / len(places),
        longitude=sum(p.longitude for p in places) / len(places),
    )
    return dataclasses.replace(query, location=middle, radius_meters=NEARBY_SEARCH_METERS)


def _distance_from(query: POISearchQuery, place: NormalizedPOI) -> float:
    return distance_km(query.location.latitude, query.location.longitude, place.latitude, place.longitude)


def _without_doubles(pois: list[NormalizedPOI]) -> list[NormalizedPOI]:
    """Leaves out a second name of the same place ("Casa Botín", "Restaurante Sobrino de Botín")."""
    seen, single = set(), []
    for poi in pois:
        spot = (poi.sub_category, round(poi.latitude, 4), round(poi.longitude, 4))
        if spot not in seen:
            seen.add(spot)
            single.append(poi)
    return single


def _venue_line(poi: NormalizedPOI) -> str:
    address = f", {poi.formatted_address}" if poi.formatted_address else ""
    return f" - {poi.name} ({poi.category}){address}"


def _plan_days(registry: POIRegistry, duration_days: int) -> dict[int, DayPlan]:
    """The plan of every day that has verified places; the model has to fill the others."""
    return {
        day: plan_day(registry.filter_activities(day), registry.filter_dining(day))
        for day in range(1, duration_days + 1)
        if registry.filter_activities(day)
    }


async def _discover_venues(state: WorkflowState, service: POISearchService) -> None:
    """Fills the venue registry and each day's activity and dining lists."""
    categories = _search_categories(state.request.interests)
    pois: list[NormalizedPOI] = []
    incomplete = []
    for city, place in state.request.resolved_destinations.items():
        if not (place.is_verified and place.latitude and place.longitude):
            continue
        service.map_failed = False
        try:
            pois += await _discover_city_venues(state, service, place, city, categories)
        except Exception as exc:  # noqa: BLE001
            logger.warning("POI Discovery failed (non-fatal) for %s: %s", city, exc)
        if service.map_failed:
            incomplete.append(place.name or city)

    registry = POIRegistry(pois)
    state.poi_registry = registry
    for day in range(1, state.request.duration_days + 1):
        activities, restaurants = registry.filter_activities(day), registry.filter_dining(day)
        state.daily_poi_context[day] = [_venue_line(p) for p in activities]
        state.daily_dining_context[day] = [_venue_line(p) for p in restaurants]
    state.day_plans = _plan_days(registry, state.request.duration_days)
    if incomplete:
        _report_map_outage(state, incomplete)


def _report_map_outage(state: WorkflowState, cities: list[str]) -> None:
    """Tells the user that places may be missing. Without any place there is nothing to plan."""
    names = " and ".join(cities)
    if not any(state.day_plans.get(day, {}).get(slot) for day in _segment_days(state) for slot in SLOTS):
        raise MapUnavailableError(
            f"The map service is not answering, so no places could be found for {names}. "
            "Please try again in a few minutes."
        )
    state.emit({
        "type": "warning",
        "message": f"The map service is not answering, so places or restaurants may be missing for {names}. "
                   "Try again later for a fuller plan.",
    })


def _segment_days(state: WorkflowState) -> list[int]:
    """Global day numbers being generated: one requested day, a city's days or the whole trip."""
    if state.planning_mode == "PARTIAL" and state.target_days:
        return list(state.target_days)
    first = 1
    for city, count in (state.request.allocations or {}).items():
        if city == state.target_city:
            return list(range(first, first + count))
        first += count
    return list(range(1, state.request.duration_days + 1))


async def planner_node(
    state: WorkflowState,
    online_adapters: list[IOnlineAdapter] | None = None,
    poi_discovery: IPOIDiscovery | None = None,
) -> WorkflowState:
    """
    Resolves any available online context (weather, POI stubs).
    Also runs Phase 3 POI Discovery for real-world venue candidates.
    Emits the first SSE stage event so the frontend shows progress immediately.
    Also stores city_transport_facts in state for generator_node prompt injection.
    """
    t0 = time.monotonic()
    state.enter_node("planner")
    state.emit({"type": "stage", "name": "Understanding request"})

    # Build context for adapters
    adapter_context = {}
    if state.registry_context:
        adapter_context["lat"] = state.registry_context.get("lat")
        adapter_context["lon"] = state.registry_context.get("lon")
    if state.request:
        adapter_context["start_date"] = state.request.start_date
        adapter_context["duration_days"] = state.request.duration_days

    for adapter in online_adapters or []:
        try:
            if await adapter.is_available():
                extra = await adapter.fetch(state.request.query_text, adapter_context)
                state.online_context.extend(extra)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Online adapter failed (non-fatal): %s", exc)

    if poi_discovery and state.request and hasattr(state.request, "resolved_destinations"):
        await _discover_venues(state, POISearchService(provider=poi_discovery))

    state.record_trace(
        TraceEvent(
            node="planner",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={
                "online_context_items": len(state.online_context),
                "poi_context_items": len(state.poi_context),
            },
        )
    )
    return state


# ── Node 2: Constraint Analysis ───────────────────────────────────────────────


async def constraint_node(state: WorkflowState) -> WorkflowState:
    """
    Derives a structured ConstraintMap from the TripRequest.
    The map is a plain dict consumed by the Validator and Prompt Builder.
    Pure computation — no I/O.
    """
    t0 = time.monotonic()
    state.enter_node("constraint_analysis")

    state.constraints = constraint_map_svc.build(state.request)
    if state.planning_mode == "PARTIAL" and state.original_itinerary:
        # A day stays in the city it is in, also where the saved plan left the allocation
        mapping = state.constraints.setdefault("expected_day_mapping", {})
        mapping.update({d.day_number: d.city for d in state.original_itinerary.days if d.city})

    state.record_trace(
        TraceEvent(
            node="constraint_analysis",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={"budget_level": state.constraints.get("budget_level")},
        )
    )
    return state


# ── Node 3: Retriever ─────────────────────────────────────────────────────────


async def retriever_node(
    state: WorkflowState,
    knowledge_service: Any,
) -> WorkflowState:
    """
    Retrieves top-k semantically relevant KB chunks using KnowledgeService.
    Iterates over all requested destinations and fetches context.
    """
    t0 = time.monotonic()
    state.enter_node("retriever")
    state.emit({"type": "stage", "name": "Retrieving destination knowledge"})

    all_chunks = []
    has_kb_miss = False

    for dest in state.request.destinations:
        try:
            docs = await knowledge_service.get_context_for_destination(
                dest, state.request.query_text
            )
            for doc in docs:
                # Format the doc as a chunk for RAG (truncated to 250 chars to save context)
                content = doc.content[:250].strip() + (
                    "..." if len(doc.content) > 250 else ""
                )
                chunk_str = (
                    f"Source: {doc.source.upper()} | Title: {doc.title}\n{content}"
                )
                all_chunks.append(chunk_str)
        except Exception as e:
            logger.warning(f"KB miss for {dest}: {e}")
            has_kb_miss = True

            # Only this destination's own entry: the other stops say nothing about it
            grounding = state.registry_context.get("by_destination", {}).get(dest)
            if grounding:
                all_chunks.append(
                    f"Source: REGISTRY | Title: Geographic Context\n{grounding}"
                )
                state.emit(
                    {"type": "stage", "name": f"Using registry context for {dest}"}
                )
            else:
                logger.error(f"Failed to fetch knowledge or registry for {dest}: {e}")
                state.emit(
                    {
                        "type": "error",
                        "message": f"Destination '{dest}' could not be resolved in any knowledge base or global registry.",
                    }
                )
                raise DestinationResolutionError(f"Destination '{dest}' could not be resolved.")

    unique_contents = list(dict.fromkeys(all_chunks))
    state.rag_chunks = unique_contents
    state.kb_miss = has_kb_miss

    state.emit(
        {
            "type": "context",
            "kb_chunks": len(unique_contents),
            "kb_miss": has_kb_miss,
        }
    )

    state.record_trace(
        TraceEvent(
            node="retriever",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={"kb_chunks": len(unique_contents), "kb_miss": has_kb_miss},
        )
    )
    return state


# ── Node 4: Generator ─────────────────────────────────────────────────────────


async def generator_node(
    state: WorkflowState,
    llm_client: ILLMClient,
) -> WorkflowState:
    """
    Builds the RAG-augmented prompt and streams the LLM output token by token.
    On repair iterations the repair_prompt is injected as the user message,
    keeping the same system context but focusing the model on the violations.
    Streams each token as an SSE chunk event for real-time frontend updates.
    """
    t0 = time.monotonic()
    logger.info("[GENERATION START]")
    state.enter_node("generator")

    # In City-Scoped Generation, target_days dictates the segment being generated
    target_days = state.target_days

    # Always rebuild prompt (this allows injecting targeted instructions on repair)
    state.emit({"type": "stage", "name": "Building AI prompt"})
    logger.info("[PROMPT BUILD START]")
    # Verified places are already chosen to be new; without them the model has to be told
    has_venues = any(state.daily_poi_context.get(d) for d in target_days or [])
    venues_to_avoid = [] if has_venues else [n for names in _venues_in_plan(state) for n in names]
    system_prompt, base_user_prompt = prompt_builder.build(
        request=state.request,
        rag_chunks=state.rag_chunks,
        online_context=state.online_context,
        poi_context=state.poi_context,
        daily_poi_context=state.daily_poi_context,
        daily_dining_context=state.daily_dining_context,
        chunks_are_off_topic=state.kb_miss,
        city_transport_facts=state.city_transport_facts or [],
        day_to_city=(
            state.constraints.get("expected_day_mapping") if state.constraints else None
        ),
        target_days=target_days,
        target_city=state.target_city,
        is_repair=(state.repair_attempts > 0),
        venues_to_avoid=venues_to_avoid,
        day_plans=state.day_plans,
    )
    logger.info("[PROMPT BUILD END]")
    state.system_prompt = system_prompt

    if state.repair_attempts == 0:
        user_prompt = base_user_prompt
        state.user_prompt = user_prompt
    else:
        # Repair pass: append the violation report instructions
        user_prompt = (
            f"{base_user_prompt}\n\n[VALIDATION FEEDBACK]\n{state.repair_prompt}"
        )

    # Note: SSE event for stage is already emitted by core.py per city, so no need to emit here
    # state.emit({"type": "stage", "name": "Generating itinerary"})

    logger.info(
        "Generator streaming segment %s (attempt %d).",
        state.target_city,
        state.repair_attempts + 1,
    )

    logger.info("[LLM START]")
    full_response = ""
    first_token_received = False
    
    expected_days_count = len(target_days) if target_days else state.request.duration_days
    segment = _segment_days(state)
    only_sentences = bool(segment) and all(d in state.day_plans for d in segment)
    max_chars = MAX_ANSWER_CHARS_PER_DAY * len(segment) if only_sentences else None

    try:
        async def consume_stream():
            nonlocal full_response, first_token_received
            stream = llm_client.stream(
                state.system_prompt,
                user_prompt,
                expected_days=expected_days_count,
                repair_attempt=state.repair_attempts,
            )
            async with aclosing(stream):  # leaving the loop early also stops the model
                async for token in stream:
                    if not first_token_received:
                        logger.info("[LLM FIRST TOKEN]")
                        first_token_received = True

                    full_response += token
                    state.emit({"type": "chunk", "content": token})
                    if max_chars and len(full_response) > max_chars:
                        logger.warning("The model does not stop writing; using the first %d characters.", max_chars)
                        break

        import asyncio
        await asyncio.wait_for(consume_stream(), timeout=600.0)

    except (TimeoutError, asyncio.TimeoutError):
        logger.error("Generation exceeded 600 seconds. Forcing timeout.")
        state.emit(
            {
                "type": "error",
                "message": "GENERATION_TIMEOUT: The AI took too long to produce a valid itinerary.",
            }
        )
        raise TimeoutError("GENERATION_TIMEOUT")

    logger.info("[LLM END]")
    state.generated_text = full_response

    state.record_trace(
        TraceEvent(
            node="generator",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={
                "repair_attempt": state.repair_attempts,
                "response_chars": len(full_response),
            },
        )
    )
    return state


def _compose_planned_days(state: WorkflowState, parsed: Itinerary) -> list[Day]:
    """
    The days of this segment that have a plan, built from it with the model's sentences.
    Days without one stay as the model wrote them.
    """
    segment = _segment_days(state)
    planned = [d for d in segment if d in state.day_plans]
    if not planned:
        return parsed.days
    if not state.is_global_repair and len(parsed.days) == len(segment):
        # The model may count the days of a later city from 1
        for day, number in zip(parsed.days, segment):
            day.day_number = number
    written = {
        d.day_number: d for d in parsed.days if state.is_global_repair or d.day_number in segment
    }
    cities = state.constraints.get("expected_day_mapping", {}) if state.constraints else {}
    for number in planned:
        written[number] = compose_day(
            day_number=number,
            city=cities.get(number) or state.target_city,
            plan=state.day_plans[number],
            places=state.poi_registry.filter_by_day(number),
            answer=state.generated_text,
            budget=state.request.budget,
            tips=written[number].tips if number in written else (),
            facts=state.rag_chunks,
        )
    return [written[number] for number in sorted(written)]


# ── Node 5: Parser ────────────────────────────────────────────────────────────


async def parser_node(
    state: WorkflowState,
    llm_client: ILLMClient,
) -> WorkflowState:
    """
    Converts the raw LLM text into a typed Itinerary domain model.
    Uses the JSONSanitizer + Pydantic pipeline from itinerary_parser service.
    If parsing itself fails, records the error and transitions to 'failed'.
    """
    t0 = time.monotonic()
    logger.info("[PARSER START]")
    state.enter_node("parser")

    try:
        day_to_city = (
            state.constraints.get("expected_day_mapping") if state.constraints else None
        )

        # A repair and the regeneration of one day ask the LLM for target_days only.
        # A fresh generation pass expects the full count.
        is_partial = state.planning_mode == "PARTIAL"
        wants_target_days = bool(state.target_days) and (is_partial or state.repair_attempts > 0)
        if wants_target_days:
            expected_days = len(state.target_days)
        else:
            expected_days = state.constraints.get("expected_days") if state.constraints else state.request.duration_days

        try:
            parsed_itinerary = itinerary_parser.parse(
                raw_response=state.generated_text,
                trip_request=state.request,
                model_used=llm_client.model_name,
                day_to_city=day_to_city,
                expected_days=expected_days,
            )
        except Exception as exc:  # noqa: BLE001
            if any(day not in state.day_plans for day in _segment_days(state)):
                raise
            # The plan does not depend on the answer; only the sentences are lost
            logger.warning("Answer not readable, using the planned days without it: %s", exc)
            parsed_itinerary = Itinerary(
                trip_request=state.request,
                days=[],
                model_used=llm_client.model_name,
                raw_response=state.generated_text,
            )
            
        if wants_target_days:
            # Asked for some days only, the LLM may still return the whole plan
            wanted = [d for d in parsed_itinerary.days if d.day_number in state.target_days]
            if len(wanted) == len(state.target_days):
                parsed_itinerary.days = wanted

        if expected_days and len(parsed_itinerary.days) > expected_days:
            logger.warning(f"Truncating {len(parsed_itinerary.days)} generated days to expected {expected_days} days.")
            parsed_itinerary.days = parsed_itinerary.days[:expected_days]

        if is_partial and wants_target_days:
            # The LLM may number the day from 1 and thereby put it in another city
            for day, number in zip(parsed_itinerary.days, state.target_days):
                day.day_number = number
                day.city = state.target_city or day.city

        # Targeted Repair Merge: If we just repaired specific days, merge them into the original itinerary
        if state.repair_attempts > 0 and state.target_days and state.original_itinerary:
            merged_days = []
            if getattr(state, "is_global_repair", False):
                # A global repair is merged into the full itinerary
                segment_expected_days = list(range(1, state.request.duration_days + 1))
            else:
                segment_expected_days = _segment_days(state)

            sorted_targets = sorted(list(state.target_days))
            # If the LLM returned exactly len(sorted_targets) days but numbered them from 1, map their day_numbers
            if len(parsed_itinerary.days) == len(sorted_targets):
                for idx, t_day in enumerate(sorted_targets):
                    parsed_itinerary.days[idx].day_number = t_day
                
            for d in segment_expected_days:
                if d in state.target_days:
                    new_day = next(
                        (nd for nd in parsed_itinerary.days if nd.day_number == d), None
                    )
                    if not new_day:
                        # Fallback: check by targeted index
                        try:
                            t_idx = sorted_targets.index(d)
                            if t_idx < len(parsed_itinerary.days):
                                cand = parsed_itinerary.days[t_idx]
                                cand.day_number = d
                                new_day = cand
                        except (ValueError, IndexError):
                            pass
                    
                    is_empty = False
                    if new_day:
                        is_empty = (
                            not new_day.morning.description.strip()
                            and not new_day.afternoon.description.strip()
                            and not new_day.evening.description.strip()
                        )

                    is_duplicate_of_old = False
                    if new_day and state.original_itinerary:
                        for od in state.original_itinerary.days:
                            if (
                                od.day_number != d
                                and od.morning.description.strip()
                                and od.morning.description.strip() == new_day.morning.description.strip()
                            ):
                                is_duplicate_of_old = True
                                break

                    if new_day and not is_empty and not is_duplicate_of_old:
                        new_day.day_number = d
                        merged_days.append(new_day)
                    else:
                        logger.warning(
                            "Repair targeted Day %d but LLM did not return a valid unique day block (empty=%s, dup=%s).",
                            d, is_empty, is_duplicate_of_old
                        )
                        # An imperfect day is better than a missing one
                        merged_days.extend(
                            od for od in state.original_itinerary.days if od.day_number == d
                        )
                else:
                    # Use previously valid day
                    old_day = next(
                        (
                            od
                            for od in state.original_itinerary.days
                            if od.day_number == d
                        ),
                        None,
                    )
                    if old_day:
                        merged_days.append(old_day)

            parsed_itinerary.days = merged_days

        parsed_itinerary.days = _compose_planned_days(state, parsed_itinerary)
        state.itinerary = parsed_itinerary
    except Exception as exc:  # noqa: BLE001
        logger.error("Parser failed: %s", exc)
        from backend.domain.services.validator import ViolationReport
        is_refusal = "refused to generate" in str(exc).lower() or "conversational refusal" in str(exc).lower()
        if is_refusal:
            repair_instruction = (
                "You must immediately generate the structured itinerary for the requested destination. "
                "Do NOT refuse, apologize, or output conversational commentary. "
                "Start immediately with 'Day 1: ' (or the requested day) and output all required sections (Morning, Afternoon, Evening, Meals, Local Transport, Tips)."
            )
        else:
            repair_instruction = (
                "Formatting Error: Failed to parse the generated itinerary. "
                "You MUST use EXACTLY the Markdown format requested in the prompt, starting with 'Day X:'. "
                "Do not output JSON, and do not omit the required section headers (Morning:, Afternoon:, etc)."
            )

        state.violation_report = ViolationReport(
            is_valid=False,
            hard_violations=[repair_instruction]
        )
        state.status = "repair"
        state.error_message = f"Parser failure: {exc}"
        state.emit({"type": "stage", "name": "Parser Error - Initiating Syntax Repair"})

    logger.info("[PARSER END]")

    state.record_trace(
        TraceEvent(
            node="parser",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={
                "days_parsed": len(state.itinerary.days) if state.itinerary else 0,
                "parse_ok": state.itinerary is not None,
            },
        )
    )
    return state


# ── Node 5.5: Optimizer ───────────────────────────────────────────────────────


async def optimize_node(state: WorkflowState) -> WorkflowState:
    """
    Applies K-Means clustering and TSP (Traveling Salesperson Problem)
    to reorder the parsed itinerary activities geographically.
    """
    t0 = time.monotonic()
    state.enter_node("optimizer")
    state.emit({"type": "stage", "name": "Optimizing route geography"})

    # Planned days are in the best order already, and moving places would mix them up
    if state.itinerary is None or state.day_plans:
        return state

    try:
        # RouteOptimizer is purely synchronous and deterministic
        state.itinerary = RouteOptimizer.optimize(state.itinerary)
    except Exception as exc:  # noqa: BLE001
        logger.error("Optimizer failed (continuing without optimization): %s", exc)

    state.record_trace(
        TraceEvent(
            node="optimizer",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={},
        )
    )
    return state


# ── Node 6: Validator ─────────────────────────────────────────────────────────


async def validator_node(state: WorkflowState) -> WorkflowState:
    """
    Runs the deterministic ItineraryValidator against the parsed Itinerary.
    Hard violations → status = "repair" (triggers Repair Loop).
    Clean validation → status = "success".
    """
    t0 = time.monotonic()
    logger.info("[VALIDATOR START]")
    state.enter_node("validator")

    if state.itinerary is None or state.status == "repair":
        # Parser already set status = "failed" or "repair"; nothing to validate.
        return state
        
    # Inject segment expected days for validation
    expected_days = len(_segment_days(state))

    if not state.constraints:
        state.constraints = {}
    state.constraints["expected_days"] = expected_days
        
    if state.constraints is not None:
        state.constraints["global_rag_chunks"] = state.rag_chunks
        # We need the filtered chunks used for THIS segment
        target = state.target_city.lower() if state.target_city else ""
        segment_chunks = [c for c in state.rag_chunks if target in c.lower()]
        state.constraints["segment_rag_chunks"] = segment_chunks
        
        # Inject POI data for validation
        state.constraints["poi_context"] = state.poi_context
        state.constraints["discovered_pois"] = state.discovered_pois
        state.constraints["poi_registry"] = getattr(state, "poi_registry", None)

        kept_names, replaced_names = _venues_in_plan(state)
        state.constraints["venues_on_other_days"] = kept_names
        state.constraints["venues_of_replaced_day"] = replaced_names
        state.constraints["planned_days"] = sorted(state.day_plans)

    report = ItineraryValidator.validate(
        itinerary=state.itinerary,
        constraints=state.constraints,
    )
    state.violation_report = report

    if not report.is_repairable:
        state.status = "success"
        # Propagate quality scores into the Itinerary model for persistence.
        state.itinerary.constraint_score = report.constraint_score
        state.itinerary.quality_score = report.quality_score
    else:
        state.status = "repair"
        logger.warning(
            "Validation failed (attempt %d): structural_hard=%s, user_constraint_hard=%s",
            state.repair_attempts + 1,
            report.structural_hard,
            report.user_constraint_hard,
        )

    logger.info("[VALIDATOR END]")

    # ── Observability: Record Structured Validation Telemetry ────────────────
    from backend.core.logging import get_correlation_id
    from backend.domain.models.violation_type import classify_violation
    from backend.infrastructure.observability.metrics import (
        ValidationMetric,
        get_metrics_collector,
    )

    violations_by_type: dict[str, int] = collections.defaultdict(int)
    violations_by_day: dict[str, int] = collections.defaultdict(int)
    violations_by_city: dict[str, int] = collections.defaultdict(int)

    for v in report.hard_violations + report.soft_warnings:
        cat, v_day, v_city = classify_violation(v)
        violations_by_type[cat.value] += 1
        if v_day is not None:
            violations_by_day[f"Day {v_day}"] += 1
        if v_city is not None:
            violations_by_city[v_city] += 1

    attempt = getattr(state, "repair_attempts", 0) + 1
    req_id = get_correlation_id() or getattr(state, "session_id", "unknown")

    val_metric = ValidationMetric(
        request_id=req_id,
        attempt_number=attempt,
        is_initial=(attempt == 1),
        is_valid=report.is_valid,
        is_repairable=report.is_repairable,
        constraint_score=report.constraint_score,
        quality_score=report.quality_score,
        hard_block_count=len(report.hard_violations),
        soft_warning_count=len(report.soft_warnings),
        violations_by_type=dict(violations_by_type),
        violations_by_day=dict(violations_by_day),
        violations_by_city=dict(violations_by_city),
        raw_hard_violations=report.hard_violations,
        raw_soft_warnings=report.soft_warnings,
    )
    get_metrics_collector().record_validation(val_metric)

    # ── Observability: Record Repair Progress Telemetry (if post-repair pass) ─
    prev_violations = getattr(state, "_last_hard_violations_count", None)
    prev_score = getattr(state, "_last_constraint_score", None)

    if attempt > 1 and prev_violations is not None and prev_score is not None:
        from backend.infrastructure.observability.metrics import RepairAttemptMetric
        curr_violations = len(report.hard_violations)
        repair_metric = RepairAttemptMetric(
            request_id=req_id,
            attempt_number=attempt - 1,
            violations_before=prev_violations,
            violations_after=curr_violations,
            score_before=prev_score,
            score_after=report.constraint_score,
            is_recovered=(not report.is_repairable),
            violations_reduced=max(0, prev_violations - curr_violations),
            remaining_violations_by_type=dict(violations_by_type),
        )
        get_metrics_collector().record_repair(repair_metric)

    state._last_hard_violations_count = len(report.hard_violations)
    state._last_constraint_score = report.constraint_score

    state.record_trace(
        TraceEvent(
            node="validator",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={
                "is_valid": report.is_valid,
                "hard_violations": len(report.hard_violations),
                "constraint_score": report.constraint_score,
            },
        )
    )
    return state


# ── Node 7: Repair ────────────────────────────────────────────────────────────


async def repair_node(state: WorkflowState) -> WorkflowState:
    """
    Translates the ViolationReport into a targeted repair instruction for the LLM.
    Increments the repair counter so the Router can enforce the attempt limit.
    The actual LLM call happens in the next Generator invocation.
    """
    t0 = time.monotonic()
    logger.info("[REPAIR START]")
    state.enter_node("repair")
    state.emit({"type": "stage", "name": "Repairing itinerary"})

    # Backup the original itinerary for merging later. When one day is regenerated,
    # the original is the user's saved plan and must stay whole.
    is_partial = state.planning_mode == "PARTIAL"
    if not is_partial:
        state.original_itinerary = state.itinerary

    # Identify which days to repair
    target_days = getattr(state.violation_report, "target_days", []) if state.violation_report else []
    
    original_target_days = _segment_days(state)

    # Also repair any missing days
    if state.itinerary and not is_partial:
        generated_days = [d.day_number for d in state.itinerary.days]
        missing_days = [
            d for d in original_target_days if d not in generated_days
        ]
        combined_targets = sorted(list(set(target_days + missing_days)))
    else:
        combined_targets = list(original_target_days)

    if not combined_targets:
        combined_targets = list(original_target_days)

    state.target_days = combined_targets

    state.repair_prompt = (
        state.violation_report.to_repair_prompt()
        if (state.violation_report and hasattr(state.violation_report, "to_repair_prompt"))
        else ""
    )
    state.repair_attempts += 1
    state.status = "running"

    logger.info("Repair loop iteration %d initiated.", state.repair_attempts)
    logger.info("[REPAIR END]")

    state.record_trace(
        TraceEvent(
            node="repair",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={"repair_attempt": state.repair_attempts},
        )
    )
    return state


# ── Node 8: Finalize ──────────────────────────────────────────────────────────


async def finalize_node(
    state: WorkflowState,
    itinerary_repo: IItineraryRepository,
) -> WorkflowState:
    """
    Persists the validated Itinerary to SQLite and emits the terminal 'done' event.
    This node is only reached when status == "success"; it is never called for
    failed or exhausted-repair-loop paths.
    """
    t0 = time.monotonic()
    state.enter_node("finalize")
    state.emit({"type": "stage", "name": "Saving itinerary"})

    state.itinerary.kb_miss = state.kb_miss
    itinerary_id = None
    if state.planning_mode == "PARTIAL" and state.original_itinerary:
        original = state.original_itinerary
        new_day = next(iter(state.itinerary.days), None)
        # A repair without a usable answer hands the saved day back
        is_new = new_day is not None and all(new_day is not d for d in original.days)

        # Only this day is written, so changes made to the plan meanwhile are kept
        if is_new and await itinerary_repo.update_day(original.id, new_day):
            itinerary_id = original.id
            state.emit(
                {
                    "type": "done",
                    "id": itinerary_id,
                    "kb_miss": state.kb_miss,
                    "is_complete": original.is_complete(),
                }
            )
        else:
            state.emit(
                {
                    "type": "error",
                    "message": "This day could not be regenerated. Your saved day was kept.",
                }
            )
    else:
        itinerary_id = await itinerary_repo.save(state.itinerary)
        state.itinerary.id = itinerary_id

        state.emit(
            {
                "type": "done",
                "id": itinerary_id,
                "kb_miss": state.kb_miss,
                "day_count": len(state.itinerary.days),
                "is_complete": state.itinerary.is_complete(),
            }
        )

    state.record_trace(
        TraceEvent(
            node="finalize",
            timestamp=datetime.now(timezone.utc),
            duration_ms=(time.monotonic() - t0) * 1000,
            metadata={"itinerary_id": itinerary_id},
        )
    )
    return state
