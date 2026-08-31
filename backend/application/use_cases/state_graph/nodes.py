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

import collections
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
from backend.application.services.route_leg_builder import RouteLegBuilder
from backend.application.services.poi_search_service import POISearchService
from backend.domain.models.poi import POISearchQuery
from backend.domain.services import constraint_map as constraint_map_svc
from backend.domain.services import itinerary_parser, prompt_builder
from backend.domain.services.city import normalize_city
from backend.domain.services.validator import ItineraryValidator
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

    # Phase 7B: Discover real POIs via POISearchService (with search expansion)
    poi_count = 0
    if poi_discovery and state.request and hasattr(state.request, "resolved_destinations"):
        poi_service = POISearchService(provider=poi_discovery)

        # Derive categories from user interests
        _INTEREST_CATEGORY_MAP = {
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
        categories_set: set[str] = set()
        for interest in (state.request.interests or []):
            key = interest.value.lower() if hasattr(interest, "value") else str(interest).lower()
            mapped = _INTEREST_CATEGORY_MAP.get(key)
            if mapped:
                categories_set.update(mapped)
            else:
                categories_set.add(key)
        # Always include food and culture for solid itinerary grounding
        categories_set.update(["food", "culture", "nature"])
        categories = list(categories_set)

        from backend.domain.services.poi_normalizer import POINormalizer
        from backend.domain.models.bounding_box import BoundingBox
        from backend.domain.services.poi_registry import POIRegistry
        import dataclasses

        normalizer = POINormalizer()
        all_assigned_pois = []

        for dest_name, canonical_place in state.request.resolved_destinations.items():
            if canonical_place.is_verified and canonical_place.latitude and canonical_place.longitude:
                try:
                    from backend.domain.services.geographic_clustering import cluster_pois, assign_clusters_to_days
                    
                    query = POISearchQuery(
                        location=canonical_place,
                        categories=categories,
                        intent_keywords=[],  # Intent expansion reserved for future (7C/7D)
                    )
                    raw_venues = await poi_service.find_venues(query)
                    
                    bbox = canonical_place.bbox or BoundingBox.from_center(
                        canonical_place.latitude, canonical_place.longitude, radius_km=30.0
                    )
                    
                    verified_pois = []
                    for v in raw_venues:
                        norm_p = normalizer.normalize(v, canonical_place)
                        if normalizer.is_valid_for_destination(norm_p, canonical_place, bbox):
                            verified_pois.append(norm_p)
                            state.discovered_pois[norm_p.name] = v  # Keep original DiscoveredPOI mapped by name just in case
                            poi_count += 1
                        
                    # Group by geography and assign to the days allocated for this destination
                    clusters = cluster_pois(verified_pois)
                    
                    # Find which global days belong to this destination
                    expected_mapping = state.constraints.get("expected_day_mapping", {})
                    dest_days = [day_num for day_num, d_name in expected_mapping.items() if d_name.lower() in dest_name.lower() or dest_name.lower() in d_name.lower()]
                    if not dest_days and state.request:
                        if len(state.request.destinations) == 1 or len(state.request.resolved_destinations) == 1:
                            dest_days = list(range(1, state.request.duration_days + 1))
                    
                    if dest_days:
                        # assign_clusters_to_days returns dict mapping 1-indexed (1 to len(dest_days)) to POIs
                        daily_clusters = assign_clusters_to_days(clusters, len(dest_days))
                        for local_day_idx, cluster_pois_list in daily_clusters.items():
                            global_day = dest_days[local_day_idx - 1]
                            for p in cluster_pois_list:
                                p_assigned = dataclasses.replace(p, day=global_day)
                                all_assigned_pois.append(p_assigned)
                            
                except Exception as exc:
                    logger.warning("POI Discovery failed (non-fatal) for %s: %s", dest_name, exc)

        # Build the Registry and daily contexts
        registry = POIRegistry(all_assigned_pois)
        state.poi_registry = registry
        
        total_days = state.request.duration_days if state.request else 0
        all_days = list(range(1, total_days + 1)) if total_days > 0 else (state.target_days or [1])
        for day in all_days:
            # Format Activities
            act_descs = []
            for p in registry.filter_activities(day):
                desc = f" - {p.name} ({p.category})"
                if p.formatted_address: desc += f", {p.formatted_address}"
                act_descs.append(desc)
            state.daily_poi_context[day] = act_descs
            
            # Format Dining
            din_descs = []
            for p in registry.filter_dining(day):
                desc = f" - {p.name} ({p.category})"
                if p.formatted_address: desc += f", {p.formatted_address}"
                din_descs.append(desc)
            state.daily_dining_context[day] = din_descs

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

            grounding = state.registry_context.get("grounding")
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
                raise RuntimeError(f"Destination '{dest}' could not be resolved.")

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

    try:
        async def consume_stream():
            nonlocal full_response, first_token_received
            async for token in llm_client.stream(
                state.system_prompt,
                user_prompt,
                expected_days=expected_days_count,
                repair_attempt=state.repair_attempts,
            ):
                if not first_token_received:
                    logger.info("[LLM FIRST TOKEN]")
                    first_token_received = True

                full_response += token
                state.emit({"type": "chunk", "content": token})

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


def _synthesize_fallback_day(
    day_number: int,
    city: str,
    used_pois: set[str] | None = None,
) -> Day:
    """Synthesizes a valid, category-grounded fallback day for missing days."""
    from backend.domain.models.itinerary import ActivityBlock, Day, MealSuggestion
    from backend.domain.models.trip_request import BudgetLevel
    from pathlib import Path
    import json

    if used_pois is None:
        used_pois = set()

    canonical_path = Path(__file__).resolve().parents[4] / "data" / "canonical_pois.json"
    act_pois = []
    din_pois = []
    if canonical_path.exists():
        try:
            with open(canonical_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            norm_city = city.lower().split(",")[0].strip()
            city_pois = data.get(norm_city, [])
            for p in city_pois:
                sub = p.get("sub_category", "")
                if sub == "activity" and p.get("name", "").lower() not in used_pois:
                    act_pois.append(p)
                elif sub == "dining" and p.get("name", "").lower() not in used_pois:
                    din_pois.append(p)
        except Exception:
            pass

    def _get_act(idx: int, slot: str) -> ActivityBlock:
        if idx < len(act_pois):
            p = act_pois[idx]
            used_pois.add(p["name"].lower())
            return ActivityBlock(
                description=f"Explore {p['name']}, a prominent landmark in {city}.",
                location=p["name"],
                why_recommended=f"Iconic {p.get('category', 'attraction')} in {city}.",
                duration_estimate="2-3 hours",
                city=city,
                lat=p.get("latitude"),
                lon=p.get("longitude"),
                is_verified=True,
            )
        fallbacks = {
            "morning": (f"Visit cultural highlights and historic landmarks in {city}.", f"{city} Historic Center"),
            "afternoon": (f"Stroll through scenic districts and discover local arts in {city}.", f"{city} Arts Quarter"),
            "evening": (f"Enjoy the evening atmosphere and culinary scene in {city}.", f"{city} Waterfront Promenade"),
        }
        desc, loc = fallbacks.get(slot, (f"Explore {city} {slot} highlights.", f"{city} Center"))
        return ActivityBlock(
            description=desc,
            location=loc,
            why_recommended=f"Essential {slot} exploration in {city}.",
            duration_estimate="2 hours",
            city=city,
        )

    morning = _get_act(0, "morning")
    afternoon = _get_act(1, "afternoon")
    evening = _get_act(2, "evening")

    b_ven = din_pois[0]["name"] if len(din_pois) > 0 else ""
    b_lat = din_pois[0].get("latitude") if len(din_pois) > 0 else None
    b_lon = din_pois[0].get("longitude") if len(din_pois) > 0 else None

    l_ven = din_pois[1]["name"] if len(din_pois) > 1 else ""
    l_lat = din_pois[1].get("latitude") if len(din_pois) > 1 else None
    l_lon = din_pois[1].get("longitude") if len(din_pois) > 1 else None

    d_ven = din_pois[2]["name"] if len(din_pois) > 2 else ""
    d_lat = din_pois[2].get("latitude") if len(din_pois) > 2 else None
    d_lon = din_pois[2].get("longitude") if len(din_pois) > 2 else None

    return Day(
        day_number=day_number,
        title=f"{city} Highlights & Cultural Discovery",
        city=city,
        morning=morning,
        afternoon=afternoon,
        evening=evening,
        meals=MealSuggestion(
            breakfast=f"Breakfast at {b_ven}" if b_ven else f"Breakfast in {city}",
            lunch=f"Lunch at {l_ven}" if l_ven else f"Lunch in {city}",
            dinner=f"Dinner at {d_ven}" if d_ven else f"Dinner in {city}",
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
        budget_estimate=BudgetLevel.MEDIUM,
        tips=[
            f"Check opening hours for popular attractions in {city}.",
            f"Use local public transit or walk between attractions in {city}.",
        ],
    )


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

        # Definitively fix DURATION_MISMATCH by truncating hallucinated extra days.
        # During a targeted repair, target_days are the MISSING days only — so we
        # expect the LLM to return exactly len(target_days) new day blocks.
        # For a fresh generation pass (repair_attempts == 0), use the full expected count.
        has_duration_mismatch_repair = (
            state.repair_attempts > 0
            and state.target_days
            and state.violation_report
            and any("[DURATION_MISMATCH]" in v for v in (state.violation_report.hard_violations or []))
        )
        if has_duration_mismatch_repair:
            # Expect only the missing days from the LLM
            expected_days = len(state.target_days)
        elif state.repair_attempts > 0 and state.target_days:
            expected_days = len(state.target_days)
        else:
            expected_days = state.constraints.get("expected_days") if state.constraints else state.request.duration_days

        parsed_itinerary = itinerary_parser.parse(
            raw_response=state.generated_text,
            trip_request=state.request,
            model_used=llm_client.model_name,
            day_to_city=day_to_city,
            expected_days=expected_days,
        )
            
        if expected_days and len(parsed_itinerary.days) > expected_days:
            logger.warning(f"Truncating {len(parsed_itinerary.days)} generated days to expected {expected_days} days.")
            parsed_itinerary.days = parsed_itinerary.days[:expected_days]


        # Targeted Repair Merge: If we just repaired specific days, merge them into the original itinerary
        if state.repair_attempts > 0 and state.target_days and state.original_itinerary:
            merged_days = []
            segment_expected_days = []
            if getattr(state, "is_global_repair", False):
                # For global repairs, we must merge into the full itinerary
                segment_expected_days = list(range(1, state.request.duration_days + 1))
            elif state.request and getattr(state.request, "allocations", None) and state.target_city:
                current_day = 1
                for city, days_count in state.request.allocations.items():
                    if city == state.target_city:
                        segment_expected_days = list(range(current_day, current_day + days_count))
                        break
                    current_day += days_count
            
            if not segment_expected_days:
                segment_expected_days = list(range(1, state.request.duration_days + 1))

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

    if state.itinerary is None:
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
    expected_days = state.request.duration_days
    if state.request and getattr(state.request, "allocations", None) and state.target_city:
        for city, days_count in state.request.allocations.items():
            if city == state.target_city:
                expected_days = days_count
                break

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

    # Backup the original itinerary for merging later
    state.original_itinerary = state.itinerary

    # Identify which days to repair
    target_days = getattr(state.violation_report, "target_days", []) if state.violation_report else []
    
    segment_expected_days = []
    if state.request and getattr(state.request, "allocations", None) and state.target_city:
        current_day = 1
        for city, days_count in state.request.allocations.items():
            if city == state.target_city:
                segment_expected_days = list(range(current_day, current_day + days_count))
                break
            current_day += days_count
            
    if not segment_expected_days:
        segment_expected_days = list(range(1, state.request.duration_days + 1))
        
    original_target_days = segment_expected_days

    # Also repair any missing days
    if state.itinerary:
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
    if state.planning_mode == "PARTIAL" and state.original_itinerary:
        target = state.target_days[0] if state.target_days else 1
        new_day = next(
            (d for d in state.itinerary.days if d.day_number == target), None
        )
        if not new_day and state.itinerary.days:
            new_day = state.itinerary.days[0]
            new_day.day_number = target

        if new_day:
            new_day.day_number = target
            for i, d in enumerate(state.original_itinerary.days):
                if d.day_number == target:
                    state.original_itinerary.days[i] = new_day
                    break

            state.original_itinerary.id = (
                state.original_itinerary.id or state.itinerary.id
            )
            itinerary_id = await itinerary_repo.save(state.original_itinerary)

            import dataclasses

            state.emit(
                {
                    "type": "done",
                    "id": itinerary_id,
                    "day": dataclasses.asdict(new_day),
                    "kb_miss": state.kb_miss,
                    "is_complete": state.original_itinerary.is_complete(),
                }
            )
        else:
            state.emit(
                {"type": "error", "message": "Failed to extract regenerated day."}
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
