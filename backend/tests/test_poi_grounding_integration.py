import pytest
from unittest.mock import AsyncMock, patch
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.application.use_cases.state_graph.nodes import planner_node
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI
from backend.domain.services import prompt_builder

@pytest.fixture
def base_request():
    return TripRequest(
        destinations=["Kyoto"],
        start_date="2026-10-10",
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE, Interest.FOOD],
        notes=None,
        resolved_destinations={
            "Kyoto": CanonicalPlace(
                raw_query="Kyoto",
                name="Kyoto",
                display_name="Kyoto, Japan",
                country="Japan",
                country_code="jp",
                administrative_area="Kyoto Prefecture",
                district=None,
                latitude=35.0116,
                longitude=135.7681,
                place_type="city",
                is_verified=True,
                provider="test"
            )
        }
    )

@pytest.fixture
def unresolved_request():
    req = TripRequest(
        destinations=["Nowhere"],
        start_date="2026-10-10",
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.FOOD],
        notes=None,
        resolved_destinations={
            "Nowhere": CanonicalPlace(
                raw_query="Nowhere",
                name="Nowhere",
                display_name="Nowhere",
                country="Unknown",
                country_code="",
                administrative_area=None,
                district=None,
                latitude=None,
                longitude=None,
                place_type="unresolved",
                is_verified=False,
                provider="test"
            )
        }
    )
    return req

@pytest.mark.asyncio
async def test_poi_discovery_populates_context(base_request):
    state = WorkflowState(request=base_request)
    
    mock_poi = AsyncMock()
    mock_poi.search.return_value = [
        DiscoveredPOI(name="Kinkaku-ji", category="monument", latitude=35.0, longitude=135.0, address="123 Street", canonical_place=base_request.resolved_destinations["Kyoto"]),
        DiscoveredPOI(name="%Arabica Kyoto", category="cafe", latitude=35.0, longitude=135.0, description="Great coffee", canonical_place=base_request.resolved_destinations["Kyoto"])
    ]
    
    state = await planner_node(state, online_adapters=[], poi_discovery=mock_poi)
    
    assert len(state.poi_context) > 0
    assert any("Kinkaku-ji (monument)" in c for c in state.poi_context)
    assert any("%Arabica Kyoto (cafe)" in c for c in state.poi_context)
    assert any("123 Street" in c for c in state.poi_context)
    assert any("Great coffee" in c for c in state.poi_context)

@pytest.mark.asyncio
async def test_poi_discovery_empty_result(base_request):
    state = WorkflowState(request=base_request)
    mock_poi = AsyncMock()
    mock_poi.search.return_value = []
    
    state = await planner_node(state, online_adapters=[], poi_discovery=mock_poi)
    
    assert len(state.poi_context) == 0

@pytest.mark.asyncio
async def test_poi_discovery_provider_failure(base_request):
    state = WorkflowState(request=base_request)
    mock_poi = AsyncMock()
    mock_poi.search.side_effect = Exception("Timeout")
    
    # Should not raise exception
    state = await planner_node(state, online_adapters=[], poi_discovery=mock_poi)
    
    assert len(state.poi_context) == 0

@pytest.mark.asyncio
async def test_poi_discovery_unresolved_destination(unresolved_request):
    state = WorkflowState(request=unresolved_request)
    mock_poi = AsyncMock()
    
    state = await planner_node(state, online_adapters=[], poi_discovery=mock_poi)
    
    assert len(state.poi_context) == 0
    # Should not even call discover_venues because it's not verified
    mock_poi.discover_venues.assert_not_called()

def test_prompt_builder_integrates_poi_and_rag(base_request):
    poi_context = ["- Kinkaku-ji (monument)", "- %Arabica Kyoto (cafe)"]
    rag_chunks = ["Kyoto is known for historic temples.", "Matcha is famous in Uji."]
    
    system_prompt, user_prompt = prompt_builder.build(
        request=base_request,
        rag_chunks=rag_chunks,
        poi_context=poi_context
    )
    
    # Check RAG
    assert "[RETRIEVED LOCAL KNOWLEDGE]" in user_prompt
    assert "Kyoto is known for historic temples" in user_prompt
    
    # Check POI
    assert "[VERIFIED VENUES (POIs)]" in user_prompt
    assert "Kinkaku-ji (monument)" in user_prompt
    assert "%Arabica Kyoto (cafe)" in user_prompt
    assert "PREFER selecting from these exact venue names" in user_prompt
