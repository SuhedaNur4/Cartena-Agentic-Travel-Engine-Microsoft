"""
Port definition for Visited Place Repository.
"""

from typing import Protocol
from backend.domain.models.visited_place import VisitedPlace

class IVisitedPlaceRepository(Protocol):
    """
    Interface for storing and retrieving user's travel memory (Visited Places).
    """
    
    async def save(self, place: VisitedPlace) -> None:
        """Saves a new visited place."""
        ...
        
    async def get_all(self) -> list[VisitedPlace]:
        """Retrieves all visited places."""
        ...
        
    async def get_by_id(self, place_id: str) -> VisitedPlace | None:
        """Retrieves a specific visited place by ID."""
        ...
        
    async def delete(self, place_id: str) -> bool:
        """Deletes a visited place by ID. Returns True if deleted, False if not found."""
        ...
