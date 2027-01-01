"""A targeted repair replaces only the requested days and never loses one."""

import json
from unittest.mock import MagicMock

import pytest

from backend.application.use_cases.state_graph.nodes import parser_node, repair_node
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest
from backend.domain.services.validator import ViolationReport


def plan(label, numbers):
    def block(slot, number):
        return {"description": f"{slot} {label} {number}", "location": ""}

    return json.dumps({"days": [
        {
            "day_number": n, "title": f"Day {n}", "city": "Rome",
            "morning": block("morning", n), "afternoon": block("afternoon", n), "evening": block("evening", n),
            "meals": {"breakfast": "Cafe One", "lunch": "Lunch Two", "dinner": "Dinner Three"},
            "budget_estimate": "medium", "tips": ["tip"],
        }
        for n in numbers
    ]})


async def repaired_mornings(answer):
    """Generates three days, asks for day 2 again and returns the merged mornings."""
    request = TripRequest(
        destinations=("Rome",), duration_days=3, budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,), allocations={"Rome": 3},
    )
    llm = MagicMock(model_name="test")
    state = WorkflowState(request=request)
    state.constraints = {"expected_days": 3}
    state.target_city = "Rome"
    state.generated_text = plan("old", [1, 2, 3])
    state = await parser_node(state, llm)
    state.violation_report = ViolationReport(is_valid=False, hard_violations=["Day 2: too far"])
    state = await repair_node(state)
    state.generated_text = answer
    state = await parser_node(state, llm)
    return [d.morning.description for d in state.itinerary.days]


@pytest.mark.parametrize("returned", [[2], [1, 2, 3]])
async def test_only_the_requested_day_is_replaced(returned):
    assert await repaired_mornings(plan("new", returned)) == ["morning old 1", "morning new 2", "morning old 3"]


async def test_day_survives_an_unusable_repair():
    # The model repeats day 1 instead of repairing day 2
    assert await repaired_mornings(plan("old", [1])) == ["morning old 1", "morning old 2", "morning old 3"]
