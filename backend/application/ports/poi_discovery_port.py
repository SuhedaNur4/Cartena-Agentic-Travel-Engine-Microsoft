import abc
from backend.core.exceptions import MapUnavailableError
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery

class IPOIDiscovery(abc.ABC):
    """
    Port for discovering real Points of Interest (venues) within a geographic context.
    """
    
    @abc.abstractmethod
    async def search(self, query: POISearchQuery) -> list[DiscoveredPOI]:
        """
        Search for venues using a structured query.
        
        Args:
            query: The POISearchQuery containing location, categories, intents, etc.
            
        Returns:
            A list of real venues found, empty if there are none.

        Raises:
            MapUnavailableError: when the source could not be asked, so nothing is known.
        """
        pass

    async def discover_venues(self, place: CanonicalPlace, categories: list[str]) -> list[DiscoveredPOI]:
        """
        Legacy wrapper for backward compatibility. Discovers venues around a place and returns
        an empty list when the source could not be asked.
        """
        query = POISearchQuery(
            location=place,
            categories=categories,
        )
        try:
            return await self.search(query)
        except MapUnavailableError:
            return []
