"""
API Router: POST /api/v1/generate

Streams itinerary generation as Server-Sent Events (SSE).
This router is intentionally thin — validation only, then delegates to use case.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from backend.api.dependencies import get_generate_use_case, get_destination_resolver, get_place_resolver
from backend.api.schemas.requests import TripRequestDTO
from backend.application.use_cases.generate_itinerary import GenerateItineraryUseCase
from backend.application.ports.place_resolver_port import IPlaceResolver
from backend.domain.services.trip_context_validator import TripContextValidator
from backend.domain.services.destination_resolver import DestinationResolver
from backend.infrastructure.observability.metrics import GenerationMetric, get_metrics_collector

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/generate",
    summary="Generate a travel itinerary (streaming SSE)",
    response_description="Server-Sent Events stream of itinerary chunks",
)
async def generate_itinerary(
    body: TripRequestDTO,
    request: Request,
    use_case: GenerateItineraryUseCase = Depends(get_generate_use_case),
    resolver: DestinationResolver = Depends(get_destination_resolver),
    place_resolver: IPlaceResolver = Depends(get_place_resolver),
) -> StreamingResponse:
    """
    Accepts trip parameters and streams the AI-generated itinerary via SSE.

    SSE Event types:
    - `stage`    — Stage transition announcement
    - `chunk`    — Raw LLM token
    - `context`  — RAG metadata (kb_chunks count, kb_miss flag)
    - `done`     — Generation complete (includes itinerary id)
    - `error`    — Pipeline error (sanitized client payload)
    """
    trip_request = body.to_domain()

    # Phase 1: Geographic Grounding (Place Resolution)
    # This securely enriches the domain request BEFORE entering the core state graph.
    resolved_dests = {}
    for dest in trip_request.destinations:
        resolved = await place_resolver.resolve(dest)
        resolved_dests[dest] = resolved
    trip_request.resolved_destinations.update(resolved_dests)

    request_id = getattr(request.state, "correlation_id", None) or str(uuid.uuid4())
    logger.info(f"[GENERATION START] request_id={request_id}")

    if trip_request.trip_context:
        t0 = time.time()
        result = await TripContextValidator.validate(
            trip_request.trip_context, trip_request.destinations, resolver
        )
        logger.info(
            f"[STAGE] Validation (Pre-flight) | [Latency] {(time.time() - t0)*1000:.0f} ms"
        )
        if not result.is_valid:
            logger.warning(f"Pre-flight validation failed: {result.violations}")
            # We must fail fast with HTTP 422 before the stream starts
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "TRIP_CONTEXT_INVALID",
                    "violations": [
                        {
                            "code": v.code,
                            "message": v.message,
                            "suggestion": v.suggestion,
                        }
                        for v in result.violations
                        if v.is_hard_block
                    ],
                },
            )

    async def event_stream():
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        done_sentinel = object()
        exception_holder = []
        start_time = time.time()
        stage_latencies_ms: dict[str, float] = {}
        completed_successfully = False
        was_cancelled = False

        async def producer():
            gen = None
            current_stage_name = None
            last_stage_t = start_time
            try:
                gen = use_case.execute(trip_request)
                async for event in gen:
                    now = time.time()
                    if isinstance(event, dict):
                        if "request_id" not in event:
                            event["request_id"] = request_id
                        if event.get("type") == "stage":
                            if current_stage_name:
                                stage_latencies_ms[current_stage_name] = round(
                                    (now - last_stage_t) * 1000, 2
                                )
                            current_stage_name = event.get("name", "unknown")
                            last_stage_t = now
                    await queue.put(event)
                if current_stage_name:
                    stage_latencies_ms[current_stage_name] = round(
                        (time.time() - last_stage_t) * 1000, 2
                    )
            except (asyncio.CancelledError, GeneratorExit):
                raise
            except Exception as e:
                exception_holder.append(e)
            finally:
                if gen is not None and hasattr(gen, "aclose"):
                    try:
                        await gen.aclose()
                    except Exception:
                        pass
                try:
                    await queue.put(done_sentinel)
                except Exception:
                    pass

        producer_task = asyncio.create_task(producer())

        try:
            while True:
                item = await queue.get()
                if item is done_sentinel:
                    completed_successfully = True
                    break
                yield f"data: {json.dumps(item, default=str)}\n\n"

            if exception_holder:
                completed_successfully = False
                exc = exception_holder[0]
                logger.exception(f"[GENERATION ERROR] request_id={request_id} unhandled error: %s", exc)
                clean_message = "An error occurred during itinerary generation. Please try again."
                raw_msg = str(exc)
                if raw_msg and "\\" not in raw_msg and "/" not in raw_msg and len(raw_msg) < 150:
                    clean_message = raw_msg

                error_event = {
                    "type": "error",
                    "error_type": "GENERATION_FAILURE",
                    "message": clean_message,
                    "stage": getattr(exc, "stage", "unknown"),
                    "request_id": request_id,
                }
                yield f"data: {json.dumps(error_event, default=str)}\n\n"

        except (asyncio.CancelledError, GeneratorExit):
            was_cancelled = True
            logger.info(f"[GENERATION CANCELLED/DISCONNECTED] request_id={request_id}")
            if not producer_task.done():
                producer_task.cancel()
            raise
        finally:
            if not producer_task.done():
                producer_task.cancel()

            # Record telemetry metric
            total_latency_ms = round((time.time() - start_time) * 1000, 2)
            status = "SUCCESS" if completed_successfully and not exception_holder else (
                "CANCELLED" if was_cancelled else "FAILED"
            )
            err_msg = str(exception_holder[0]) if exception_holder else None
            metric = GenerationMetric(
                request_id=request_id,
                destinations=trip_request.destinations,
                duration_days=trip_request.duration_days,
                total_latency_ms=total_latency_ms,
                stage_latencies_ms=stage_latencies_ms,
                status=status,
                error_message=err_msg,
            )
            get_metrics_collector().record_generation(metric)

            logger.info(
                f"[GENERATION FINISHED/CLOSED] request_id={request_id} "
                f"status={status} total_latency_ms={total_latency_ms:.1f}"
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Request-ID": request_id,
        },
    )
