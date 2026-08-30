"""
Integration Tests: Workflow State Checkpointing & Resume Execution
===================================================================
Tests that StateGraphEngine correctly resumes execution from a checkpointed state
and guarantees that already-completed expensive nodes (planner, retriever) are
never re-executed upon resume.
"""

import os
import pytest
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import date

from backend.application.ports.embedding_port import IEmbeddingClient
from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.application.ports.llm_port import ILLMClient
from backend.application.ports.vector_store_port import IVectorStore
from backend.application.use_cases.state_graph.core import StateGraphEngine
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.models.itinerary import (
    ActivityBlock,
    Day,
    Itinerary,
    MealSuggestion,
)
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry
from backend.infrastructure.persistence.sqlite_checkpoint_repo import SQLiteCheckpointRepository


@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    if os.path.exists(path):
        os.remove(path)


@pytest.mark.asyncio
async def test_workflow_resume_skips_completed_nodes(temp_db):
    """
    Proves that when resuming from a checkpoint (e.g. at 'generator'),
    nodes before 'generator' (resolver, constraint, transport, planner, retriever)
    are completely skipped and NOT executed a second time.
    """
    checkpoint_repo = SQLiteCheckpointRepository(db_path=temp_db)

    # 1. Prepare initial state simulating completed Phase 1 (up to retriever)
    req = TripRequest(
        destinations=("Alaçatı",),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.FOOD, Interest.CULTURE),
        notes="",
        resolved_destinations={
            "Alaçatı": CanonicalPlace(
                raw_query="Alaçatı",
                name="Alaçatı",
                display_name="Alaçatı, Çeşme, İzmir, Türkiye",
                country="Türkiye",
                country_code="tr",
                administrative_area="İzmir",
                district="Çeşme",
                latitude=38.2848,
                longitude=26.3745,
                place_type="town",
                is_verified=True,
            )
        },
    )

    poi1 = NormalizedPOI(
        poi_id="p1",
        name="Çeşme Museum",
        category="culture",
        sub_category="activity",
        latitude=38.3235,
        longitude=26.3031,
        province="İzmir",
        city="Alaçatı",
        district="Çeşme",
        formatted_address="Çeşme Museum, Alaçatı",
        canonical_place_id="alacati_place",
        business_status="OPERATIONAL",
        day=1,
    )
    poi2 = NormalizedPOI(
        poi_id="p2",
        name="Köşe Kahve",
        category="food",
        sub_category="dining",
        latitude=38.2847,
        longitude=26.3750,
        province="İzmir",
        city="Alaçatı",
        district="Çeşme",
        formatted_address="Köşe Kahve, Alaçatı",
        canonical_place_id="alacati_place",
        business_status="OPERATIONAL",
        day=1,
    )
    registry = POIRegistry([poi1, poi2])

    saved_state = WorkflowState(
        request=req,
        workflow_id="wf-resume-test-123",
        workflow_status="RUNNING",
        resume_from_node="generator",
        online_context=["Weather: 28C Sunny"],
        poi_context=["Top sights: Çeşme Museum"],
        daily_poi_context={1: ["Çeşme Museum (culture)"]},
        daily_dining_context={1: ["Köşe Kahve (food)"]},
        poi_registry=registry,
        rag_chunks=["Alaçatı is a charming Aegean town known for stone houses."],
    )

    await checkpoint_repo.save(saved_state.workflow_id, saved_state)

    # 2. Mock downstream LLM and persistence components
    llm_mock = MagicMock(spec=ILLMClient)
    llm_mock.model_name = "test-phi"
    
    mock_markdown = (
        "Day 1: Alaçatı Cultural Discovery\n"
        "Morning: 09:00 - 12:00 — Çeşme Museum (~3h, ~$5) — Explore regional artifacts.\n"
        "Afternoon: 13:30 - 17:00 — Coastal Walk (Free) — Relax along the coast.\n"
        "Evening: 18:30 - 21:00 — Harbor Sunset (Free) — Enjoy the evening breeze.\n"
        "Meals:\n"
        "Breakfast: Köşe Kahve — Coffee & pastry (~$5)\n"
        "Lunch: Local Eatery — Fresh mezes (~$12/person)\n"
        "Dinner: Seafood Bistro — Grilled fish (~$25/person)\n"
    )

    async def mock_stream(*args, **kwargs):
        for line in mock_markdown.splitlines(keepends=True):
            yield line

    llm_mock.stream = mock_stream

    embed_mock = MagicMock(spec=IEmbeddingClient)
    vstore_mock = MagicMock(spec=IVectorStore)
    repo_mock = MagicMock(spec=IItineraryRepository)
    repo_mock.save = AsyncMock(return_value="itin-saved-12345")

    engine = StateGraphEngine(
        llm_client=llm_mock,
        embedding_client=embed_mock,
        vector_store=vstore_mock,
        itinerary_repo=repo_mock,
        checkpoint_repo=checkpoint_repo,
    )

    # 3. Track calls to nodes
    planner_calls = 0
    retriever_calls = 0

    original_planner = getattr(engine, "_poi_discovery", None)

    with patch("backend.application.use_cases.state_graph.core.planner_node") as mock_planner, \
         patch("backend.application.use_cases.state_graph.core.retriever_node") as mock_retriever:

        mock_planner.side_effect = Exception("planner_node should NOT be called on resume!")
        mock_retriever.side_effect = Exception("retriever_node should NOT be called on resume!")

        events = []
        async for ev in engine.run(workflow_id="wf-resume-test-123"):
            events.append(ev)

        # Assert nodes were never called
        assert mock_planner.call_count == 0, "planner_node was unexpectedly called during resume!"
        assert mock_retriever.call_count == 0, "retriever_node was unexpectedly called during resume!"

    # 4. Verify that workflow successfully completed
    assert repo_mock.save.called, "finalize_node should have saved the completed itinerary"
    
    # 5. Check checkpoint was updated to completed
    final_checkpoint = await checkpoint_repo.get("wf-resume-test-123")
    assert final_checkpoint is not None
    assert final_checkpoint.workflow_status == "COMPLETED"
    assert final_checkpoint.resume_from_node == ""
