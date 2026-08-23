"""
Port: Destination Registry Repository
Provides geographic and basic metadata for cities around the world.
"""

from typing import Protocol

from backend.domain.models.destination_registry import DestinationContext


class IDestinationRegistryRepository(Protocol):
    async def get_destination(self, name: str) -> DestinationContext | None:
        """Fetch destination context by name (case-insensitive)."""
        ...

    async def search_destinations(
        self, query: str, limit: int = 10
    ) -> list[DestinationContext]:
        """Search for destinations (for autocomplete features)."""
        ...
