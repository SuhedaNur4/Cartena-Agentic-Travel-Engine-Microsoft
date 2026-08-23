"""
Application service: TransportResearchService

Evidence-based transport option generator for travel legs.

Design principles:
  1. Python decides candidate modes (not LLM)
  2. None > invented price/duration  
  3. is_live_data = False always (no live API in this phase)
  4. Intra-city facts come from city_transport.json (curated static DB)
  5. LLM receives evidence as context; it only converts to prose

Architecture:
  RouteLegBuilder → legs
  TransportResearchService → TransportOption[] per leg + CityTransportFact per city
  StateGraph → evidence context injected into prompt
  LLM → reads facts, writes explanation
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Optional

from backend.domain.models.transport import (
    CandidateMode,
    CityTransportFact,
    CityTransportRoute,
    TransportOption,
)
from backend.domain.models.trip_context import TravelLeg
from backend.infrastructure.transport.country_registry import (
    build_google_flights_url,
    build_omio_url,
    build_rome2rio_url,
    get_country_providers,
    get_special_pair_modes,
)

logger = logging.getLogger(__name__)

_EARTH_RADIUS_KM = 6371.0

# Average speeds for duration estimation (km/h)
_SPEED = {
    "flight": 820,  # cruising speed incl. ~1h airport overhead
    "train": 160,  # average high-speed rail
    "bus": 80,  # average intercity bus
    "ferry": 35,
}

# Default city_transport.json path (can be overridden for testing)
_CITY_TRANSPORT_DB_PATH = (
    Path(__file__).parent.parent.parent / "data" / "city_transport.json"
)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def _estimate_duration(distance_km: float, mode: str) -> Optional[int]:
    """Estimate duration in minutes. Returns None if mode unknown."""
    speed = _SPEED.get(mode)
    if not speed:
        return None
    # Add fixed overhead per mode
    overhead_min = {"flight": 120, "train": 20, "bus": 10, "ferry": 30}.get(mode, 0)
    return int((distance_km / speed) * 60) + overhead_min


class TransportResearchService:
    """
    Generates evidence-backed TransportOption lists for each travel leg,
    and CityTransportFact objects for intra-city travel.

    All data is static/estimated (is_live_data=False).
    Duration and price are None when not confidently knowable.
    """

    def __init__(
        self,
        geocoding_service=None,
        city_transport_db_path: Optional[Path] = None,
    ) -> None:
        self._geo = geocoding_service
        self._city_db: dict = {}
        self._load_city_db(city_transport_db_path or _CITY_TRANSPORT_DB_PATH)

    def _load_city_db(self, path: Path) -> None:
        try:
            with open(path, encoding="utf-8") as f:
                self._city_db = json.load(f)
            logger.info(
                "TransportResearchService: loaded city_transport.json (%d cities)",
                len(self._city_db),
            )
        except Exception as exc:
            logger.warning(
                "TransportResearchService: could not load city_transport.json: %s", exc
            )
            self._city_db = {}

    # ── Public API ─────────────────────────────────────────────────────────────

    async def research_leg(
        self,
        leg: TravelLeg,
    ) -> list[TransportOption]:
        """
        Return a list of TransportOption objects for a given leg.
        Always returns at least one fallback (Rome2Rio link).
        """
        from_city = leg.from_destination
        to_city = leg.to_destination
        from_country = leg.from_country
        to_country = leg.to_country
        is_international = (
            from_country.lower() != to_country.lower()
            and from_country not in ("Unknown", "Auto")
            and to_country not in ("Unknown", "Auto")
        )

        # Resolve coordinates for distance calculation
        distance_km: Optional[float] = await self._get_distance(from_city, to_city)

        # Determine candidate modes
        candidates = self._get_candidate_modes(
            from_city, to_city, is_international, distance_km
        )

        options: list[TransportOption] = []

        if is_international:
            options.extend(
                self._build_international_options(
                    from_city, to_city, distance_km, candidates
                )
            )
        else:
            options.extend(
                self._build_domestic_options(
                    from_city, to_city, from_country, distance_km, candidates
                )
            )

        # Always append universal fallback (Rome2Rio) if not already present
        domains = {o.source_domain for o in options}
        if "rome2rio.com" not in domains:
            options.append(
                TransportOption(
                    mode="multi",
                    operator="Rome2Rio",
                    source_url=build_rome2rio_url(from_city, to_city),
                    source_domain="rome2rio.com",
                    source_type="aggregator",
                    confidence="medium",
                    is_live_data=False,
                    notes="Compare all available transport options",
                )
            )

        # Mark recommended (first option)
        if options:
            options[0] = _mark_recommended(options[0])

        logger.info(
            "TransportResearchService: %s → %s → %d options",
            from_city,
            to_city,
            len(options),
        )
        return options

    def get_city_transport_fact(self, city: str) -> Optional[CityTransportFact]:
        """
        Return intra-city transport facts from the static database.
        Returns None if city not in database (LLM will use general knowledge with a caveat).
        """
        # Normalize city name for lookup
        city_norm = city.strip()
        data = self._city_db.get(city_norm)
        if not data:
            # Try case-insensitive
            for key, val in self._city_db.items():
                if key.lower() == city_norm.lower():
                    data = val
                    break

        if not data:
            logger.debug(
                "TransportResearchService: no city_transport entry for '%s'", city
            )
            return None

        routes = [
            CityTransportRoute(
                from_place=r["from_place"],
                to_place=r["to_place"],
                line=r["line"],
                duration_minutes=r["duration_minutes"],
                price=r.get("price"),
                currency=r.get("currency", ""),
                notes=r.get("notes", ""),
                source=r.get("source", ""),
            )
            for r in data.get("key_routes", [])
        ]

        return CityTransportFact(
            city=city_norm,
            transport_card=data.get("transport_card"),
            card_info=data.get("card_info", ""),
            key_routes=routes,
            source_url=data.get("source_url", ""),
            is_live_data=False,
        )

    # ── Candidate mode selection ───────────────────────────────────────────────

    def _get_candidate_modes(
        self,
        from_city: str,
        to_city: str,
        is_international: bool,
        distance_km: Optional[float],
    ) -> list[CandidateMode]:
        """
        Determine viable transport modes using:
          1. Special city pair overrides
          2. Distance + international heuristic table
        Never uses the blunt ">1500km = flight" rule alone.
        """
        # Check special pairs first
        special = get_special_pair_modes(from_city, to_city)
        if special:
            return [
                CandidateMode(mode=m, is_recommended=(i == 0))
                for i, m in enumerate(special)
            ]

        dist = distance_km or 0

        if is_international:
            if dist > 2000:
                # Long international: flight only
                return [CandidateMode(mode="flight", is_recommended=True)]
            elif dist > 800:
                # Mid international: flight primary, rail/bus if border neighbors
                return [
                    CandidateMode(
                        mode="flight", is_recommended=True, notes="Fastest option"
                    ),
                    CandidateMode(
                        mode="train", notes="Check if rail connection exists"
                    ),
                ]
            else:
                # Short international: flight + rail/bus viable
                return [
                    CandidateMode(mode="flight", is_recommended=True),
                    CandidateMode(mode="train"),
                    CandidateMode(mode="bus"),
                ]
        else:
            # Domestic
            if dist > 400:
                return [
                    CandidateMode(
                        mode="train",
                        is_recommended=True,
                        notes="Fastest domestic option",
                    ),
                    CandidateMode(mode="bus", notes="More economical"),
                ]
            elif dist > 100:
                return [
                    CandidateMode(mode="train", is_recommended=True),
                    CandidateMode(mode="bus"),
                ]
            else:
                return [
                    CandidateMode(mode="bus", is_recommended=True),
                    CandidateMode(mode="train"),
                ]

    # ── Option builders ────────────────────────────────────────────────────────

    def _build_international_options(
        self,
        from_city: str,
        to_city: str,
        distance_km: Optional[float],
        candidates: list[CandidateMode],
    ) -> list[TransportOption]:
        options = []
        for c in candidates:
            if c.mode == "flight":
                duration = (
                    _estimate_duration(distance_km, "flight") if distance_km else None
                )
                options.append(
                    TransportOption(
                        mode="flight",
                        operator="Google Flights",
                        source_url=build_google_flights_url(from_city, to_city),
                        source_domain="google.com/travel/flights",
                        source_type="aggregator",
                        confidence="medium",
                        is_live_data=False,
                        is_recommended=c.is_recommended,
                        duration_minutes=duration,
                        price_min=None,  # Never invent prices
                        price_max=None,
                        currency=None,
                        notes="Estimated duration · Verify with provider for live fares",
                    )
                )
                # Also add Omio for cross-checking
                options.append(
                    TransportOption(
                        mode="flight",
                        operator="Omio",
                        source_url=build_omio_url(from_city, to_city),
                        source_domain="omio.com",
                        source_type="aggregator",
                        confidence="medium",
                        is_live_data=False,
                        notes="Compare flights and alternatives",
                    )
                )
            elif c.mode == "train":
                duration = (
                    _estimate_duration(distance_km, "train") if distance_km else None
                )
                options.append(
                    TransportOption(
                        mode="train",
                        operator="Trainline Europe",
                        source_url=f"https://www.thetrainline.com/",
                        source_domain="thetrainline.com",
                        source_type="aggregator",
                        confidence="medium",
                        is_live_data=False,
                        duration_minutes=duration,
                        notes=c.notes
                        or "Check availability for this international rail route",
                    )
                )
        return options

    def _build_domestic_options(
        self,
        from_city: str,
        to_city: str,
        country: str,
        distance_km: Optional[float],
        candidates: list[CandidateMode],
    ) -> list[TransportOption]:
        options = []
        for c in candidates:
            providers = get_country_providers(country, c.mode)
            duration = _estimate_duration(distance_km, c.mode) if distance_km else None

            if providers:
                for p in providers:
                    options.append(
                        TransportOption(
                            mode=c.mode,
                            operator=p["operator"],
                            source_url=p["url"],
                            source_domain=p["url"].split("/")[2],
                            source_type=p["type"],
                            confidence="high" if p["type"] == "official" else "medium",
                            is_live_data=False,
                            is_recommended=c.is_recommended
                            and not options,  # first is recommended
                            duration_minutes=duration,
                            price_min=None,  # Static data, no reliable prices
                            price_max=None,
                            currency=None,
                            notes="Estimated duration · Prices vary by date and class",
                        )
                    )
            else:
                # No country-specific provider: use Rome2Rio
                options.append(
                    TransportOption(
                        mode=c.mode,
                        operator="Rome2Rio",
                        source_url=build_rome2rio_url(from_city, to_city),
                        source_domain="rome2rio.com",
                        source_type="aggregator",
                        confidence="medium",
                        is_live_data=False,
                        duration_minutes=duration,
                        notes="Estimated duration · Check provider for live schedules",
                    )
                )

        return options

    # ── Geo helpers ────────────────────────────────────────────────────────────

    async def _get_distance(self, from_city: str, to_city: str) -> Optional[float]:
        if self._geo is None:
            return None
        try:
            r1 = await self._geo.search(from_city)
            r2 = await self._geo.search(to_city)
            if r1 and r2:
                return _haversine_km(
                    r1.latitude, r1.longitude, r2.latitude, r2.longitude
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("TransportResearchService: distance calc failed: %s", exc)
        return None


def _mark_recommended(opt: TransportOption) -> TransportOption:
    """Return a copy with is_recommended=True."""
    from dataclasses import replace

    return replace(opt, is_recommended=True)
