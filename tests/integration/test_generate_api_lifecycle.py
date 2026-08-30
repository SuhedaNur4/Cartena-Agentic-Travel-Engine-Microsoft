"""
Integration tests for FastAPI POST /api/v1/generate SSE lifecycle hardening.
Verifies SSE streaming, cancellation/disconnect propagation, sanitized error reporting,
concurrent request isolation, and persistence prevention on abort.
"""

import asyncio
import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.api.v1.routers import generate as generate_router
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock
from backend.application.use_cases.generate_itinerary import GenerateItineraryUseCase
from backend.application.ports.place_resolver_port import IPlaceResolver
from backend.domain.services.destination_resolver import DestinationResolver


@pytest.fixture
def mock_trip_request():
    return TripRequest(
        destinations=("Kyoto",),
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        notes="",
    )


@pytest.fixture
def mock_valid_itinerary(mock_trip_request):
    return Itinerary(
        trip_request=mock_trip_request,
        days=[
            Day(
                day_number=1,
                title="Kyoto Day 1",
                morning=ActivityBlock(description="Kinkaku-ji"),
                afternoon=ActivityBlock(description="Gion"),
                evening=ActivityBlock(description="Pontocho"),
                meals={"breakfast": "Cafe", "lunch": "Ramen", "dinner": "Kaiseki"},
                budget_estimate="MEDIUM",
                tips=["Walk early"],
            ),
            Day(
                day_number=2,
                title="Kyoto Day 2",
                morning=ActivityBlock(description="Fushimi Inari"),
                afternoon=ActivityBlock(description="Kiyomizu-dera"),
                evening=ActivityBlock(description="Downtown"),
                meals={"breakfast": "Bakery", "lunch": "Udon", "dinner": "Sushi"},
                budget_estimate="MEDIUM",
                tips=["Wear walking shoes"],
            ),
        ],
        model_used="test-model",
    )


@pytest.fixture
def mock_place_resolver():
    from backend.domain.models.place import CanonicalPlace
    resolver = AsyncMock(spec=IPlaceResolver)
    resolver.resolve.return_value = CanonicalPlace(
        raw_query="Kyoto",
        name="Kyoto",
        display_name="Kyoto, Japan",
        country="Japan",
        country_code="jp",
        administrative_area="Kyoto",
        district=None,
        latitude=35.0116,
        longitude=135.7681,
        place_type="city",
        is_verified=True,
    )
    return resolver


@pytest.fixture
def mock_destination_resolver():
    resolver = MagicMock(spec=DestinationResolver)
    resolver.resolve.return_value = None
    return resolver


def create_test_app(mock_use_case, mock_place_resolver, mock_destination_resolver):
    app = FastAPI()
    app.include_router(generate_router.router, prefix="/api/v1")
    app.dependency_overrides[generate_router.get_generate_use_case] = lambda: mock_use_case
    app.dependency_overrides[generate_router.get_place_resolver] = lambda: mock_place_resolver
    app.dependency_overrides[generate_router.get_destination_resolver] = lambda: mock_destination_resolver
    return app


# ── Test 1: SSE Event Format & JSON Structure ──────────────────────────────

@pytest.mark.asyncio
async def test_generate_sse_event_format(
    mock_place_resolver, mock_destination_resolver
):
    """
    Scenario: Normal streaming generation.
    Expected: Events stream in SSE format 'data: {JSON}\n\n' with valid types and request_id.
    """
    mock_use_case = MagicMock(spec=GenerateItineraryUseCase)

    async def fake_events(*args, **kwargs):
        yield {"type": "stage", "name": "Resolving destinations"}
        yield {"type": "context", "kb_chunks": 3, "kb_miss": False}
        yield {"type": "chunk", "text": "Welcome to Kyoto"}
        yield {"type": "done", "id": "itin-123", "day_count": 2}

    mock_use_case.execute = fake_events

    app = create_test_app(mock_use_case, mock_place_resolver, mock_destination_resolver)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/generate",
            json={
                "destinations": ["Kyoto"],
                "duration_days": 2,
                "budget": "medium",
                "interests": ["culture"],
            },
        )

        assert response.status_code == 200
        assert "text/event-stream" in response.headers["content-type"]

        lines = [line.strip() for line in response.text.split("\n") if line.strip().startswith("data: ")]
        assert len(lines) == 4

        events = [json.loads(line[6:]) for line in lines]
        assert events[0]["type"] == "stage"
        assert events[0]["name"] == "Resolving destinations"
        assert "request_id" in events[0]

        assert events[1]["type"] == "context"
        assert events[1]["kb_chunks"] == 3

        assert events[2]["type"] == "chunk"
        assert events[2]["text"] == "Welcome to Kyoto"

        assert events[3]["type"] == "done"
        assert events[3]["id"] == "itin-123"


