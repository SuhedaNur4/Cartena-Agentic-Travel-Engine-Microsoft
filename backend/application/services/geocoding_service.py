"""
Geocoding Service for Travel Memory location search.
Provides an isolated boundary for geographic lookups, completely separate
from the itinerary generation's KnowledgeService.
"""

from typing import Any
from dataclasses import dataclass

@dataclass
class GeocodingResult:
    city: str | None
    country: str
    latitude: float
    longitude: float


class GeocodingService:
    """
    Service responsible for converting location strings (e.g. 'Tokyo') 
    into coordinates for the Travel Memory map.
    MVP implementation uses a static dictionary. Later, this can be 
    upgraded to use Google Maps Geocoding API or similar.
    """
    
    # MVP static lookup table
    _MOCK_DB = {
        "tokyo": GeocodingResult(city="Tokyo", country="Japan", latitude=35.6762, longitude=139.6503),
        "paris": GeocodingResult(city="Paris", country="France", latitude=48.8566, longitude=2.3522),
        "new york": GeocodingResult(city="New York", country="USA", latitude=40.7128, longitude=-74.0060),
        "london": GeocodingResult(city="London", country="UK", latitude=51.5074, longitude=-0.1278),
        "istanbul": GeocodingResult(city="Istanbul", country="Turkey", latitude=41.0082, longitude=28.9784),
        "rome": GeocodingResult(city="Rome", country="Italy", latitude=41.9028, longitude=12.4964),
        "berlin": GeocodingResult(city="Berlin", country="Germany", latitude=52.5200, longitude=13.4050),
        "sydney": GeocodingResult(city="Sydney", country="Australia", latitude=-33.8688, longitude=151.2093),
        "rio de janeiro": GeocodingResult(city="Rio de Janeiro", country="Brazil", latitude=-22.9068, longitude=-43.1729),
        "cape town": GeocodingResult(city="Cape Town", country="South Africa", latitude=-33.9249, longitude=18.4241),
        "japan": GeocodingResult(city=None, country="Japan", latitude=36.2048, longitude=138.2529),
        "france": GeocodingResult(city=None, country="France", latitude=46.2276, longitude=2.2137),
    }

    async def search(self, query: str) -> GeocodingResult | None:
        """
        Searches for a location and returns its geographic details.
        Returns None if not found.
        """
        if not query:
            return None
            
        normalized_query = query.strip().lower()
        
        # Simple exact match
        if normalized_query in self._MOCK_DB:
            return self._MOCK_DB[normalized_query]
            
        # Fallback: check if query is a substring of any key
        for key, result in self._MOCK_DB.items():
            if normalized_query in key or key in normalized_query:
                return result
                
        return None
