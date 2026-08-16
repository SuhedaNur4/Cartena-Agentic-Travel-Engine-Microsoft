"""
Infrastructure: Country Transport Registry

Statik ülke bazlı operatör ve rezervasyon URL tablosu.
Gerçek zamanlı API yok — sadece resmi servis deep-link'leri.

Genişletme: Bu dosyayı düzenleyerek yeni ülke veya operatör ekleyebilirsiniz.
"""

from __future__ import annotations

from typing import Optional

# ── Registry ──────────────────────────────────────────────────────────────────
# Format:
#   country_name → { transport_mode → { "operator": str, "url": str, "type": str } }
# type: "official" | "aggregator"

COUNTRY_TRANSPORT_REGISTRY: dict[str, dict[str, list[dict]]] = {
    "Turkey": {
        "train": [
            {
                "operator": "TCDD Taşımacılık",
                "url": "https://bilet.tcddtasimacilik.gov.tr/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "Obilet",
                "url": "https://www.obilet.com/",
                "type": "aggregator",
            },
            {
                "operator": "Flixbus TR",
                "url": "https://global.flixbus.com/",
                "type": "official",
            },
        ],
    },
    "Germany": {
        "train": [
            {
                "operator": "Deutsche Bahn",
                "url": "https://www.bahn.de/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "FlixBus",
                "url": "https://www.flixbus.de/",
                "type": "official",
            }
        ],
    },
    "France": {
        "train": [
            {
                "operator": "SNCF Connect",
                "url": "https://www.sncf-connect.com/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "FlixBus France",
                "url": "https://www.flixbus.fr/",
                "type": "official",
            }
        ],
    },
    "United Kingdom": {
        "train": [
            {
                "operator": "Trainline",
                "url": "https://www.thetrainline.com/",
                "type": "aggregator",
            },
            {
                "operator": "National Rail",
                "url": "https://www.nationalrail.co.uk/",
                "type": "official",
            },
        ],
        "bus": [
            {
                "operator": "National Express",
                "url": "https://www.nationalexpress.com/",
                "type": "official",
            }
        ],
    },
    "Japan": {
        "train": [
            {
                "operator": "JR East / West / Central",
                "url": "https://www.jrpass.com/trains",
                "type": "aggregator",
            },
            {
                "operator": "Hyperdia (time tables)",
                "url": "https://www.hyperdia.com/",
                "type": "aggregator",
            },
        ],
        "bus": [
            {
                "operator": "Willer Express",
                "url": "https://willerexpress.com/en/",
                "type": "official",
            }
        ],
    },
    "Italy": {
        "train": [
            {
                "operator": "Trenitalia",
                "url": "https://www.trenitalia.com/",
                "type": "official",
            },
            {
                "operator": "Italo",
                "url": "https://www.italotreno.it/",
                "type": "official",
            },
        ],
        "bus": [
            {
                "operator": "FlixBus Italy",
                "url": "https://www.flixbus.it/",
                "type": "official",
            }
        ],
    },
    "Spain": {
        "train": [
            {
                "operator": "Renfe",
                "url": "https://www.renfe.com/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "ALSA",
                "url": "https://www.alsa.com/",
                "type": "official",
            }
        ],
    },
    "Netherlands": {
        "train": [
            {
                "operator": "NS International",
                "url": "https://www.nsinternational.com/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "FlixBus NL",
                "url": "https://www.flixbus.nl/",
                "type": "official",
            }
        ],
    },
    "Austria": {
        "train": [
            {
                "operator": "ÖBB",
                "url": "https://www.oebb.at/",
                "type": "official",
            }
        ],
    },
    "Switzerland": {
        "train": [
            {
                "operator": "SBB",
                "url": "https://www.sbb.ch/",
                "type": "official",
            }
        ],
    },
    "United States": {
        "train": [
            {
                "operator": "Amtrak",
                "url": "https://www.amtrak.com/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "FlixBus USA",
                "url": "https://www.flixbus.com/",
                "type": "official",
            }
        ],
    },
    "Czech Republic": {
        "train": [
            {
                "operator": "Czech Railways (ČD)",
                "url": "https://www.cd.cz/",
                "type": "official",
            },
            {
                "operator": "RegioJet",
                "url": "https://www.regiojet.com/",
                "type": "official",
            },
        ],
    },
    "Serbia": {
        "train": [
            {
                "operator": "Srbijavoz",
                "url": "https://www.srbijavoz.rs/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "BusTicket4.me",
                "url": "https://www.busticket4.me/",
                "type": "aggregator",
            }
        ],
    },
    "Greece": {
        "train": [
            {
                "operator": "Hellenic Train",
                "url": "https://www.hellenictrain.gr/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "KTEL",
                "url": "https://www.ktel.org/",
                "type": "official",
            }
        ],
    },
    "Portugal": {
        "train": [
            {
                "operator": "CP Portugal",
                "url": "https://www.cp.pt/",
                "type": "official",
            }
        ],
    },
    "Poland": {
        "train": [
            {
                "operator": "PKP Intercity",
                "url": "https://www.intercity.pl/",
                "type": "official",
            }
        ],
    },
    "Hungary": {
        "train": [
            {
                "operator": "MÁV-Start",
                "url": "https://jegy.mav.hu/",
                "type": "official",
            }
        ],
    },
    "Croatia": {
        "train": [
            {
                "operator": "HŽ Putnički prijevoz",
                "url": "https://www.hzpp.hr/",
                "type": "official",
            }
        ],
    },
    "Thailand": {
        "train": [
            {
                "operator": "State Railway of Thailand",
                "url": "https://www.railway.co.th/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "12Go Asia",
                "url": "https://12go.asia/",
                "type": "aggregator",
            }
        ],
    },
    "Vietnam": {
        "train": [
            {
                "operator": "Vietnam Railways",
                "url": "https://www.vr.com.vn/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "Baolau",
                "url": "https://baolau.com/",
                "type": "aggregator",
            }
        ],
    },
    "India": {
        "train": [
            {
                "operator": "IRCTC",
                "url": "https://www.irctc.co.in/",
                "type": "official",
            }
        ],
        "bus": [
            {
                "operator": "redBus",
                "url": "https://www.redbus.in/",
                "type": "aggregator",
            }
        ],
    },
    "China": {
        "train": [
            {
                "operator": "12306 (China Railway)",
                "url": "https://www.12306.cn/",
                "type": "official",
            }
        ],
    },
}

