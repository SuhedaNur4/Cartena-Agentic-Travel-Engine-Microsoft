import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.domain.models.trip_context import TripContext, TransportMode


@dataclass
class TripContextViolation:
    code: str
    message: str
    suggestion: str | None = None
    is_hard_block: bool = True


@dataclass
class TripContextValidationResult:
    is_valid: bool
    violations: list[TripContextViolation]


class TripContextValidator:
    """Pre-generation deterministic validator for geographic sanity."""

    _airports: dict[str, dict[str, Any]] | None = None

    @classmethod
    def _load_airports(cls) -> dict[str, dict[str, Any]]:
        if cls._airports is None:
            path = Path("backend/data/airports.json")
            if path.exists():
                cls._airports = json.loads(path.read_text(encoding="utf-8"))
            else:
                cls._airports = {}
        return cls._airports

    @classmethod
    async def validate(
        cls, context: TripContext, destinations: tuple[str, ...], resolver: Any = None
    ) -> TripContextValidationResult:
        violations: list[TripContextViolation] = []
        airports = cls._load_airports()

        # 0. Check if destinations are resolvable
        if resolver:
            for dest in destinations:
                resolved = await resolver.resolve(dest)
                if not resolved:
                    violations.append(
                        TripContextViolation(
                            code="UNRESOLVABLE_DESTINATION",
                            message=f"Could not locate destination '{dest}' on the map. Please check your spelling or use a more recognizable city name.",
                            suggestion=f"Try removing {dest} or replacing it with a nearby larger city.",
                            is_hard_block=True,
                        )
                    )

        # 1. Dates inconsistency
        if context.departure_date and context.return_date:
            if context.return_date < context.departure_date:
                violations.append(
                    TripContextViolation(
                        code="DATE_INCONSISTENCY",
                        message=f"Return date {context.return_date} cannot be before departure date {context.departure_date}.",
                    )
                )

        # 2. Return airport country/city mismatch without travel leg
        if context.return_airport and context.return_airport in airports:
            airport_data = airports[context.return_airport]
            final_dest = destinations[-1]

            # If final destination is different from the return airport's city
            if (
                final_dest.lower() != airport_data["city"].lower()
                and context.return_city
                and context.return_city.lower() != final_dest.lower()
            ):
                # Check if there is an explicit return leg
                has_return_leg = any(
                    leg.to_destination.lower() == airport_data["city"].lower()
                    or (
                        context.return_city
                        and leg.to_destination.lower() == context.return_city.lower()
                    )
                    for leg in context.travel_legs
                )
                if not has_return_leg:
                    violations.append(
                        TripContextViolation(
                            code="RETURN_LEG_MISSING",
                            message=f"Your final destination is {final_dest}, but your return airport is {context.return_airport} ({airport_data['city']}, {airport_data['country']}).",
                            suggestion=f"Add a travel leg to {airport_data['city']} or change your return airport.",
                            is_hard_block=True,
                        )
                    )

        # 3. Geographically implausible transport (Train for extremely far or sea-separated countries)
        # Note: We relax the 'different countries = invalid' rule.
        # But we still block obviously wrong ones like Japan to Turkey by Train.
        for leg in context.travel_legs:
            if leg.is_international and leg.transport_mode == TransportMode.TRAIN:
                # We can add a simple heuristics table for known impossible train routes
                # E.g., Japan is an island. You cannot take a train out of Japan.
                island_countries = {
                    "Japan",
                    "United Kingdom",
                    "Australia",
                    "New Zealand",
                    "Iceland",
                    "Philippines",
                }
                if (
                    leg.from_country in island_countries
                    or leg.to_country in island_countries
                ):
                    # Exception: UK to France (Eurostar)
                    if not (
                        (
                            leg.from_country == "United Kingdom"
                            and leg.to_country == "France"
                        )
                        or (
                            leg.from_country == "France"
                            and leg.to_country == "United Kingdom"
                        )
                    ):
                        violations.append(
                            TripContextViolation(
                                code="INTL_TRAIN_LEG",
                                message=f"Train travel is not geographically possible between {leg.from_country} and {leg.to_country}.",
                                suggestion="Change the transport mode to Flight.",
                                is_hard_block=True,
                            )
                        )

                # Broadly separate continents (e.g. Turkey <-> Japan)
                # A very basic rule for PoC: if it's Turkey to Japan, block train.
                if (leg.from_country == "Japan" and leg.to_country == "Turkey") or (
                    leg.from_country == "Turkey" and leg.to_country == "Japan"
                ):
                    violations.append(
                        TripContextViolation(
                            code="INTL_TRAIN_LEG",
                            message=f"Train travel between {leg.from_country} and {leg.to_country} is not feasible for a standard trip.",
                            suggestion="Change the transport mode to Flight.",
                            is_hard_block=True,
                        )
                    )

        is_valid = len([v for v in violations if v.is_hard_block]) == 0
        return TripContextValidationResult(is_valid=is_valid, violations=violations)
