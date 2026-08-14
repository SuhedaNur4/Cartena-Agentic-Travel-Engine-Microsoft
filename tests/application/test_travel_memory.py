import pytest
import uuid
from backend.domain.models.visited_place import VisitedPlace
from backend.application.use_cases.travel_memory.add_place import AddVisitedPlaceUseCase, DuplicatePlaceError
from backend.application.use_cases.travel_memory.list_places import ListVisitedPlacesUseCase
from backend.application.use_cases.travel_memory.remove_place import RemoveVisitedPlaceUseCase

class MockVisitedPlaceRepo:
    def __init__(self):
        self.places = {}
        
    async def save(self, place: VisitedPlace) -> None:
        self.places[place.id] = place
        
    async def get_all(self) -> list[VisitedPlace]:
        return list(self.places.values())
        
    async def get_by_id(self, place_id: str) -> VisitedPlace | None:
        return self.places.get(place_id)
        
    async def delete(self, place_id: str) -> bool:
        if place_id in self.places:
            del self.places[place_id]
            return True
        return False

@pytest.mark.asyncio
async def test_add_and_list_places():
    repo = MockVisitedPlaceRepo()
    add_uc = AddVisitedPlaceUseCase(repo)
    list_uc = ListVisitedPlacesUseCase(repo)
    
    place1 = VisitedPlace(country="France", city="Paris", latitude=48.8, longitude=2.3)
    await add_uc.execute(place1)
    
    places = await list_uc.execute()
    assert len(places) == 1
    assert places[0].country == "France"

@pytest.mark.asyncio
async def test_duplicate_prevention():
    repo = MockVisitedPlaceRepo()
    add_uc = AddVisitedPlaceUseCase(repo)
    
    place1 = VisitedPlace(country="France", city="Paris", latitude=48.8, longitude=2.3)
    await add_uc.execute(place1)
    
    # Same country, city, very close coordinates
    place2 = VisitedPlace(country="france", city="paris", latitude=48.8005, longitude=2.3005)
    
    with pytest.raises(DuplicatePlaceError):
        await add_uc.execute(place2)

@pytest.mark.asyncio
async def test_remove_place():
    repo = MockVisitedPlaceRepo()
    add_uc = AddVisitedPlaceUseCase(repo)
    remove_uc = RemoveVisitedPlaceUseCase(repo)
    
    place1 = VisitedPlace(country="France", city="Paris", latitude=48.8, longitude=2.3)
    await add_uc.execute(place1)
    
    success = await remove_uc.execute(place1.id)
    assert success is True
    
    success_again = await remove_uc.execute(place1.id)
    assert success_again is False
