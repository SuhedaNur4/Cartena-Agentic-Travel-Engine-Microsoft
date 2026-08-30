"""
Unit Tests: SQLiteCheckpointRepository
======================================
Tests async SQLite checkpoint persistence, lossless state serialization,
idempotent upserts, recovery, and retention cleanup.
"""

import os
import pytest
import tempfile
from datetime import date, datetime, timezone
from backend.application.use_cases.state_graph.state import WorkflowState, TraceEvent
from backend.domain.models.bounding_box import BoundingBox
from backend.domain.models.itinerary import (
    ActivityBlock,
    Day,
    Itinerary,
    MealSuggestion,
)
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.models.resolution import ResolutionAction, ResolutionOption
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.validator import ViolationReport
from backend.infrastructure.persistence.sqlite_checkpoint_repo import SQLiteCheckpointRepository


@pytest.fixture
def temp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    if os.path.exists(path):
        os.remove(path)


@pytest.mark.asyncio
async def test_save_and_get_checkpoint(temp_db):
    repo = SQLiteCheckpointRepository(db_path=temp_db)

    # 1. Construct realistic rich WorkflowState
    req = TripRequest(
        destinations=("Alaçatı",),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.FOOD, Interest.CULTURE),
        notes="Sunny trip",
        start_date=date(2026, 9, 7),
        allocations={"Alaçatı": 1},
        allocation_mode="USER",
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
                bbox=BoundingBox(min_lat=38.20, max_lat=38.35, min_lon=26.25, max_lon=26.45),
            )
        },
    )

    poi1 = NormalizedPOI(
        poi_id="alacati_cesme_museum",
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
        poi_id="alacati_kose_kahve",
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

    day1 = Day(
        day_number=1,
        title="Cultural Day in Alaçatı",
        morning=ActivityBlock(
            description="09:00 - 12:00 — Çeşme Museum (~3h, ~$5)",
            location="Çeşme Museum",
            cost_estimate="~$5",
            is_verified=True,
            lat=38.3235,
            lon=26.3031,
        ),
        afternoon=ActivityBlock(
            description="13:30 - 17:00 — Windsurf Beach (Free)",
            location="Windsurf Beach",
            cost_estimate="Free",
        ),
        evening=ActivityBlock(
            description="18:30 - 21:00 — Sunset Stroll (Free)",
            location="Sunset Stroll",
            cost_estimate="Free",
        ),
        meals=MealSuggestion(
            breakfast="Köşe Kahve — Fresh coffee & pastry (~$5)",
            lunch="Local Meyhane — Mezes (~$15/person)",
            dinner="Seafood Bistro — Grilled fish (~$25/person)",
            breakfast_venue="Köşe Kahve",
            breakfast_lat=38.2847,
            breakfast_lon=26.3750,
        ),
        budget_estimate=BudgetLevel.MEDIUM,
        tips=["Book surf lessons in advance"],
        city="Alaçatı",
    )

    itin = Itinerary(
        trip_request=req,
        days=[day1],
        model_used="phi4-mini:latest",
    )
    itin.id = "itin-12345"

    state = WorkflowState(
        request=req,
        workflow_id="wf-test-001",
        workflow_status="RUNNING",
        resume_from_node="retriever",
        current_node="planner",
        planning_mode="full",
        online_context=["Weather: 28C Sunny"],
        poi_context=["Top sights: Çeşme Museum"],
        daily_poi_context={1: ["Çeşme Museum (culture)"]},
        daily_dining_context={1: ["Köşe Kahve (food)"]},
        poi_registry=registry,
        discovered_pois={
            "Çeşme Museum": DiscoveredPOI(name="Çeşme Museum", latitude=38.3235, longitude=26.3031, category="culture")
        },
        itinerary=itin,
        parsed_itinerary=itin,
        itinerary_id="itin-12345",
        trace_events=[
            TraceEvent(node="planner", duration_ms=45.2, metadata={"status": "OK"}),
        ],
    )

    # 2. Save Checkpoint
    await repo.save(state.workflow_id, state)

    # 3. Retrieve Checkpoint
    restored = await repo.get("wf-test-001")
    assert restored is not None
    assert restored.workflow_id == "wf-test-001"
    assert restored.resume_from_node == "retriever"
    assert restored.current_node == "planner"
    assert restored.workflow_status == "RUNNING"
    assert restored.itinerary_id == "itin-12345"

    # Verify Request
    assert restored.request is not None
    assert restored.request.destinations == ("Alaçatı",)
    assert restored.request.duration_days == 1
    assert restored.request.budget == BudgetLevel.MEDIUM
    assert restored.request.interests == (Interest.FOOD, Interest.CULTURE)
    assert restored.request.start_date == date(2026, 9, 7)
    assert "Alaçatı" in restored.request.resolved_destinations
    resolved = restored.request.resolved_destinations["Alaçatı"]
    assert resolved.latitude == 38.2848
    assert resolved.longitude == 26.3745
    assert resolved.bbox is not None
    assert resolved.bbox.min_lat == 38.20

    # Verify Contexts
    assert restored.online_context == ["Weather: 28C Sunny"]
    assert restored.daily_poi_context == {1: ["Çeşme Museum (culture)"]}
    assert restored.daily_dining_context == {1: ["Köşe Kahve (food)"]}

    # Verify POI Registry
    assert restored.poi_registry is not None
    matched = restored.poi_registry.lookup_by_name("Çeşme Museum")
    assert matched is not None
    assert matched.category == "culture"
    assert matched.sub_category == "activity"
    assert matched.latitude == 38.3235

    matched_dining = restored.poi_registry.lookup_by_name("Köşe Kahve")
    assert matched_dining is not None
    assert matched_dining.sub_category == "dining"

    # Verify Itinerary
    assert restored.itinerary is not None
    assert len(restored.itinerary.days) == 1
    r_day = restored.itinerary.days[0]
    assert r_day.morning.location == "Çeşme Museum"
    assert r_day.morning.lat == 38.3235
    assert r_day.morning.is_verified is True
    assert r_day.meals.breakfast_venue == "Köşe Kahve"
    assert r_day.meals.breakfast_lat == 38.2847

    # Verify TraceEvents
    assert len(restored.trace_events) == 1
    assert restored.trace_events[0].node == "planner"
    assert restored.trace_events[0].duration_ms == 45.2


@pytest.mark.asyncio
async def test_checkpoint_idempotency_upsert(temp_db):
    repo = SQLiteCheckpointRepository(db_path=temp_db)
    req = TripRequest(destinations=("Paris",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,), notes="")

    state = WorkflowState(request=req, workflow_id="wf-idempotent-1")

    # Step 1: Checkpoint at resolver
    state.resume_from_node = "constraint_analysis"
    await repo.save(state.workflow_id, state)

    first = await repo.get("wf-idempotent-1")
    assert first is not None
    assert first.resume_from_node == "constraint_analysis"

    # Step 2: Update same workflow to planner
    state.resume_from_node = "retriever"
    state.current_node = "planner"
    await repo.save(state.workflow_id, state)

    second = await repo.get("wf-idempotent-1")
    assert second is not None
    assert second.resume_from_node == "retriever"
    assert second.current_node == "planner"

    # Step 3: Conclude workflow to completed
    state.resume_from_node = ""
    state.workflow_status = "COMPLETED"
    await repo.save(state.workflow_id, state)

    third = await repo.get("wf-idempotent-1")
    assert third is not None
    assert third.resume_from_node == ""
    assert third.workflow_status == "COMPLETED"


@pytest.mark.asyncio
async def test_get_nonexistent_checkpoint(temp_db):
    repo = SQLiteCheckpointRepository(db_path=temp_db)
    result = await repo.get("non-existent-wf-id")
    assert result is None


@pytest.mark.asyncio
async def test_delete_and_cleanup_checkpoints(temp_db):
    repo = SQLiteCheckpointRepository(db_path=temp_db)
    req = TripRequest(destinations=("Tokyo",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,), notes="")

    state1 = WorkflowState(request=req, workflow_id="wf-del-1")
    await repo.save(state1.workflow_id, state1)

    assert await repo.get("wf-del-1") is not None
    await repo.delete("wf-del-1")
    assert await repo.get("wf-del-1") is None

    # Test cleanup
    state2 = WorkflowState(request=req, workflow_id="wf-old-2")
    await repo.save(state2.workflow_id, state2)
    deleted = await repo.cleanup_old(older_than_days=0)
    # At least 1 deleted when older_than_days=0
    assert deleted >= 1
