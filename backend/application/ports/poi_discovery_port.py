import abc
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
            A list of real venues found. Should return an empty list if none found or lookup fails.
        """
        pass

    async def discover_venues(self, place: CanonicalPlace, categories: list[str]) -> list[DiscoveredPOI]:
        """
        Legacy wrapper for backward compatibility. Discovers venues around a place.
        """
        query = POISearchQuery(
            location=place,
            categories=categories,
        )
        return await self.search(query)
