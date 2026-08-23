"""Use Case: Mark Itinerary as Completed."""

from __future__ import annotations
import logging
from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.application.ports.visited_place_repo_port import IVisitedPlaceRepository
from backend.application.services.geocoding_service import GeocodingService
from backend.domain.models.visited_place import VisitedPlace

logger = logging.getLogger(__name__)


class MarkCompletedUseCase:
    """Marks an itinerary as a completed trip (user actually went)."""

    def __init__(
        self, repo: IItineraryRepository, visited_place_repo: IVisitedPlaceRepository
    ) -> None:
        self._repo = repo
        self._visited_place_repo = visited_place_repo

    async def execute(self, itinerary_id: str, is_completed: bool) -> bool:
        logger.info(
            "Setting itinerary %s is_completed_trip to %s", itinerary_id, is_completed
        )
        success = await self._repo.mark_completed(itinerary_id, is_completed)
        if success and is_completed:
            itinerary = await self._repo.get(itinerary_id)
            if itinerary:
                service = GeocodingService()
                import asyncio
                from backend.application.use_cases.travel_memory.add_place import (
                    AddVisitedPlaceUseCase,
                    DuplicatePlaceError,
                )

                add_use_case = AddVisitedPlaceUseCase(self._visited_place_repo)

                for dest in itinerary.trip_request.destinations:
                    result = await service.search(dest)
                    if result:
                        place = VisitedPlace(
                            country=result.country,
                            city=dest,
                            latitude=result.latitude,
                            longitude=result.longitude,
                        )
                        try:
                            await add_use_case.execute(place)
                        except DuplicatePlaceError:
                            logger.info(f"{dest} is already in travel memory")
                        except Exception as e:
                            logger.warning(
                                f"Could not save {dest} to travel memory: {e}"
                            )
                    # Respect Nominatim rate limit
                    await asyncio.sleep(1.1)
        return success
