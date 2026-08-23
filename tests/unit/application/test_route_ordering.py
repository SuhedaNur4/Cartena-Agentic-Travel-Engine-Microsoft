"""
Route ordering guarantee tests.

Verifies that:
1. RouteAnalyzer preserves user-supplied destination order.
2. AllocationEngine uses deterministic even-distribution.
3. destinations[] order is passed through the pipeline unchanged.
"""
import pytest
import dataclasses
from backend.application.use_cases.allocation.route_analyzer import RouteAnalyzer
from backend.application.use_cases.allocation.engine import AllocationEngine
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.trip_context import TripContext


def make_request(destinations, duration_days=7, origin="Istanbul", ret="Istanbul"):
    ctx = TripContext(
        origin_city=origin,
        origin_country="Turkey",
        return_city=ret,
        return_country="Turkey",
    )
    return TripRequest(
        destinations=tuple(destinations),
        duration_days=duration_days,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        trip_context=ctx,
    )


# ── RouteAnalyzer tests ──────────────────────────────────────────────────────

class TestRouteAnalyzer:

    def test_single_destination_order_preserved(self):
        req = make_request(["Kyoto"])
        seq = RouteAnalyzer().analyze(req)
        assert seq.stops == ["Kyoto"]

    def test_two_destinations_order_preserved(self):
        req = make_request(["Kyoto", "Munich"])
        seq = RouteAnalyzer().analyze(req)
        assert seq.stops == ["Kyoto", "Munich"]

    def test_three_destinations_user_order_preserved(self):
        req = make_request(["Kyoto", "Munich", "Lyon"])
        seq = RouteAnalyzer().analyze(req)
        assert seq.stops == ["Kyoto", "Munich", "Lyon"], (
            f"Expected ['Kyoto','Munich','Lyon'], got {seq.stops}"
        )

    def test_four_destinations_user_order_preserved(self):
        req = make_request(["Kyoto", "Munich", "Lyon", "Paris"])
        seq = RouteAnalyzer().analyze(req)
        assert seq.stops == ["Kyoto", "Munich", "Lyon", "Paris"]

    def test_start_city_is_origin_from_context(self):
        req = make_request(["Kyoto", "Munich"], origin="Istanbul")
        seq = RouteAnalyzer().analyze(req)
        assert seq.start_city == "Istanbul"

    def test_end_city_is_return_from_context(self):
        req = make_request(["Kyoto", "Munich"], ret="Istanbul")
        seq = RouteAnalyzer().analyze(req)
        assert seq.end_city == "Istanbul"

    def test_route_analyzer_does_not_reorder(self):
        """User entered Lyon last — it must stay last. No TSP reordering."""
        req = make_request(["Kyoto", "Munich", "Lyon"])
        seq = RouteAnalyzer().analyze(req)
        # Lyon is geographically closer to Munich than Kyoto is — if the
        # analyzer were reordering, it might swap Munich/Lyon. It must not.
        assert seq.stops[-1] == "Lyon"

    def test_departure_airport_does_not_reorder_destinations(self):
        """Departure airport code in context must NOT affect destination order."""
        ctx = TripContext(
            origin_city="Istanbul",
            origin_country="Turkey",
            return_city="Istanbul",
            return_country="Turkey",
            departure_airport="IST",
            return_airport="IST",
        )
        req = TripRequest(
            destinations=("Kyoto", "Munich", "Lyon"),
            duration_days=9,
            budget=BudgetLevel.MEDIUM,
            interests=(Interest.CULTURE,),
            trip_context=ctx,
        )
        seq = RouteAnalyzer().analyze(req)
        assert seq.stops == ["Kyoto", "Munich", "Lyon"]


# ── AllocationEngine tests ───────────────────────────────────────────────────

class TestAllocationEngine:

    @pytest.mark.asyncio
    async def test_single_destination_gets_all_days(self):
        req = make_request(["Kyoto"], duration_days=7)
        result = await AllocationEngine().allocate(req)
        assert result.allocations == {"Kyoto": 7}

    @pytest.mark.asyncio
    async def test_even_distribution_no_remainder(self):
        req = make_request(["Kyoto", "Munich"], duration_days=6)
        result = await AllocationEngine().allocate(req)
        assert result.allocations == {"Kyoto": 3, "Munich": 3}

    @pytest.mark.asyncio
    async def test_even_distribution_with_remainder_front_loaded(self):
        """7 days, 3 destinations → 3, 2, 2 (front-loaded remainder)"""
        req = make_request(["Kyoto", "Munich", "Lyon"], duration_days=7)
        result = await AllocationEngine().allocate(req)
        assert result.allocations == {"Kyoto": 3, "Munich": 2, "Lyon": 2}

    @pytest.mark.asyncio
    async def test_four_destinations_even_distribution(self):
        """7 days, 4 destinations → 2, 2, 2, 1"""
        req = make_request(["Kyoto", "Munich", "Lyon", "Istanbul"], duration_days=7)
        result = await AllocationEngine().allocate(req)
        total = sum(result.allocations.values())
        assert total == 7
        # All destinations must be present
        assert set(result.allocations.keys()) == {"Kyoto", "Munich", "Lyon", "Istanbul"}

    @pytest.mark.asyncio
    async def test_user_allocation_mode_respected(self):
        req = make_request(["Kyoto", "Munich", "Lyon"], duration_days=9)
        req = dataclasses.replace(
            req,
            allocation_mode="USER",
            allocations={"Kyoto": 4, "Munich": 3, "Lyon": 2},
        )
        result = await AllocationEngine().allocate(req)
        assert result.allocations == {"Kyoto": 4, "Munich": 3, "Lyon": 2}

    @pytest.mark.asyncio
    async def test_no_llm_call_made(self):
        """AllocationEngine must NOT need an LLM client."""
        req = make_request(["Kyoto", "Munich"], duration_days=6)
        # Pass no llm_client — if it tries to use one it will AttributeError
        engine = AllocationEngine(llm_client=None)
        result = await engine.allocate(req)
        assert result.allocations is not None

    @pytest.mark.asyncio
    async def test_destination_order_preserved_in_allocations(self):
        """The allocation keys must cover exactly the user-entered destinations."""
        dests = ["Kyoto", "Munich", "Lyon"]
        req = make_request(dests, duration_days=9)
        result = await AllocationEngine().allocate(req)
        assert list(result.allocations.keys()) == dests
