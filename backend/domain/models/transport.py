"""
Domain models: Evidence-Based Transport

These models represent transport options and city transport facts,
carrying provenance metadata (source, confidence, is_live_data).

Design principles:
- None > invented value: unknown prices/durations stay None
- is_live_data marks whether data came from a live API or is static/estimated
- LLM reads these as facts; it never generates them
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


# ── Inter-city transport ───────────────────────────────────────────────────────


@dataclass
class CandidateMode:
    """A viable transport mode for a specific travel leg."""

    mode: str           # "flight" | "train" | "bus" | "ferry"
    is_recommended: bool = False
    notes: str = ""     # "Eurostar available" | "Border crossing required"


@dataclass
class TransportOption:
    """
    A concrete transport option for a travel leg, with full provenance.

    Key invariants:
    - price_min / price_max are None when unknown (never invented).
    - duration_minutes is None when unknown.
    - is_live_data = False means this is a static estimate or link-only entry.
    - confidence: "high" = official operator data; "medium" = aggregator;
                  "low" = rough estimate based on distance/route type.
    """

    mode: str                       # "flight" | "train" | "bus" | "ferry"
    operator: str                   # "TCDD" | "Deutsche Bahn" | "Unknown"
    source_url: str                 # Deep-link search URL
    source_domain: str              # "bahn.de" | "rome2rio.com"
    source_type: str                # "official_operator" | "aggregator" | "estimate_only"
    confidence: str                 # "high" | "medium" | "low"
    is_live_data: bool = False      # True only when fetched from a live API

    duration_minutes: Optional[int] = None   # None = unknown
    price_min: Optional[float] = None        # None = unknown, never invent
    price_max: Optional[float] = None
    currency: Optional[str] = None
    notes: str = ""                          # "Estimated · Verify with provider"
    is_recommended: bool = False


# ── Intra-city transport ───────────────────────────────────────────────────────


@dataclass
class CityTransportRoute:
    """
    A single intra-city route entry from the static city transport database.
    Provides factual data that LLM converts to readable explanation.
    """

    from_place: str
    to_place: str
    line: str                       # "JR Sagano Line" | "U-Bahn S1"
    duration_minutes: int
    price: Optional[int] = None     # Integer (local currency smallest unit)
    currency: str = ""
    notes: str = ""
    source: str = ""                # "JR West" | "MVV Munich"


@dataclass
class CityTransportFact:
    """
    Evidence-layer facts about a city's transport system.
    Populated from city_transport.json (static, curated dataset).
    LLM receives this as [CITY TRANSPORT FACTS] in prompt;
    it may only paraphrase, never modify the figures.
    """

    city: str
    transport_card: Optional[str] = None   # "ICOCA" | "Oyster" | "Navigo"
    card_info: str = ""                    # One-sentence description
    key_routes: list[CityTransportRoute] = field(default_factory=list)
    source_url: str = ""
    is_live_data: bool = False
