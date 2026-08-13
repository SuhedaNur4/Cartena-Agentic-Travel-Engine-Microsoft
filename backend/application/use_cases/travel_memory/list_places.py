"""
Use case for listing visited places.
"""

from backend.application.ports.visited_place_repo_port import IVisitedPlaceRepository
from backend.domain.models.visited_place import VisitedPlace

class ListVisitedPlacesUseCase:
    def __init__(self, repo: IVisitedPlaceRepository):
        self._repo = repo
        
    async def execute(self) -> list[VisitedPlace]:
        return await self._repo.get_all()
