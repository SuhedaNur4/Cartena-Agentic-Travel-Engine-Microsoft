"""
Use case for adding a new visited place.
"""

from typing import Any
from backend.application.ports.visited_place_repo_port import IVisitedPlaceRepository
from backend.domain.models.visited_place import VisitedPlace


class DuplicatePlaceError(ValueError):
    """Raised when the place is already in the travel memory."""

    pass


class AddVisitedPlaceUseCase:
    """
    Adds a new visited place to the user's travel memory.
    Enforces duplication checks.
    """

    def __init__(self, repo: IVisitedPlaceRepository):
        self._repo = repo

    async def execute(self, place: VisitedPlace) -> VisitedPlace:
        # Check for duplicates based on logical identity: country, city, lat, lon
        # In a real heavy-load scenario this would be a DB query,
        # but for personal travel memory we can afford retrieving all to check,
        # or we could add a `find_by_attributes` port. MVP: check in-memory.
        all_places = await self._repo.get_all()

        for p in all_places:
            # Simple heuristic for coordinate similarity to avoid floating point strict equality issues
            lat_diff = abs(p.latitude - place.latitude)
            lon_diff = abs(p.longitude - place.longitude)

            # If country and city match, and coordinates are practically identical
            if (
                p.country.lower() == place.country.lower()
                and (p.city or "").lower() == (place.city or "").lower()
                and lat_diff < 0.001
                and lon_diff < 0.001
            ):
                raise DuplicatePlaceError(
                    "This place is already in your travel memory."
                )

        await self._repo.save(place)
        return place
