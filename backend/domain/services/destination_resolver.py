"""
Domain Service: Destination Resolver
Resolves geographic context for a given destination name using the Registry.
"""

from __future__ import annotations

from backend.application.ports.registry_repo_port import IDestinationRegistryRepository
from backend.domain.models.destination_registry import DestinationContext


class DestinationResolver:
    def __init__(self, registry_repo: IDestinationRegistryRepository):
        self._registry_repo = registry_repo

    async def resolve(self, destination_name: str) -> DestinationContext | None:
        """
        Attempt to resolve a city/destination name to its geographic context.
        """
        # We can add aliasing logic or normalizations here later if needed.
        return await self._registry_repo.get_destination(destination_name.strip())
