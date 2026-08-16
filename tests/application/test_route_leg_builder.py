import pytest
from backend.application.services.route_leg_builder import RouteLegBuilder
from backend.domain.models.trip_context import TripContext
from backend.domain.models.destination_registry import DestinationContext

class DummyGeocodingService:
    async def get_coordinates(self, city: str):
        return 0.0, 0.0
    async def get_country(self, city: str) -> str:
        return "Turkey" if city in ["Istanbul", "Ankara"] else "Japan" if city == "Kyoto" else "Germany"

@pytest.fixture
def route_builder():
    return RouteLegBuilder(geocoding_service=DummyGeocodingService())

@pytest.mark.asyncio
async def test_deterministic_route_sequence(route_builder):
    destinations = ["Kyoto", "Ankara", "Munich"]
    trip_context = TripContext(
        origin_city="Istanbul",
        origin_country="Turkey",
        return_city="Istanbul",
        return_country="Turkey"
    )

    legs = await route_builder.build(trip_context, destinations)

    assert len(legs) == 4
    
    assert legs[0].from_destination == "Istanbul"
    assert legs[0].to_destination == "Kyoto"
    
    assert legs[1].from_destination == "Kyoto"
    assert legs[1].to_destination == "Ankara"
    
    assert legs[2].from_destination == "Ankara"
    assert legs[2].to_destination == "Munich"
    
    assert legs[3].from_destination == "Munich"
    assert legs[3].to_destination == "Istanbul"
