"""
Use case for removing a visited place.
"""

from backend.application.ports.visited_place_repo_port import IVisitedPlaceRepository

class RemoveVisitedPlaceUseCase:
    def __init__(self, repo: IVisitedPlaceRepository):
        self._repo = repo
        
    async def execute(self, place_id: str) -> bool:
        return await self._repo.delete(place_id)
