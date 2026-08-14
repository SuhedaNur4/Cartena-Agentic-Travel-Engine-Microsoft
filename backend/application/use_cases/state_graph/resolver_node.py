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
        
    contexts = []
    first_lat = None
    first_lon = None
    
    for dest_name in state.request.destinations:
        ctx = await resolver.resolve(dest_name)
        if ctx:
            contexts.append(ctx.grounding_text)
            if first_lat is None:
                first_lat = ctx.lat
                first_lon = ctx.lon
            
    if contexts:
        # Join multiple destination contexts if it's a multi-city trip
        state.registry_context = {
            "grounding": " ".join(contexts),
            "lat": first_lat,
            "lon": first_lon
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
