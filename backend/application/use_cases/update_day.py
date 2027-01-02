"""Use Case: UpdateDay — patch a single day's content in a saved itinerary."""

from __future__ import annotations

from collections.abc import Iterable

from backend.application.ports.itinerary_repo_port import IItineraryRepository
from backend.domain.models.itinerary import Day


def _forget_replaced_venues(saved: Day, edited: Day) -> None:
    """
    The editor changes names only. Coordinates and verified marks of a place that was
    replaced belong to the old one; they are looked up again when the plan is read.
    """
    for slot in ("morning", "afternoon", "evening"):
        saved_names = {stop.location for stop in getattr(saved, slot).stops}
        for stop in getattr(edited, slot).stops:
            if stop.location not in saved_names:
                stop.is_verified = False
                stop.lat = stop.lon = None

    meals = edited.meals
    for meal in ("breakfast", "lunch", "dinner"):
        venue, text = getattr(meals, f"{meal}_venue"), getattr(meals, meal)
        if text != getattr(saved.meals, meal) and venue.lower() not in text.lower():
            setattr(meals, f"{meal}_venue", "")
            setattr(meals, f"{meal}_lat", None)
            setattr(meals, f"{meal}_lon", None)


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
        saved_day = next(
            (d for d in itinerary.days if d.day_number == new_day.day_number), None
        ) if itinerary else None
        if not saved_day:
            return False

        _forget_replaced_venues(saved_day, new_day)
        new_day.venues_fixed = saved_day.venues_fixed
        return await self._repo.update_day(itinerary_id, new_day)

    async def save_days(self, itinerary_id: str, days: Iterable[Day]) -> None:
        """Saves days exactly as given."""
        for day in days:
            await self._repo.update_day(itinerary_id, day)
