"""
Domain Model for the Destination Registry.
Provides structured geographic context for destinations.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DestinationContext:
    """Represents resolved geographic information for a destination."""

    name: str
    country: str
    region: str | None = None
    lat: float | None = None
    lon: float | None = None
    population: int | None = None
    timezone: str | None = None

    @property
    def grounding_text(self) -> str:
        """Text used as context for the LLM when RAG chunks are missing."""
        parts = [f"Destination: {self.name}", f"Country: {self.country}"]
        if self.region:
            parts.append(f"Region: {self.region}")
        if self.lat is not None and self.lon is not None:
            parts.append(f"Coordinates: {self.lat}, {self.lon}")
        return ". ".join(parts) + "."
