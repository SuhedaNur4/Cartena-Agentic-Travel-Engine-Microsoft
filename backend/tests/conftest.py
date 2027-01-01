import pytest

from backend.application.use_cases.state_graph import nodes


@pytest.fixture
def days_without_a_plan(monkeypatch):
    """
    The model chooses the places, as on days for which no verified place is known.
    Planned days cannot break a rule, so this is what the repair loop is for.
    """
    monkeypatch.setattr(nodes, "_plan_days", lambda registry, duration_days: {})
