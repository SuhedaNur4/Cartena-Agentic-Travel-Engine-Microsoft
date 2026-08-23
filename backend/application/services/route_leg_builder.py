"""
Application service: RouteLegBuilder

Deterministik olarak TripContext'ten ordered TravelLeg listesi üretir.
LLM bu sürecin hiçbir parçasına dahil değildir.

Semantik sabitler:
  origin       = Yolculuğun çıkış noktası
  destinations = Sıralı destinasyonlar (kullanıcının girdiği sırayla)
  return_city  = Kullanıcının dönüş yapacağı şehir

Üretilen bacak sırası:
  origin → destinations[0]
  destinations[0] → destinations[1]
  ...
  destinations[-1] → return_city    (is_return=True, yalnızca return_city != origin ise ekle)

  NOT: return_city, origin'e dönüş noktasıdır.
  Return leg her zaman origin'e değil, return_city'den origin'e döner.
  Eğer return_city == origin, return leg ayrıca eklenmez (zaten örtük).
"""

from __future__ import annotations

import logging
import math
from dataclasses import replace

from backend.domain.models.trip_context import TransportMode, TravelLeg, TripContext

logger = logging.getLogger(__name__)

# Haversine için Dünya yarıçapı (km)
_EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """İki koordinat arasındaki kuş uçuşu mesafeyi km cinsinden döndürür."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * _EARTH_RADIUS_KM * math.asin(math.sqrt(a))


class RouteLegBuilder:
    """
    Builds an ordered, deterministic list of TravelLeg objects from a TripContext.

    Country resolution is attempted via the injected GeocodingService.
    If geocoding fails, country falls back to 'Unknown' — the TransportResearchService
    will still generate candidate modes via the distance heuristic.
    """

    def __init__(self, geocoding_service=None) -> None:
        """
        Args:
            geocoding_service: Optional GeocodingService instance.
                               If None, country info is taken from TripContext directly.
        """
        self._geo = geocoding_service

    async def build(
        self,
        context: TripContext,
        destinations: list[str],
    ) -> list[TravelLeg]:
        """
        Build the deterministic leg list.

        Args:
            context:      TripContext with origin, return_city, airports, dates.
            destinations: Ordered list of destination city names.

        Returns:
            Ordered list of TravelLeg objects. Always deterministic.
        """
        if not destinations:
            logger.warning(
                "RouteLegBuilder: no destinations provided — returning empty legs"
            )
            return []

        # Resolve countries for each stop
        stops: list[tuple[str, str]] = []  # (city, country)
        stops.append((context.origin_city, context.origin_country))

        for dest in destinations:
            country = await self._resolve_country(dest, context.origin_country)
            stops.append((dest, country))

        # Determine return city and country
        return_city = getattr(context, "return_city", None) or context.origin_city
        return_country = (
            getattr(context, "return_country", None) or context.origin_country
        )
        if not return_city:
            return_city = context.origin_city
            return_country = context.origin_country

        legs: list[TravelLeg] = []

        # Build forward legs: stop[0] → stop[1] → ... → stop[-1]
        for i in range(len(stops) - 1):
            from_city, from_country = stops[i]
            to_city, to_country = stops[i + 1]
            leg = TravelLeg(
                from_destination=from_city,
                from_country=from_country,
                to_destination=to_city,
                to_country=to_country,
                transport_mode=TransportMode.AUTO,  # TransportResearchService will decide
            )
            legs.append(leg)
            logger.debug("RouteLegBuilder: added leg %s → %s", from_city, to_city)

        # Build return leg: last_destination → return_city → (implicit back to origin)
        # The return leg goes FROM return_city TO origin.
        # return_city is where the user finishes their trip.
        last_city, last_country = stops[-1]

        # Only add a return leg if the last destination is NOT the origin
        # i.e., the user isn't ending their journey where they started
        origin_city_norm = context.origin_city.strip().lower()
        last_city_norm = last_city.strip().lower()

        if last_city_norm != origin_city_norm:
            return_leg = TravelLeg(
                from_destination=last_city,
                from_country=last_country,
                to_destination=context.origin_city,
                to_country=context.origin_country,
                transport_mode=TransportMode.AUTO,
                is_return=True,
            )
            legs.append(return_leg)
            logger.debug(
                "RouteLegBuilder: added return leg %s → %s",
                last_city,
                context.origin_city,
            )
        else:
            logger.debug(
                "RouteLegBuilder: last destination == origin (%s), skipping return leg",
                last_city,
            )

        logger.info(
            "RouteLegBuilder: built %d legs for %d destinations",
            len(legs),
            len(destinations),
        )
        return legs

    async def _resolve_country(self, city: str, fallback: str) -> str:
        """Try geocoding service; fall back gracefully."""
        if self._geo is None:
            return fallback
        try:
            result = await self._geo.search(city)
            if result and result.country:
                return result.country
        except Exception as exc:  # noqa: BLE001
            logger.warning("RouteLegBuilder: geocoding failed for %s: %s", city, exc)
        return fallback
