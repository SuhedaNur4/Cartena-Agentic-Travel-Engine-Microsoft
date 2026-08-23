"""
Route Analyzer.

Determines the canonical route sequence for a trip.

Design decision: The user-supplied destination order IS the route order.
The system's job is to respect and preserve that order, not to optimize it.

If a user enters: Kyoto → Munich → Lyon
the backend must produce exactly: Kyoto → Munich → Lyon

The LLM must NOT decide or reorder the route.
The UI must present the route in this exact order.

This class is kept as the single source of truth for route metadata
(start city, ordered stops, end city) without mutating the user's order.
"""

from pydantic import BaseModel
from backend.domain.models.trip_request import TripRequest


class RouteSequence(BaseModel):
    start_city: str
    stops: list[str]  # Ordered destinations — user order preserved exactly
    end_city: str


class RouteAnalyzer:
    """
    Produces a RouteSequence from a TripRequest.

    The stops list is the user-supplied destination order, unchanged.
    start_city and end_city come from trip_context (origin/return) if provided,
    otherwise default to the first and last destination.
    """

    def analyze(self, request: TripRequest) -> RouteSequence:
        """
        Returns a RouteSequence that faithfully preserves the user's destination
        order. No TSP optimization, no geographic reordering.
        """
        destinations = list(request.destinations)

        # Derive start/end from trip_context if present; otherwise use the
        # first and last destination as anchors.
        start_city = destinations[0] if destinations else ""
        end_city = destinations[-1] if destinations else ""

        if request.trip_context:
            if request.trip_context.origin_city:
                start_city = request.trip_context.origin_city
            if request.trip_context.return_city:
                end_city = request.trip_context.return_city

        # stops = user destination order, exactly as entered
        stops = destinations

        return RouteSequence(
            start_city=start_city,
            stops=stops,
            end_city=end_city,
        )
