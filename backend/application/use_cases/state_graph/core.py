"""
State Graph: Core Engine

Custom agentic orchestration engine — built without third-party frameworks.

Design principles:
    - All control flow is deterministic Python, not LLM-driven.
    - The LLM is a single node in the graph, not the orchestrator.
    - Nodes are pure async functions; the engine sequences and routes them.
    - WorkflowState is the single source of truth; nodes never communicate
      directly with each other.

Graph topology:
    START
      ↓
    planner_node
      ↓
    constraint_node
      ↓
    retriever_node
      ↓
    generator_node
      ↓
    parser_node
      ↓
    validator_node
      ├─ success  ──→ finalize_node  ──→ END
      └─ repair   ──→ repair_node
                          ↓
                    generator_node   (loop back, up to MAX_REPAIR_ATTEMPTS)
      └─ failed   ──→ END  (error event already in state.sse_events)
"""

from __future__ import annotations

import logging
from typing import Any, AsyncIterator

from backend.application.ports.embedding_port import IEmbeddingClient
from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.application.ports.llm_port import ILLMClient
from backend.application.ports.online_adapter_port import IOnlineAdapter
from backend.application.ports.vector_store_port import IVectorStore
from backend.application.use_cases.state_graph.nodes import (
    constraint_node,
    finalize_node,
    generator_node,
    parser_node,
    planner_node,
    retriever_node,
    optimize_node,
    validator_node,
    repair_node,
    transport_research_node,
)
from backend.application.use_cases.state_graph.resolver_node import resolver_node
from backend.application.use_cases.state_graph.router import (
    route_after_parser,
    route_after_optimizer,
    route_after_validator,
)
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.domain.models.trip_request import TripRequest

logger = logging.getLogger(__name__)


