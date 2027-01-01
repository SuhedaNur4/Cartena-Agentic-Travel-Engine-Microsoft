"""
Infrastructure: SQLiteCheckpointRepository
===========================================
Implements ICheckpointRepository using aiosqlite for fully async SQLite persistence.
Persists WorkflowState into the 'workflow_checkpoints' table with lossless JSON serialization
and recovery support.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any

import aiosqlite

from backend.application.ports.checkpoint_repo_port import ICheckpointRepository
from backend.application.use_cases.state_graph.state import TraceEvent, WorkflowState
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

logger = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS workflow_checkpoints (
    id              TEXT PRIMARY KEY,
    workflow_id     TEXT NOT NULL UNIQUE,
    trip_id         TEXT NOT NULL DEFAULT '',
    node            TEXT NOT NULL,
    status          TEXT NOT NULL,
    state_json      TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_workflow_checkpoints_wf ON workflow_checkpoints (workflow_id);
"""

_MIGRATIONS: list[tuple[str, str]] = [
    (
        "trip_id",
        "ALTER TABLE workflow_checkpoints ADD COLUMN trip_id TEXT NOT NULL DEFAULT ''",
    ),
    (
        "node",
        "ALTER TABLE workflow_checkpoints ADD COLUMN node TEXT NOT NULL DEFAULT ''",
    ),
    (
        "status",
        "ALTER TABLE workflow_checkpoints ADD COLUMN status TEXT NOT NULL DEFAULT 'RUNNING'",
    ),
]


class StateEncoder(json.JSONEncoder):
    """Encodes complex domain types, enums, dataclasses, and datetimes into JSON."""

    def default(self, obj: Any) -> Any:
        import dataclasses
        import enum

        if isinstance(obj, enum.Enum):
            return obj.value
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        if isinstance(obj, POIRegistry):
            return {
                "__type__": "POIRegistry",
                "pois": [self.default(p) for p in obj.all()],
            }
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
        if dataclasses.is_dataclass(obj):
            return dataclasses.asdict(obj)
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        try:
            return super().default(obj)
        except TypeError:
            return str(obj)


