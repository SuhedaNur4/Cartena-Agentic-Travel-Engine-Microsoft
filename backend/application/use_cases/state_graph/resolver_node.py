"""
State Graph Node: Destination Resolver
Resolves the requested destinations into geographic contexts using the Destination Registry.
"""

from __future__ import annotations

import logging
import time

from backend.application.use_cases.state_graph.state import TraceEvent, WorkflowState
from backend.domain.services.destination_resolver import DestinationResolver

logger = logging.getLogger(__name__)


async def resolver_node(
    state: WorkflowState, resolver: DestinationResolver
) -> WorkflowState:
    """
    Looks up each destination in the trip request using the Destination Registry
    to ground the LLM with exact geographic coordinates and regions.
    """
    start_time = time.time()

    if not state.request or not state.request.destinations:
        return state

    contexts: dict[str, str] = {}
    first_lat = None
    first_lon = None

    if not hasattr(state, "constraints") or state.constraints is None:
        state.constraints = {}
    state.constraints["city_coordinates"] = {}

    for dest_name in state.request.destinations:
        if hasattr(state.request, "resolved_destinations") and dest_name in state.request.resolved_destinations:
            canonical = state.request.resolved_destinations[dest_name]
            if canonical.is_verified:
                grounding_text = f"Destination: {canonical.display_name}. Coordinates: {canonical.latitude}, {canonical.longitude}."
                contexts[dest_name] = grounding_text
                if canonical.latitude is not None and canonical.longitude is not None:
                    state.constraints["city_coordinates"][dest_name.lower()] = (canonical.latitude, canonical.longitude)
                if first_lat is None:
                    first_lat = canonical.latitude
                    first_lon = canonical.longitude
        else:
            # Fallback for tests or missing integration
            ctx = await resolver.resolve(dest_name)
            if ctx:
                contexts[dest_name] = ctx.grounding_text
                if ctx.lat is not None and ctx.lon is not None:
                    state.constraints["city_coordinates"][dest_name.lower()] = (ctx.lat, ctx.lon)
                if first_lat is None:
                    first_lat = ctx.lat
                    first_lon = ctx.lon

    if contexts:
        # Join multiple destination contexts if it's a multi-city trip
        state.registry_context = {
            "grounding": " ".join(contexts.values()),
            "by_destination": contexts,
            "lat": first_lat,
            "lon": first_lon,
        }
    else:
        state.registry_context = {}

    duration = (time.time() - start_time) * 1000
    state.trace_events.append(
        TraceEvent(
            node="resolver",
            duration_ms=duration,
            metadata={"resolved_count": len(contexts)},
        )
    )

    state.sse_events.append({"type": "stage", "name": "Resolving destination context"})

    return state
