"""
Domain Service: Destination Resolver
Resolves geographic context for a given destination name using the Registry.
"""

from __future__ import annotations

from backend.application.ports.registry_repo_port import IDestinationRegistryRepository
from backend.domain.models.destination_registry import DestinationContext
from backend.application.services.geocoding_service import GeocodingService


class DestinationResolver:
    def __init__(
        self,
        registry_repo: IDestinationRegistryRepository,
        geocoding_service: GeocodingService | None = None,
    ):
        self._registry_repo = registry_repo
        self._geocoding_service = geocoding_service or GeocodingService()

    async def resolve(self, destination_name: str) -> DestinationContext | None:
        """
        Attempt to resolve a city/destination name to its geographic context.
        First checks local registry. If not found, uses geocoding service (Nominatim).
        """
        name = destination_name.strip()
        result = await self._registry_repo.get_destination(name)

        if not result and self._geocoding_service:
            geo = await self._geocoding_service.search(name)
            if geo:
                result = DestinationContext(
                    name=geo.city or name,
                    country=geo.country,
                    region=None,
                    lat=geo.latitude,
                    lon=geo.longitude,
                    population=0,
                    timezone=None,
                )

        return result