class SQLiteCheckpointRepository(ICheckpointRepository):
    """
    Async SQLite implementation of ICheckpointRepository.
    Persists and recovers full agentic workflow states.
    """

    def __init__(self, db_path: str = "cartena.db") -> None:
        self._db_path = db_path
        self._initialized = False

    async def _init_db(self) -> None:
        if self._initialized:
            return

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL;")
            await db.execute("PRAGMA synchronous=NORMAL;")
            await db.executescript(_CREATE_TABLE)

            # Apply migrations if table already existed
            cursor = await db.execute("PRAGMA table_info(workflow_checkpoints)")
            cols = {row[1] for row in await cursor.fetchall()}
            for col_name, sql in _MIGRATIONS:
                if col_name not in cols:
                    try:
                        await db.execute(sql)
                        logger.info("Checkpoint DB migration: added column '%s'", col_name)
                    except Exception as exc:
                        logger.warning("Checkpoint migration notice for '%s': %s", col_name, exc)
            await db.commit()

        self._initialized = True

    async def save(self, workflow_id: str, state: WorkflowState) -> None:
        """
        Idempotently saves or updates the checkpoint for the given workflow_id.
        """
        await self._init_db()

        now_iso = datetime.now(timezone.utc).isoformat()
        trip_id = state.itinerary_id or ""
        node = state.resume_from_node or state.current_node or ""
        status = state.workflow_status or "RUNNING"

        state_data = json.dumps(state, cls=StateEncoder, ensure_ascii=False)

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO workflow_checkpoints (
                    id, workflow_id, trip_id, node, status, state_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(workflow_id) DO UPDATE SET
                    trip_id = excluded.trip_id,
                    node = excluded.node,
                    status = excluded.status,
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at
                """,
                (
                    str(uuid.uuid4()),
                    workflow_id,
                    trip_id,
                    node,
                    status,
                    state_data,
                    now_iso,
                    now_iso,
                ),
            )
            await db.commit()
            logger.debug(
                "Saved checkpoint for workflow '%s' (node='%s', status='%s')",
                workflow_id,
                node,
                status,
            )

    async def get(self, workflow_id: str) -> WorkflowState | None:
        """
        Retrieves and reconstructs the latest WorkflowState for the given workflow_id.
        """
        await self._init_db()

        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """
                SELECT state_json, status, node, trip_id
                FROM workflow_checkpoints
                WHERE workflow_id = ?
                """,
                (workflow_id,),
            )
            row = await cursor.fetchone()

        if not row:
            return None

        try:
            raw_json = row["state_json"]
            data = json.loads(raw_json)
            return self._dict_to_state(data)
        except Exception as exc:
            logger.error("Failed to deserialize checkpoint for workflow '%s': %s", workflow_id, exc)
            return None

    async def delete(self, workflow_id: str) -> None:
        """Deletes a checkpoint once a workflow is permanently concluded if desired."""
        await self._init_db()
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "DELETE FROM workflow_checkpoints WHERE workflow_id = ?",
                (workflow_id,),
            )
            await db.commit()

    async def cleanup_old(self, older_than_days: int = 7) -> int:
        """Removes checkpoints older than specified days."""
        await self._init_db()
        async with aiosqlite.connect(self._db_path) as db:
            if older_than_days <= 0:
                cursor = await db.execute("DELETE FROM workflow_checkpoints")
            else:
                cursor = await db.execute(
                    """
                    DELETE FROM workflow_checkpoints
                    WHERE updated_at < datetime('now', '-' || ? || ' days')
                    """,
                    (older_than_days,),
                )
            await db.commit()
            deleted_count = cursor.rowcount
            logger.info("Cleaned up %d old checkpoints", deleted_count)
            return deleted_count

    def _dict_to_state(self, data: dict[str, Any]) -> WorkflowState:
        """Reconstructs a full typed WorkflowState object from a serialized dictionary."""
        # 1. Reconstruct TripRequest
        tr: TripRequest | None = None
        tr_data = data.get("request")
        if tr_data:
            destinations = tr_data.get("destinations", [])
            if not destinations and tr_data.get("destination"):
                destinations = [tr_data.get("destination")]

            resolved_destinations = {}
            if "resolved_destinations" in tr_data and isinstance(tr_data["resolved_destinations"], dict):
                for dest_k, dest_v in tr_data["resolved_destinations"].items():
                    if isinstance(dest_v, dict):
                        bbox = None
                        if dest_v.get("bbox") and isinstance(dest_v["bbox"], dict):
                            bbox = BoundingBox(
                                min_lat=dest_v["bbox"]["min_lat"],
                                max_lat=dest_v["bbox"]["max_lat"],
                                min_lon=dest_v["bbox"]["min_lon"],
                                max_lon=dest_v["bbox"]["max_lon"],
                            )
                        resolved_destinations[dest_k] = CanonicalPlace(
                            raw_query=dest_v.get("raw_query", dest_k),
                            name=dest_v.get("name", dest_k),
                            display_name=dest_v.get("display_name", dest_k),
                            country=dest_v.get("country", ""),
                            country_code=dest_v.get("country_code", ""),
                            administrative_area=dest_v.get("administrative_area", dest_v.get("province", "")),
                            district=dest_v.get("district", ""),
                            latitude=dest_v.get("latitude"),
                            longitude=dest_v.get("longitude"),
                            place_type=dest_v.get("place_type", "city"),
                            is_verified=dest_v.get("is_verified", True),
                            provider=dest_v.get("provider", "nominatim"),
                            bbox=bbox,
                        )

            interests = tuple(
                Interest(i) if i in [item.value for item in Interest] else Interest.CULTURE
                for i in tr_data.get("interests", [])
            )
            budget = (
                BudgetLevel(tr_data["budget"])
                if tr_data.get("budget") in [b.value for b in BudgetLevel]
                else BudgetLevel.MEDIUM
            )

            tr = TripRequest(
                destinations=tuple(destinations),
                duration_days=tr_data.get("duration_days", 1),
                budget=budget,
                interests=interests,
                notes=tr_data.get("notes", ""),
                start_date=(
                    date.fromisoformat(tr_data["start_date"])
                    if tr_data.get("start_date")
                    else None
                ),
                allocation_mode=tr_data.get("allocation_mode", "AI"),
                allocations=tr_data.get("allocations", {}),
                resolved_destinations=resolved_destinations,
            )

        # 2. Base WorkflowState construction
        state = WorkflowState(
            request=tr,
            planning_mode=data.get("planning_mode", "full"),
            target_days=data.get("target_days", []),
            target_city=data.get("target_city", ""),
            user_replan_reason=data.get("user_replan_reason", ""),
            is_global_repair=data.get("is_global_repair", False),
        )

        # 3. Primitive & Status fields
        for key in [
            "workflow_id",
            "workflow_status",
            "status",
            "resume_from_node",
            "user_decision",
            "repair_attempts",
            "repair_count",
            "max_repairs",
            "repair_prompt",
            "system_prompt",
            "user_prompt",
            "generated_text",
            "raw_response",
            "error_message",
            "execution_id",
            "current_node",
            "visited_nodes",
            "kb_miss",
            "itinerary_id",
        ]:
            if key in data and data[key] is not None:
                setattr(state, key, data[key])

        # 4. Context & lists
        state.online_context = data.get("online_context", [])
        state.poi_context = data.get("poi_context", [])
        state.rag_chunks = data.get("rag_chunks", [])
        state.constraints = data.get("constraints", {})
        state.registry_context = data.get("registry_context", {})

        # Convert daily contexts (keys may be stored as string in JSON)
        if "daily_poi_context" in data and isinstance(data["daily_poi_context"], dict):
            state.daily_poi_context = {
                int(k): v for k, v in data["daily_poi_context"].items()
            }
        if "daily_dining_context" in data and isinstance(data["daily_dining_context"], dict):
            state.daily_dining_context = {
                int(k): v for k, v in data["daily_dining_context"].items()
            }

        state.day_plans = {int(k): v for k, v in (data.get("day_plans") or {}).items()}

        # 5. POIRegistry reconstruction
        poi_reg_data = data.get("poi_registry")
        if poi_reg_data:
            pois_list = []
            raw_pois = (
                poi_reg_data.get("pois", [])
                if isinstance(poi_reg_data, dict)
                else (poi_reg_data if isinstance(poi_reg_data, list) else [])
            )
            for p in raw_pois:
                if isinstance(p, dict):
                    pois_list.append(
                        NormalizedPOI(
                            poi_id=p.get("poi_id", p.get("name", "")),
                            name=p.get("name", ""),
                            category=p.get("category", "culture"),
                            sub_category=p.get("sub_category", "activity"),
                            latitude=p.get("latitude", 0.0),
                            longitude=p.get("longitude", 0.0),
                            province=p.get("province", ""),
                            city=p.get("city", ""),
                            district=p.get("district", ""),
                            formatted_address=p.get("formatted_address", ""),
                            canonical_place_id=p.get("canonical_place_id", ""),
                            business_status=p.get("business_status", "OPERATIONAL"),
                            day=p.get("day", 1),
                        )
                    )
            state.poi_registry = POIRegistry(pois_list)

        # 6. Discovered POIs
        if "discovered_pois" in data and isinstance(data["discovered_pois"], dict):
            disc_map = {}
            for name, dp in data["discovered_pois"].items():
                if isinstance(dp, dict):
                    disc_map[name] = DiscoveredPOI(
                        name=dp.get("name", name),
                        latitude=dp.get("latitude", 0.0),
                        longitude=dp.get("longitude", 0.0),
                        category=dp.get("category", ""),
                        address=dp.get("address", ""),
                        rating=dp.get("rating"),
                        price_level=dp.get("price_level"),
                    )
            state.discovered_pois = disc_map

        # 7. Itineraries reconstruction helper
        def _dict_to_itinerary(it_data: dict[str, Any] | None) -> Itinerary | None:
            if not it_data or not isinstance(it_data, dict):
                return None
            days = []
            for d in it_data.get("days", []):
                m_data = d.get("morning", {})
                a_data = d.get("afternoon", {})
                e_data = d.get("evening", {})
                meals_data = d.get("meals", {})

                morning = ActivityBlock(
                    description=m_data.get("description", ""),
                    location=m_data.get("location", ""),
                    why_recommended=m_data.get("why_recommended", ""),
                    duration_estimate=m_data.get("duration_estimate", ""),
                    cost_estimate=m_data.get("cost_estimate", ""),
                    reservation_needed=m_data.get("reservation_needed", False),
                    transport_suggestion=m_data.get("transport_suggestion", ""),
                    is_verified=m_data.get("is_verified", False),
                    lat=m_data.get("lat"),
                    lon=m_data.get("lon"),
                    more_stops=m_data.get("more_stops", []),
                )
                afternoon = ActivityBlock(
                    description=a_data.get("description", ""),
                    location=a_data.get("location", ""),
                    why_recommended=a_data.get("why_recommended", ""),
                    duration_estimate=a_data.get("duration_estimate", ""),
                    cost_estimate=a_data.get("cost_estimate", ""),
                    reservation_needed=a_data.get("reservation_needed", False),
                    transport_suggestion=a_data.get("transport_suggestion", ""),
                    is_verified=a_data.get("is_verified", False),
                    lat=a_data.get("lat"),
                    lon=a_data.get("lon"),
                    more_stops=a_data.get("more_stops", []),
                )
                evening = ActivityBlock(
                    description=e_data.get("description", ""),
                    location=e_data.get("location", ""),
                    why_recommended=e_data.get("why_recommended", ""),
                    duration_estimate=e_data.get("duration_estimate", ""),
                    cost_estimate=e_data.get("cost_estimate", ""),
                    reservation_needed=e_data.get("reservation_needed", False),
                    transport_suggestion=e_data.get("transport_suggestion", ""),
                    is_verified=e_data.get("is_verified", False),
                    lat=e_data.get("lat"),
                    lon=e_data.get("lon"),
                    more_stops=e_data.get("more_stops", []),
                )

                if isinstance(meals_data, dict):
                    meals = MealSuggestion(
                        breakfast=meals_data.get("breakfast", ""),
                        lunch=meals_data.get("lunch", ""),
                        dinner=meals_data.get("dinner", ""),
                        breakfast_venue=meals_data.get("breakfast_venue", ""),
                        breakfast_lat=meals_data.get("breakfast_lat"),
                        breakfast_lon=meals_data.get("breakfast_lon"),
                        lunch_venue=meals_data.get("lunch_venue", ""),
                        lunch_lat=meals_data.get("lunch_lat"),
                        lunch_lon=meals_data.get("lunch_lon"),
                        dinner_venue=meals_data.get("dinner_venue", ""),
                        dinner_lat=meals_data.get("dinner_lat"),
                        dinner_lon=meals_data.get("dinner_lon"),
                    )
                else:
                    meals = MealSuggestion()

                budget_est = d.get("budget_estimate", "medium")
                if isinstance(budget_est, str) and budget_est in [b.value for b in BudgetLevel]:
                    budget_est = BudgetLevel(budget_est)
                else:
                    budget_est = BudgetLevel.MEDIUM

                days.append(
                    Day(
                        day_number=d.get("day_number", 1),
                        title=d.get("title", ""),
                        morning=morning,
                        afternoon=afternoon,
                        evening=evening,
                        meals=meals,
                        budget_estimate=budget_est,
                        tips=d.get("tips", []),
                        city=d.get("city", ""),
                    )
                )

            it = Itinerary(
                trip_request=tr or TripRequest(destinations=("Unknown",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,), notes=""),
                days=days,
                model_used=it_data.get("model_used", ""),
            )
            it.id = it_data.get("id", str(uuid.uuid4()))
            it.raw_response = it_data.get("raw_response", "")
            it.kb_miss = it_data.get("kb_miss", False)
            it.is_favorite = it_data.get("is_favorite", False)
            it.constraint_score = it_data.get("constraint_score", 1.0)
            it.quality_score = it_data.get("quality_score", 1.0)
            return it

        state.itinerary = _dict_to_itinerary(data.get("itinerary"))
        state.original_itinerary = _dict_to_itinerary(data.get("original_itinerary"))
        state.parsed_itinerary = _dict_to_itinerary(data.get("parsed_itinerary"))
        state.merged_itinerary = _dict_to_itinerary(data.get("merged_itinerary"))

        # 8. ViolationReport reconstruction
        vr_data = data.get("violation_report") or data.get("validation_report")
        if vr_data and isinstance(vr_data, dict):
            report = ViolationReport(
                is_valid=vr_data.get("is_valid", False),
                severity=vr_data.get("severity", "ERROR"),
                hard_violations=vr_data.get("hard_violations", []),
                soft_warnings=vr_data.get("soft_warnings", []),
                constraint_score=vr_data.get("constraint_score", 1.0),
                quality_score=vr_data.get("quality_score", 1.0),
            )
            if vr_data.get("resolutions"):
                res_list = []
                for res in vr_data["resolutions"]:
                    act_data = res.get("action", {})
                    action = ResolutionAction(
                        type=act_data.get("type", ""),
                        value=act_data.get("value", ""),
                        target=act_data.get("target"),
                    )
                    res_list.append(
                        ResolutionOption(
                            id=res.get("id", ""),
                            label=res.get("label", ""),
                            action=action,
                        )
                    )
                report.resolutions = res_list
            state.violation_report = report

        # 9. TraceEvents
        if "trace_events" in data and isinstance(data["trace_events"], list):
            events = []
            for ev in data["trace_events"]:
                if isinstance(ev, dict):
                    ts = (
                        datetime.fromisoformat(ev["timestamp"])
                        if ev.get("timestamp")
                        else datetime.now(timezone.utc)
                    )
                    events.append(
                        TraceEvent(
                            node=ev.get("node", ""),
                            timestamp=ts,
                            duration_ms=ev.get("duration_ms", 0.0),
                            metadata=ev.get("metadata", {}),
                        )
                    )
            state.trace_events = events

        return state
