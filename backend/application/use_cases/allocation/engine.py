"""
Trip Allocation Engine.

Distributes total trip days across multiple destinations deterministically.

Design decision: Day allocation is computed by Python, not the LLM.
The LLM's job is to generate itinerary *content*, not to make
scheduling decisions. This keeps allocation fast, reproducible, and
independent of LLM latency.
"""

import logging
import dataclasses
from backend.core.exceptions import ValidationError
from backend.domain.models.trip_request import TripRequest

logger = logging.getLogger(__name__)


class AllocationError(ValidationError, ValueError):
    """Raised when the user's day allocation does not fit the trip."""


class AllocationEngine:
    def __init__(self, llm_client=None):
        # llm_client kept in signature for backward compatibility with DI wiring
        # but is no longer used for allocation decisions.
        pass

    async def allocate(self, request: TripRequest) -> TripRequest:
        """
        Deterministically distributes trip days across destinations.

        Single destination: trivial — all days go to it.
        Multiple destinations: even distribution with remainder added
          front-to-back (first cities get the extra day).

        USER-supplied allocation_mode == "USER" is respected as before.
        """
        destinations = request.destinations

        if len(destinations) == 1:
            allocations = {destinations[0]: request.duration_days}
            logger.info(
                "Allocation (single): %s → %d days",
                destinations[0],
                request.duration_days,
            )
            return dataclasses.replace(request, allocations=allocations)

        if request.allocation_mode == "USER" and request.allocations:
            self._validate(request.allocations, destinations, request.duration_days)
            logger.info("Allocation (user-defined): %s", request.allocations)
            return dataclasses.replace(request, allocations=request.allocations)

        # Default: deterministic even distribution
        allocations = self._even_distribution(destinations, request.duration_days)
        logger.info("Allocation (deterministic): %s", allocations)
        return dataclasses.replace(request, allocations=allocations)

    def _validate(
        self,
        allocations: dict[str, int],
        destinations: tuple[str, ...],
        total_days: int,
    ):
        if not allocations:
            raise AllocationError("Allocations dictionary is empty.")
        sum_days = 0
        for dest in destinations:
            if dest not in allocations:
                raise AllocationError(f"Destination {dest} is missing from allocations.")
            days = allocations[dest]
            if not isinstance(days, int) or days <= 0:
                raise AllocationError(
                    f"Destination {dest} has invalid days {days}. Must be > 0."
                )
            sum_days += days
        if sum_days != total_days:
            raise AllocationError(
                f"Total allocated days ({sum_days}) does not match trip duration ({total_days})."
            )

    def _even_distribution(
        self, destinations: tuple[str, ...], total_days: int
    ) -> dict[str, int]:
        """
        Distributes total_days evenly across destinations.
        Remainder days are added to front destinations.

        Example: 7 days, 3 destinations → 3, 2, 2
        """
        n = len(destinations)
        base = total_days // n
        remainder = total_days % n
        return {
            dest: base + (1 if i < remainder else 0)
            for i, dest in enumerate(destinations)
        }