# ── Test 2: Client Disconnect & Cancellation Propagation ────────────────────

@pytest.mark.asyncio
async def test_generate_sse_disconnect_and_cancellation(
    mock_place_resolver, mock_destination_resolver
):
    """
    Scenario: Client disconnects/cancels request while generation is streaming.
    Expected: Engine & use case receive cancellation immediately, clean up resources,
              and do not save incomplete itinerary.
    """
    cancelled = asyncio.Event()
    save_called = False

    async def slow_generation(*args, **kwargs):
        nonlocal save_called
        try:
            yield {"type": "stage", "name": "Starting generation"}
            yield {"type": "chunk", "text": "Day 1:"}
            # Stream continuous tokens
            for i in range(20):
                await asyncio.sleep(0.05)
                yield {"type": "chunk", "text": f"token {i}"}
            save_called = True
            yield {"type": "done", "id": "itin-should-not-exist"}
        except (asyncio.CancelledError, GeneratorExit):
            cancelled.set()
            raise
        finally:
            cancelled.set()

    mock_use_case = MagicMock()
    mock_use_case.execute = slow_generation

    app = create_test_app(mock_use_case, mock_place_resolver, mock_destination_resolver)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        async def consume_stream():
            async with client.stream(
                "POST",
                "/api/v1/generate",
                json={
                    "destinations": ["Kyoto"],
                    "duration_days": 2,
                    "budget": "medium",
                    "interests": ["culture"],
                },
            ) as response:
                assert response.status_code == 200
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        pass

        stream_task = asyncio.create_task(consume_stream())
        # Let generation start and produce initial tokens
        await asyncio.sleep(0.15)
        # Client disconnects / aborts
        stream_task.cancel()
        try:
            await stream_task
        except asyncio.CancelledError:
            pass

    # Give event loop a cycle to run cancellation handler
    await asyncio.sleep(0.05)

    assert cancelled.is_set(), "Generation task was not cancelled upon client disconnect"
    assert not save_called, "Incomplete itinerary was saved after client disconnect"


# ── Test 3: Sanitized Error Propagation ─────────────────────────────────────

@pytest.mark.asyncio
async def test_generate_sse_error_propagation_sanitized(
    mock_place_resolver, mock_destination_resolver
):
    """
    Scenario: Unhandled exception during generation containing sensitive file path.
    Expected: SSE emits sanitized error event without leaking internal paths or secrets.
    """
    async def failing_generation(*args, **kwargs):
        yield {"type": "stage", "name": "Processing"}
        raise RuntimeError("Database connection failed at C:\\Users\\secret\\internal\\db.sqlite with key=XYZ_SECRET")

    mock_use_case = MagicMock()
    mock_use_case.execute = failing_generation

    app = create_test_app(mock_use_case, mock_place_resolver, mock_destination_resolver)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/generate",
            json={
                "destinations": ["Kyoto"],
                "duration_days": 2,
                "budget": "medium",
                "interests": ["culture"],
            },
        )

        assert response.status_code == 200
        lines = [line.strip() for line in response.text.split("\n") if line.strip().startswith("data: ")]
        assert len(lines) >= 2

        error_event = json.loads(lines[-1][6:])
        assert error_event["type"] == "error"
        assert error_event["error_type"] == "GENERATION_FAILURE"
        # Verify internal paths and secrets were stripped/sanitized
        assert "C:\\Users" not in error_event["message"]
        assert "XYZ_SECRET" not in error_event["message"]
        assert "request_id" in error_event


# ── Test 4: Concurrent Requests Isolation ───────────────────────────────────

