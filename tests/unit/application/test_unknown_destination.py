"""An unknown stop must stop the trip, even when the other stops are known."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.application.services.knowledge_service import DestinationResolutionError
from backend.application.use_cases.state_graph.nodes import retriever_node
from backend.application.use_cases.state_graph.resolver_node import resolver_node
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest


async def retrieve(known):
    async def resolve(name):
        if name in known:
            return SimpleNamespace(grounding_text=f"Destination: {name}.", lat=1.0, lon=2.0)
        return None

    state = WorkflowState(request=TripRequest(
        destinations=("Tokyo", "Fakeland"), duration_days=2,
        budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    ))
    state = await resolver_node(state, SimpleNamespace(resolve=resolve))
    knowledge = AsyncMock()
    knowledge.get_context_for_destination.side_effect = DestinationResolutionError("no knowledge")
    return await retriever_node(state, knowledge)


async def test_unknown_stop_does_not_borrow_another_citys_context():
    with pytest.raises(DestinationResolutionError, match="Fakeland"):
        await retrieve({"Tokyo"})


async def test_known_places_without_knowledge_use_their_own_context():
    state = await retrieve({"Tokyo", "Fakeland"})
    assert [c.splitlines()[-1] for c in state.rag_chunks] == ["Destination: Tokyo.", "Destination: Fakeland."]
