"""Use Case: Delete Itinerary (Soft Delete)."""

from __future__ import annotations
import logging
from backend.application.ports.itinerary_repo_port import IItineraryRepository

logger = logging.getLogger(__name__)


class DeleteItineraryUseCase:
    """Soft deletes an itinerary."""

    def __init__(self, repo: IItineraryRepository) -> None:
        self._repo = repo

    async def execute(self, itinerary_id: str) -> bool:
        logger.info("Soft deleting itinerary %s", itinerary_id)
        return await self._repo.delete(itinerary_id)