@pytest.mark.asyncio
async def test_generate_concurrent_requests_isolation(
    mock_destination_resolver
):
    """
    Scenario: Two clients submit concurrent generation requests (Tokyo vs Rome).
    Expected: Each request has an isolated request_id, resolved destinations, and event stream.
    """
    place_resolver = AsyncMock(spec=IPlaceResolver)
    from backend.domain.models.place import CanonicalPlace
    async def fake_resolve(dest):
        if dest == "Tokyo":
            return CanonicalPlace(raw_query="Tokyo", name="Tokyo", display_name="Tokyo, Japan", country="Japan", country_code="jp", administrative_area=None, district=None, latitude=35.6762, longitude=139.6503, place_type="city", is_verified=True)
        return CanonicalPlace(raw_query="Rome", name="Rome", display_name="Rome, Italy", country="Italy", country_code="it", administrative_area=None, district=None, latitude=41.9028, longitude=12.4964, place_type="city", is_verified=True)
    place_resolver.resolve.side_effect = fake_resolve

    mock_use_case = MagicMock()
    async def concurrent_generate(trip_request):
        city = trip_request.destinations[0]
        yield {"type": "stage", "name": f"Generating for {city}", "city": city}
        await asyncio.sleep(0.05)
        yield {"type": "chunk", "text": f"Explore {city}"}
        yield {"type": "done", "id": f"itin-{city.lower()}"}

    mock_use_case.execute = concurrent_generate

    app = create_test_app(mock_use_case, place_resolver, mock_destination_resolver)
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        req_tokyo = client.post(
            "/api/v1/generate",
            json={"destinations": ["Tokyo"], "duration_days": 3, "budget": "medium", "interests": ["food"]},
        )
        req_rome = client.post(
            "/api/v1/generate",
            json={"destinations": ["Rome"], "duration_days": 4, "budget": "high", "interests": ["art"]},
        )

        resp_tokyo, resp_rome = await asyncio.gather(req_tokyo, req_rome)

        assert resp_tokyo.status_code == 200
        assert resp_rome.status_code == 200

        tokyo_events = [json.loads(line[6:]) for line in resp_tokyo.text.split("\n") if line.startswith("data: ")]
        rome_events = [json.loads(line[6:]) for line in resp_rome.text.split("\n") if line.startswith("data: ")]

        tokyo_req_id = tokyo_events[0]["request_id"]
        rome_req_id = rome_events[0]["request_id"]

        # Ensure unique request IDs
        assert tokyo_req_id != rome_req_id

        # Ensure no cross-contamination of stream contents
        assert "Tokyo" in tokyo_events[0]["name"]
        assert "Rome" in rome_events[0]["name"]
        assert tokyo_events[-1]["id"] == "itin-tokyo"
        assert rome_events[-1]["id"] == "itin-rome"


# ── Test 5: StateGraph Engine Task Cancellation & Cleanup Trace ─────────────

@pytest.mark.asyncio
async def test_generate_engine_task_cancellation_trace():
    """
    Scenario: Direct StateGraph execution where the consumer task is cancelled
              while the generator_node background task is active.
    Expected: generator_task is immediately cancelled, LLM response stream is closed,
              and finalize/save is never reached.
    """
    from backend.application.use_cases.state_graph.core import StateGraphEngine
    from backend.application.ports.llm_port import ILLMClient
    from backend.application.ports.itinerary_repo_port import IItineraryRepository
    from backend.application.services.knowledge_service import KnowledgeService

    mock_llm = AsyncMock(spec=ILLMClient)
    mock_llm.model_name = "test-llm"
    llm_stream_active = asyncio.Event()
    llm_stream_cancelled = asyncio.Event()

    async def mock_stream(*args, **kwargs):
        llm_stream_active.set()
        try:
            while True:
                yield "token"
                await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            llm_stream_cancelled.set()
            raise

    mock_llm.stream = mock_stream

    mock_repo = AsyncMock(spec=IItineraryRepository)
    mock_ks = AsyncMock(spec=KnowledgeService)
    mock_doc = MagicMock()
    mock_doc.content = "Kyoto culture and temples"
    mock_doc.source = "wiki"
    mock_doc.title = "Kyoto"
    mock_ks.get_context_for_destination.return_value = [mock_doc]

    engine = StateGraphEngine(
        llm_client=mock_llm,
        embedding_client=AsyncMock(),
        vector_store=AsyncMock(),
        itinerary_repo=mock_repo,
        knowledge_service=mock_ks,
    )

    req = TripRequest(
        destinations=("Kyoto",),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
    )

    events_received = []
    
    async def consumer():
        async for event in engine.run(req):
            events_received.append(event)

    task = asyncio.create_task(consumer())

    # Wait until LLM starts streaming
    await asyncio.wait_for(llm_stream_active.wait(), timeout=5.0)
    
    # Cancel the consumer task midway through LLM streaming
    task.cancel()
    
    with pytest.raises(asyncio.CancelledError):
        await task

    # Give loop a brief moment to process cancellations
    await asyncio.sleep(0.05)

    assert llm_stream_cancelled.is_set(), "LLM adapter stream was not cancelled upon engine cancellation"
    assert not mock_repo.save.called, "ItineraryRepository.save was called despite cancellation"