# ── Universal fallbacks ─────────────────────────────────────────────────────────

UNIVERSAL_FALLBACK_AGGREGATOR = {
    "operator": "Rome2Rio",
    "url_template": "https://www.rome2rio.com/map/{from_city}/{to_city}",
    "type": "aggregator",
}

UNIVERSAL_FLIGHT_SEARCH = {
    "operator": "Google Flights",
    "url_template": (
        "https://www.google.com/travel/flights?q=Flights+from+{from_city}+to+{to_city}"
    ),
    "type": "aggregator",
}

OMIO_SEARCH = {
    "operator": "Omio",
    "url_template": "https://www.omio.com/results/{from_city}/{to_city}",
    "type": "aggregator",
}

# ── Special city pairs ──────────────────────────────────────────────────────────
# Cities where the default distance heuristic under-recommends rail.

SPECIAL_CITY_PAIR_MODES: dict[frozenset, list[str]] = {
    frozenset({"Paris", "London"}): ["flight", "train"],          # Eurostar
    frozenset({"Amsterdam", "Brussels"}): ["train", "bus"],
    frozenset({"Amsterdam", "Paris"}): ["train", "bus"],
    frozenset({"Brussels", "London"}): ["train", "flight"],        # Eurostar
    frozenset({"Frankfurt", "Paris"}): ["train", "flight"],
    frozenset({"Zurich", "Paris"}): ["train", "flight"],
    frozenset({"Vienna", "Budapest"}): ["train", "bus"],
    frozenset({"Vienna", "Prague"}): ["train", "bus"],
    frozenset({"Prague", "Berlin"}): ["train", "bus"],
    frozenset({"Munich", "Vienna"}): ["train", "bus"],
    frozenset({"Ankara", "Tbilisi"}): ["flight", "bus"],           # Land crossing viable
    frozenset({"Istanbul", "Sofia"}): ["bus", "train", "flight"],
    frozenset({"Bangkok", "Singapore"}): ["flight", "train"],
    frozenset({"Tokyo", "Osaka"}): ["train"],                      # Shinkansen dominant
    frozenset({"Kyoto", "Tokyo"}): ["train"],
    frozenset({"Osaka", "Kyoto"}): ["train"],
}


def get_country_providers(country: str, mode: str) -> list[dict]:
    """Return official + aggregator providers for a (country, mode) pair."""
    registry = COUNTRY_TRANSPORT_REGISTRY.get(country, {})
    return registry.get(mode, [])


def get_special_pair_modes(city_a: str, city_b: str) -> Optional[list[str]]:
    """Return override candidate modes for a known special city pair, or None."""
    key = frozenset({city_a, city_b})
    return SPECIAL_CITY_PAIR_MODES.get(key)


def build_rome2rio_url(from_city: str, to_city: str) -> str:
    return UNIVERSAL_FALLBACK_AGGREGATOR["url_template"].format(
        from_city=from_city.replace(" ", "-"),
        to_city=to_city.replace(" ", "-"),
    )


def build_google_flights_url(from_city: str, to_city: str) -> str:
    return UNIVERSAL_FLIGHT_SEARCH["url_template"].format(
        from_city=from_city.replace(" ", "+"),
        to_city=to_city.replace(" ", "+"),
    )


def build_omio_url(from_city: str, to_city: str) -> str:
    return OMIO_SEARCH["url_template"].format(
        from_city=from_city.replace(" ", "-"),
        to_city=to_city.replace(" ", "-"),
    )