class StateGraphEngine:
    """
    Custom agentic orchestration engine for Cartena's travel planning workflow.

    The engine wires together all infrastructure adapters, executes nodes in
    the defined topological order, and handles conditional routing through the
    Repair Loop.  It yields SSE-ready event dicts as an async generator so that
    FastAPI can stream them to the client with zero buffering delay.

    Usage:
        engine = StateGraphEngine(llm, embeddings, vector_store, repo)
        async for event in engine.run(trip_request):
            yield event  # SSE dict
    """

    def __init__(
        self,
        llm_client: ILLMClient,
        embedding_client: IEmbeddingClient,
        vector_store: IVectorStore,
        itinerary_repo: IItineraryRepository,
        online_adapters: list[IOnlineAdapter] | None = None,
        checkpoint_repo: Any | None = None,
        trace_repo: Any | None = None,
        knowledge_service: Any | None = None,
        registry_resolver: Any | None = None,
        transport_service: Any | None = None,
        route_leg_builder: Any | None = None,
    ) -> None:
        self._llm = llm_client
        self._knowledge_service = knowledge_service
        self._registry_resolver = registry_resolver
        self._transport_service = transport_service
        self._route_leg_builder = route_leg_builder
        self._embeddings = embedding_client
        self._vector_store = vector_store
        self._repo = itinerary_repo
        self._online_adapters = online_adapters or []
        self._checkpoint_repo = checkpoint_repo
        self._trace_repo = trace_repo

    async def run(
        self,
        request: TripRequest | None = None,
        workflow_id: str | None = None,
        planning_mode: str = "full",
        original_itinerary=None,
        target_days: list[int] | None = None,
        user_replan_reason: str = "",
    ) -> AsyncIterator[dict]:
        """
        Execute the full agentic workflow and yield SSE events.

        Each node may append events to state.sse_events; this method drains
        the queue after every node call so the client sees real-time progress.
        """
        state = None
        if workflow_id and self._checkpoint_repo:
            state = await self._checkpoint_repo.get(workflow_id)
        if not state:
            if not request:
                yield {
                    "type": "error",
                    "message": "TripRequest is required for new workflows.",
                }
                return
            state = WorkflowState(
                request=request,
                planning_mode=planning_mode,
                original_itinerary=original_itinerary,
                target_days=target_days or [],
                user_replan_reason=user_replan_reason,
            )
            if workflow_id:
                state.workflow_id = workflow_id

        async def drain() -> AsyncIterator[dict]:
            """Flush all pending SSE events from state to the caller."""
            while state.sse_events:
                yield state.sse_events.pop(0)

        async def save_checkpoint(next_node: str) -> None:
            """Save the current state with the node to resume from on next run."""
            if self._checkpoint_repo:
                state.resume_from_node = next_node
                await self._checkpoint_repo.save(state.workflow_id, state)

        # Record if this run was resumed (for trace metadata)
        was_resumed = bool(state.resume_from_node)
        resume_target = state.resume_from_node

        async def _save_trace(final_status: str) -> None:
            """Converts state trace events into a WorkflowTrace and persists it."""
            if not self._trace_repo:
                return

            from backend.domain.models.trace import (
                WorkflowTrace,
                TraceEvent as DomainTraceEvent,
            )
            from datetime import datetime

            domain_events = []
            for ev in state.trace_events:
                domain_ev = DomainTraceEvent(
                    timestamp=ev.timestamp,
                    node=ev.node,
                    duration_ms=ev.duration_ms,
                    planning_mode=state.planning_mode,
                    repair_count=state.repair_attempts,
                    workflow_status=state.workflow_status,
                    validation_result=(
                        state.violation_report.is_valid
                        if state.violation_report
                        else None
                    ),
                    model_name=(
                        self._llm.model_name
                        if hasattr(self._llm, "model_name")
                        else None
                    ),
                    error_type=None,
                    metadata=dict(ev.metadata),
                )
                domain_events.append(domain_ev)

            if domain_events and was_resumed:
                domain_events[0].metadata["resumed"] = True
                domain_events[0].metadata["resume_from_node"] = resume_target

            total_duration = sum(e.duration_ms for e in domain_events)
            trace = WorkflowTrace(
                workflow_id=state.workflow_id,
                start_time=(
                    domain_events[0].timestamp if domain_events else datetime.utcnow()
                ),
                end_time=datetime.utcnow(),
                events=domain_events,
                final_status=final_status,
                total_duration_ms=total_duration,
            )
            try:
                await self._trace_repo.save(trace)
            except Exception as e:
                logger.error("Failed to save trace: %s", e)

        # If resuming, we skip all nodes until we hit the resume target
        skip = bool(state.resume_from_node)

        try:
            # ── Phase 1: Context Gathering ─────────────────────────────────────
            if skip and state.resume_from_node == "resolver":
                skip = False
            if not skip:
                if self._registry_resolver:
                    state = await resolver_node(state, self._registry_resolver)
                await save_checkpoint("constraint_analysis")
                async for event in drain():
                    yield event

            if skip and state.resume_from_node == "constraint_analysis":
                skip = False
            if not skip:
                state = await constraint_node(state)
                await save_checkpoint("transport_research")
                async for event in drain():
                    yield event

            if skip and state.resume_from_node == "transport_research":
                skip = False
            if not skip:
                state = await transport_research_node(
                    state,
                    transport_service=self._transport_service,
                    route_leg_builder=self._route_leg_builder,
                )
                await save_checkpoint("planner")
                async for event in drain():
                    yield event

            if skip and state.resume_from_node == "planner":
                skip = False
            if not skip:
                state = await planner_node(state, self._online_adapters)
                await save_checkpoint("retriever")
                async for event in drain():
                    yield event

            if skip and state.resume_from_node == "retriever":
                skip = False
            if not skip:
                state = await retriever_node(state, self._knowledge_service)
                await save_checkpoint("generator")
                async for event in drain():
                    yield event

            # ── Phase 2: Generation + Validation (with Repair Loop) ────────────
            import asyncio
            import time
            from backend.domain.models.itinerary import Itinerary

            # 1. Build city-scoped segments
            segments = []
            if state.request and getattr(state.request, "allocations", None):
                current_day = 1
                for city, days_count in state.request.allocations.items():
                    segment_days = list(range(current_day, current_day + days_count))
                    segments.append({"city": city, "days": segment_days})
                    current_day += days_count
            else:
                # Fallback if no allocations
                segments = [{"city": d, "days": []} for d in (state.request.destinations if state.request else [])]

            # Preserve global contexts
            global_rag = list(state.rag_chunks)
            global_weather = list(state.online_context)
            global_transport = list(state.city_transport_facts)
            
            merged_itinerary = Itinerary(
                trip_request=state.request,
                days=[],
                model_used=self._llm.model_name
            )

            # 2. Iterate over segments
            for segment_index, segment in enumerate(segments):
                city = segment["city"]
                state.target_city = city
                state.target_days = segment["days"]
                state.repair_attempts = 0
                state.itinerary = None
                state.parsed_itinerary = None

                # Scope context for THIS city (case-insensitive substring match)
                state.rag_chunks = [c for c in global_rag if city.lower() in c.lower()]
                state.online_context = global_weather  # Weather is usually global or lacks city name in our adapter
                state.city_transport_facts = [
                    f for f in global_transport 
                    if getattr(f, "city", "").lower() == city.lower()
                ]

                while True:
                    if skip and state.resume_from_node == "generator":
                        skip = False
                    if not skip:
                        t0 = time.time()
                        logger.info(f"[STAGE] Generating itinerary ({city}) | [LLM] started...")
                        
                        # Emit segmented SSE event
                        state.emit({"type": "stage", "name": f"Generating itinerary ({city})", "city": city})

                        generator_task = asyncio.create_task(
                            generator_node(state, self._llm)
                        )
                        while not generator_task.done():
                            async for event in drain():
                                yield event
                            await asyncio.sleep(0.05)

                        state = generator_task.result()
                        logger.info(
                            f"[STAGE] Generating itinerary ({city}) | [Latency] {(time.time() - t0)*1000:.0f} ms"
                        )
                        async for event in drain():
                            yield event

                        await save_checkpoint("parser")

                    if skip and state.resume_from_node == "parser":
                        skip = False
                    if not skip:
                        t0 = time.time()
                        state = await parser_node(state, self._llm)
                        logger.info(
                            f"[STAGE] Parsing ({city}) | [Latency] {(time.time() - t0)*1000:.0f} ms"
                        )
                        async for event in drain():
                            yield event

                        next_after_parser = route_after_parser(state)
                        if next_after_parser == "failed":
                            await _save_trace("FAILED")
                            return
                        await save_checkpoint("optimizer")

                    if skip and state.resume_from_node == "optimizer":
                        skip = False
                    if not skip:
                        state = await optimize_node(state)
                        async for event in drain():
                            yield event

                        next_after_optimizer = route_after_optimizer(state)
                        if next_after_optimizer == "failed":
                            await _save_trace("FAILED")
                            return
                        await save_checkpoint("validator")

                    if skip and state.resume_from_node == "validator":
                        skip = False
                    if not skip:
                        state = await validator_node(state)
                        async for event in drain():
                            yield event

                    # We are definitely past the resume point once we hit validation logic
                    skip = False

                    next_after_validator = route_after_validator(state)

                    if next_after_validator == "failed":
                        error_msg = f"Validation failure in {city}. Generation Failed due to validation errors."
                        if (
                            state.violation_report
                            and state.violation_report.hard_violations
                        ):
                            error_msg += " Violations: " + " | ".join(
                                state.violation_report.hard_violations
                            )
                        yield {"type": "error", "message": error_msg}
                        await _save_trace("FAILED")
                        return
                    
                    if next_after_validator == "finalize":
                        # Break out of repair loop, segment successful
                        break

                    if next_after_validator == "repair":
                        # HITL TRIGGER
                        if (
                            state.violation_report
                            and getattr(state.violation_report, "severity", "ERROR")
                            == "CRITICAL"
                        ):
                            state.workflow_status = "WAITING_HUMAN"
                            # Resume from constraint_analysis because human resolution updates inputs
                            await save_checkpoint("constraint_analysis")
                            logger.warning(
                                "HITL triggered for %s. Suspending workflow %s.", city, state.workflow_id
                            )
                            yield {
                                "type": "human_review_required",
                                "workflow_id": state.workflow_id,
                                "violations": state.violation_report.hard_violations,
                                "resolutions": [
                                    r.__dict__ for r in state.violation_report.resolutions
                                ],
                                "message": f"Critical violation detected in {city}. Human authority required.",
                            }
                            # We do NOT save a failed trace here, we just suspend.
                            return

                        await save_checkpoint("repair")
                        state = await repair_node(state)
                        await save_checkpoint("generator")
                        async for event in drain():
                            yield event
                        continue

                    logger.error(
                        "Repair loop exhausted after %d attempts for '%s'.",
                        state.repair_attempts,
                        city
                    )
                    yield {
                        "type": "error",
                        "message": (
                            f"Generation failure: Could not produce a valid itinerary for {city} after "
                            f"{state.repair_attempts} repair attempt(s). Please try again."
                        ),
                    }
                    await _save_trace("FAILED")
                    return

                # Segment loop completed successfully, merge it
                if state.itinerary and state.itinerary.days:
                    merged_itinerary.days.extend(state.itinerary.days)
                
            # All segments completed
            state.itinerary = merged_itinerary
            
            # Finalize node for global save
            await save_checkpoint("finalize")
            state = await finalize_node(state, self._repo)
            # Clear resume node on completion so it doesn't resume again
            await save_checkpoint("")
            async for event in drain():
                yield event
            await _save_trace("SUCCESS")
            return

        except Exception as exc:  # noqa: BLE001
            logger.exception("Unhandled exception in StateGraphEngine: %s", exc)
            yield {"type": "error", "message": str(exc)}
            await _save_trace("EXCEPTION")
