"""Use Case: UpdateDay — patch a single day's content in a saved itinerary."""

from __future__ import annotations

import dataclasses

from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.domain.models.itinerary import Day


class UpdateDayUseCase:
    def __init__(self, repo: IItineraryRepository) -> None:
        self._repo = repo

    async def execute(
        self,
        itinerary_id: str,
        new_day: Day,
    ) -> bool:
        """
        Apply partial updates to a single day of a saved itinerary.

        Args:
            itinerary_id: UUID of the saved itinerary.
            new_day:      The updated Day object to replace the existing one.

        Returns:
            True if the day was found and updated, False if not found.
        """
        itinerary = await self._repo.get(itinerary_id)
        if not itinerary:
            return False

        target_day: Day | None = next(
            (d for d in itinerary.days if d.day_number == new_day.day_number), None
        )
        if target_day is not None:
            day_idx = itinerary.days.index(target_day)
            itinerary.days[day_idx] = new_day

        await self._repo.update(itinerary)
        return True
