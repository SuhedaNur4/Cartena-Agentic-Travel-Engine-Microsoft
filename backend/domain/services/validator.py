"""
Domain service: ItineraryValidator (Validation & Constraint Engine).

Pure domain logic — zero external I/O or infrastructure dependencies.
Evaluates generated Itinerary objects against hard and soft constraints.
Produces a ViolationReport that can either certify validity or generate
a targeted repair prompt for the LLM re-plan loop.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, field

from backend.domain.models.itinerary import ActivityBlock, Day, Itinerary
from backend.domain.models.resolution import ResolutionAction, ResolutionOption
from backend.domain.models.trip_request import BudgetLevel
from backend.domain.services.poi_processing import _haversine_km
from backend.domain.services.venue_grounding import MEALS, VenueGrounder

logger = logging.getLogger(__name__)

# ── Geographic Route Thresholds ──────────────────────────────────────────────
GEO_HARD_JUMP_MAX_KM = 50.0
GEO_SOFT_JUMP_MAX_KM = 25.0
GEO_BACKTRACK_RADIUS_KM = 3.0
GEO_BACKTRACK_JUMP_KM = 15.0


@dataclass
class ViolationReport:
    """Structured validation report separating hard violations from soft quality metrics."""

    is_valid: bool
    structural_hard: list[str] = field(default_factory=list)
    user_constraint_hard: list[str] = field(default_factory=list)
    poi_soft: list[str] = field(default_factory=list)
    quality_soft: list[str] = field(default_factory=list)
    hard_violations: list[str] = field(default_factory=list)
    soft_warnings: list[str] = field(default_factory=list)
    resolutions: list[ResolutionOption] = field(default_factory=list)
    constraint_score: float = 1.0
    quality_score: float = 1.0
    severity: str = "ERROR"

    @property
    def is_repairable(self) -> bool:
        """Only structural errors or explicit user constraint violations trigger repair."""
        return bool(self.structural_hard or self.user_constraint_hard)

    @property
    def target_days(self) -> list[int]:
        """Extracts which days need targeted repair based on specific violation tags."""
        days = set()
        for v in self.hard_violations:
            if "[CITY_MISMATCH Day" in v:
                match = re.search(r"\[CITY_MISMATCH Day (\d+)\]", v)
                if match:
                    days.add(int(match.group(1)))
            elif "[UNVERIFIED_VENUE Day" in v:
                match = re.search(r"\[UNVERIFIED_VENUE Day (\d+)\]", v)
                if match:
                    days.add(int(match.group(1)))
            elif "[GEOGRAPHIC_INEFFICIENCY Day" in v:
                match = re.search(r"\[GEOGRAPHIC_INEFFICIENCY Day (\d+)\]", v)
                if match:
                    days.add(int(match.group(1)))
            elif v.startswith("Day "):
                match = re.search(r"^Day (\d+):", v)
                if match:
                    days.add(int(match.group(1)))
            elif "[DURATION_MISMATCH]" in v:
                # Extract expected vs generated count to target the missing days.
                # e.g. "generated 5 days, but you MUST generate exactly 6 days"
                gen_match = re.search(r"generated (\d+) days.*exactly (\d+) days", v)
                if gen_match:
                    generated = int(gen_match.group(1))
                    expected = int(gen_match.group(2))
                    if generated < expected:
                        # Missing days: (generated+1) through expected
                        for d in range(generated + 1, expected + 1):
                            days.add(d)
        return sorted(list(days))

    def to_repair_prompt(self) -> str:
        """
        Formats hard violations into an actionable, precise instruction for the LLM repair loop.
        """
        if self.is_valid or not self.hard_violations:
            return ""

        violations_text = "\n".join(
            f"{idx}. {v}" for idx, v in enumerate(self.hard_violations, 1)
        )

        has_city_violation = any("[CITY_MISMATCH" in v for v in self.hard_violations)
        has_unverified_venue = any("[UNVERIFIED_VENUE" in v for v in self.hard_violations)
        has_geographic_inefficiency = any(
            "geographically dispersed" in v or "Severe backtracking" in v for v in self.hard_violations
        )
        has_empty_day = any(
            "Missing time-slot descriptions" in v or "[MISSING_DINING_RECOMMENDATION]" in v
            for v in self.hard_violations
        )
        has_duplicate = any("Duplicate" in v for v in self.hard_violations)
        has_duration_mismatch = any("[DURATION_MISMATCH]" in v for v in self.hard_violations)

        repair_instruction = "Please fix the following issues.\n"
        if has_city_violation:
            repair_instruction += (
                "City allocation issue detected.\n"
                "Please ensure all activities for a given day are physically located in the assigned city.\n"
            )
        if has_unverified_venue:
            repair_instruction += (
                "Unverified venue detected.\n"
                "Please replace the hallucinated venue with a real, verified candidate from the [VERIFIED VENUES (POIs)] context.\n"
            )
        if has_geographic_inefficiency:
            repair_instruction += (
                "Geographic inefficiency detected. Reorder activities to reduce unnecessary travel or replace distant activities with closer venues in the same area. Preserve valid activities where possible. Prefer venues from the verified list whenever available.\n"
            )
        if has_empty_day:
            repair_instruction += (
                "One or more days are missing required content (activities and/or dining recommendations).\n"
                "You MUST generate a COMPLETE day block for each affected day, including:\n"
                "  - morning, afternoon, and evening activity descriptions with specific place names\n"
                "  - breakfast, lunch, and dinner recommendations (each must be a real restaurant or cafe name, not just 'Restaurant' or 'Hotel')\n"
                "Do NOT return a partial day. Do NOT leave any field empty.\n"
            )
        if has_duplicate:
            repair_instruction += (
                "Duplicate venue/restaurant detected.\n"
                "Each activity location and each dining recommendation MUST be unique across all days.\n"
                "Do NOT use the same restaurant name (even with different capitalization) more than once.\n"
                "Replace any repeated venue with a different real establishment in the same city.\n"
            )
        if has_duration_mismatch:
            # Extract the expected count from violation text
            for v in self.hard_violations:
                m = re.search(r"exactly (\d+) days", v)
                if m:
                    expected = m.group(1)
                    repair_instruction += (
                        f"Duration mismatch: you MUST return exactly {expected} day blocks.\n"
                        "Output ONLY the missing days listed above. Do NOT re-output days that are already valid.\n"
                        "Keep each day block concise to fit within the token limit.\n"
                    )
                    break

        return (
            "The generated itinerary has some issues:\n"
            f"{violations_text}\n\n"
            f"{repair_instruction}"
            "Please return the complete day block for the requested days.\n"
        )


def _normalize_currencies(itinerary: Itinerary):
    """
    Cleans and standardizes cost estimates on activities and meal suggestions.
    Ensures estimates are formatted cleanly in USD without text mangling.
    """
    for day in itinerary.days:
        for activity in day.stops:
            cost = activity.cost_estimate
            if cost and cost.strip():
                c_lower = cost.lower().strip()
                if "free" in c_lower or c_lower in ("0", "$0", "0 usd", "0 eur", "0 try"):
                    activity.cost_estimate = "Free"
                else:
                    nums = re.findall(r"\d+(?:\.\d+)?", cost)
                    if nums:
                        if len(nums) == 1:
                            activity.cost_estimate = f"~${nums[0]}"
                        else:
                            activity.cost_estimate = f"~${nums[0]}-${nums[1]}"
                    else:
                        activity.cost_estimate = ""

        meals = day.meals
        for attr in ['breakfast', 'lunch', 'dinner']:
            meal_text = getattr(meals, attr)
            if meal_text and meal_text.strip():
                # Clean up currency artifacts like "(~5, USD ~10€)" or "5€" -> "$5"
                cleaned = re.sub(r'[\$€¥£]\s*([\d.,]+)', r'$\1', meal_text)
                cleaned = re.sub(r'([\d.,]+)\s*[\$€¥£]', r'$\1', cleaned)
                cleaned = re.sub(r'USD\s*~', r'~$', cleaned)
                setattr(meals, attr, cleaned)


def _normalize_venue_name(name: str) -> str:
    if not name:
        return ""
    # Remove accents
    name = "".join(c for c in unicodedata.normalize("NFD", name) if unicodedata.category(c) != "Mn")
    name = name.lower()
    # Remove punctuation
    name = re.sub(r'[^\w\s]', ' ', name)
    # Remove common stop words for venues
    stopwords = {"cafe", "café", "restaurant", "club", "bar", "park", "museum", "the", "a", "an", "at", "in"}
    words = [w for w in name.split() if w not in stopwords]
    return " ".join(words)


@dataclass
class _Findings:
    """What the checks report, by how it is acted on."""

    structural_hard: list[str] = field(default_factory=list)
    user_constraint_hard: list[str] = field(default_factory=list)
    poi_soft: list[str] = field(default_factory=list)
    quality_soft: list[str] = field(default_factory=list)


def _activities(day: Day) -> list[ActivityBlock]:
    return day.stops


def _descriptions(day: Day) -> str:
    return " ".join(act.description for act in _activities(day))


def _same_place(a: str, b: str) -> bool:
    """City names match when one contains the other ("Rome" and "Rome, Italy")."""
    a, b = a.lower(), b.lower()
    return a in b or b in a


def _distance_km(a: ActivityBlock, b: ActivityBlock) -> float:
    return _haversine_km(a.lat, a.lon, b.lat, b.lon)


def _lead_name(act: ActivityBlock) -> str:
    """Lowercase location, or the first part of the description when there is none."""
    if act.location:
        return act.location.strip().lower()
    parts = (act.description or "").split('—')
    if len(parts) >= 2 and ':' in parts[0] and '-' in parts[0]:
        return parts[1].split('(~')[0].strip().lower()
    return parts[0].strip().lower()


# ── Hard checks: each returns whether it passed ───────────────────────────────

_GROUND_TRANSPORT = ("train", "bus", "subway", "metro", "drive", "car")
_AIR_TRANSPORT = ("flight", "fly", "airport")


def _check_border_crossings(itinerary: Itinerary, found: _Findings) -> bool:
    """An international leg must not be described as a train, bus or car ride."""
    trip_context = itinerary.trip_request.trip_context
    legs = [leg for leg in (trip_context.travel_legs or []) if leg.is_international] if trip_context else []
    passed = True
    for day in itinerary.days:
        transport = " ".join(str(act.transport_suggestion) for act in _activities(day))
        text = f"{day.title} {_descriptions(day)} {transport}".lower()
        by_ground = any(t in text for t in _GROUND_TRANSPORT) and not any(t in text for t in _AIR_TRANSPORT)
        for leg in legs:
            if by_ground and leg.to_destination.lower() in text and leg.from_destination.lower() in text:
                found.user_constraint_hard.append(
                    f"Day {day.day_number}: Suggested domestic transport (train/bus/car) for an international border crossing between {leg.from_destination}, {leg.from_country} and {leg.to_destination}, {leg.to_country}."
                )
                passed = False
                break
    return passed


def _check_duration(itinerary: Itinerary, expected_days: int | None, found: _Findings) -> bool:
    if itinerary.is_complete(expected_days):
        return True
    target = expected_days if expected_days is not None else itinerary.duration_days
    found.structural_hard.append(
        f"[DURATION_MISMATCH] Duration mismatch: You generated {len(itinerary.days)} days, but you MUST generate exactly {target} days. Do not stop early or generate extra days."
    )
    return False


_LUXURY_WORDS = ("luxury", "fine dining", "expensive", "3-star michelin", "high-end")


def _check_budget(itinerary: Itinerary, constraints: dict, found: _Findings) -> bool:
    limit_jpy = constraints.get("daily_budget_limit") if constraints.get("currency") == "JPY" else None
    for day in itinerary.days:
        costs = " ".join(str(act.cost_estimate) for act in _activities(day))
        text = f"{_descriptions(day)} {costs}"

        if limit_jpy:
            amounts = re.findall(r"(\d{1,3}(?:,\d{3})+|\d{4,6})\s*(?:JPY|yen|Yen|¥)", text)
            if any(int(a.replace(",", "")) > limit_jpy for a in amounts):
                found.user_constraint_hard.append(
                    f"Day {day.day_number}: Suggested activity cost exceeds daily budget limit of {limit_jpy:,} JPY."
                )
                return False

        if itinerary.trip_request.budget == BudgetLevel.LOW and any(w in text.lower() for w in _LUXURY_WORDS):
            found.user_constraint_hard.append(
                f"Day {day.day_number}: Luxury/expensive dining or activity suggested for a budget-level trip."
            )
            return False
    return True


def _check_monday_closures(itinerary: Itinerary, found: _Findings) -> bool:
    """Applies only when the user's notes mention Monday closures."""
    notes = itinerary.trip_request.notes.lower()
    if "closed on monday" not in notes and "monday closure" not in notes:
        return True
    for day in itinerary.days:
        text = f"{day.title} {_descriptions(day)}".lower()
        if "monday" in day.title.lower() and any(k in text for k in ("museum", "gallery", "vatican")):
            found.user_constraint_hard.append(
                f"Day {day.day_number} ({day.title}): Scheduled a museum/gallery on a Monday despite closure notes."
            )
            return False
    return True


def _check_flow(itinerary: Itinerary, found: _Findings) -> bool:
    for day in itinerary.days:
        if not _descriptions(day).strip():
            found.structural_hard.append(
                f"Day {day.day_number}: Missing time-slot descriptions (entire day is empty)."
            )
            return False
        if day.morning.description.strip() == day.afternoon.description.strip():
            found.structural_hard.append(
                f"Day {day.day_number}: Morning and afternoon activities are identical."
            )
            return False
    return True


def _check_city_mapping(itinerary: Itinerary, constraints: dict, found: _Findings) -> None:
    """Every day, activity and meal belongs to the city that day is allocated to."""
    mapping = constraints.get("expected_day_mapping") or {}
    for day in itinerary.days:
        expected = mapping.get(day.day_number)
        mismatch = _find_city_mismatch(day, expected) if expected else None
        if mismatch:
            found.user_constraint_hard.append(f"[CITY_MISMATCH Day {day.day_number}] {mismatch}")
            return


def _find_city_mismatch(day: Day, expected: str) -> str | None:
    if day.city.strip() and not _same_place(day.city.strip(), expected):
        return f"Day city allocated to '{expected}' but generated as '{day.city}'."
    for act in _activities(day):
        if act.city and not _same_place(act.city, expected):
            return f"Activity '{act.description}' located in '{act.city}', expected '{expected}'."
    for meal in MEALS:
        city = getattr(day.meals, f"{meal}_city")
        if city and not _same_place(city, expected):
            return f"{meal.capitalize()} located in '{city}', expected '{expected}'."
    return None


def _check_dining_present(itinerary: Itinerary, found: _Findings) -> bool:
    passed = True
    for day in itinerary.days:
        missing = [m.capitalize() for m in MEALS if len(getattr(day.meals, m) or "") < 5]
        if missing:
            found.poi_soft.append(f"Day {day.day_number}: [MISSING_DINING_RECOMMENDATION] Missing dining recommendations for: {', '.join(missing)}.")
            passed = False
    return passed


_LONG_WALKS = ("long walk", "hike", "walk across the city", "hours of walking")


def _check_distances(itinerary: Itinerary, constraints: dict, found: _Findings) -> bool:
    """Needs the real coordinates, so it runs after the venues are grounded."""
    passed = True
    for day in itinerary.days:
        points = [p for p in _activities(day) if p.lat is not None and p.lon is not None]
        legs = [_distance_km(a, b) for a, b in zip(points, points[1:])]
        if sum(legs) > 150.0:
            found.user_constraint_hard.append(
                f"Day {day.day_number}: Activities are geographically dispersed ({sum(legs):.0f} km total transit). Route is highly inefficient or unrealistic."
            )
            passed = False
        elif len(points) == 3 and min(legs) > 20.0 and _distance_km(points[0], points[2]) < 5.0:
            found.user_constraint_hard.append(
                f"Day {day.day_number}: Severe backtracking detected. Morning and Evening are close, but Afternoon is very far."
            )
            passed = False

    # Only enforce walking distance when user has EXPLICITLY stated a low tolerance
    if constraints.get("walking_tolerance") == "low":
        for day in itinerary.days:
            if any(k in _descriptions(day).lower() for k in _LONG_WALKS):
                found.user_constraint_hard.append(
                    f"Day {day.day_number}: Suggests long walking/hiking despite low walking tolerance constraint."
                )
                return False
    return passed


# ── In-place clean-up: repairs the itinerary and reports it, never fails it ───

# Names containing one of these may repeat within a trip
_GENERIC_PLACES = (
    "city center", "old town", "hotel", "airport", "beach", "park",
    "local cafe", "local café", "local restaurant", "traditional restaurant",
    "traditional local breakfast", "seaside restaurant", "traditional tavern",
    "local bistro", "historic center", "marina", "public park", "promenade",
    "kaleiçi", "kaleici", "waterfall", "harbor", "bazaar", "market", "viewpoint",
)


def _is_duplicate(name: str, seen: set[str]) -> bool:
    if len(name) <= 3 or any(generic in name for generic in _GENERIC_PLACES):
        return False
    if name in seen:
        return True
    # Very conservative substring check (only if extremely similar length)
    return any(
        len(name) > 8 and len(s) > 8 and (name in s or s in name) and abs(len(name) - len(s)) <= 2
        for s in seen
    )


def _clear_repeats(
    itinerary: Itinerary, found: _Findings, planned_days: Collection[int] = ()
) -> set[tuple[int, str]]:
    """Clears repeated activities. Returns repeated meals, which the grounding step replaces."""
    seen_venues: set[str] = set()
    seen_dining: set[str] = set()
    repeated_meals: set[tuple[int, str]] = set()
    for day in itinerary.days:
        for act in _activities(day) if day.day_number not in planned_days else ():
            name = _lead_name(act)
            if _is_duplicate(name, seen_venues):
                act.location = ""
                found.poi_soft.append(
                    f"Day {day.day_number}: Duplicate activity/venue '{name}' sanitized to generic activity."
                )
            elif len(name) > 3:
                seen_venues.add(name)

        for meal in MEALS:
            name = re.split(r"[-—(]", getattr(day.meals, meal) or "", maxsplit=1)[0].strip().lower()
            name = name.replace("ai suggestion", "").strip()
            if _is_duplicate(name, seen_dining):
                repeated_meals.add((day.day_number, meal))
                found.poi_soft.append(f"Day {day.day_number}: Duplicate dining venue '{name}'.")
            elif len(name) > 3:
                seen_dining.add(name)
    return repeated_meals


def _clear_places_outside_city(itinerary: Itinerary, constraints: dict, found: _Findings) -> None:
    city_coords = constraints.get("city_coordinates") or {}
    for day in itinerary.days:
        city = day.city.lower()
        if not city:
            continue
        center = city_coords.get(city) or next(
            (coords for name, coords in city_coords.items() if name in city or city in name), None
        )
        if not center:
            continue
        for act in _activities(day):
            if act.lat is None or act.lon is None:
                continue
            distance = _haversine_km(act.lat, act.lon, *center)
            if distance > 50.0:
                name = act.location or act.description
                act.lat = None
                act.lon = None
                act.is_verified = False
                act.location = ""
                found.poi_soft.append(
                    f"Day {day.day_number}: [POI_OUTSIDE_EXPECTED_CITY] Activity '{name}' was {distance:.1f} km away from {city} center — sanitized coordinates."
                )


def _clear_places_of_other_cities(itinerary: Itinerary, constraints: dict, found: _Findings) -> None:
    """Compares names with the knowledge-base text of this city and of the whole trip."""
    segment_text = " ".join(constraints.get("segment_rag_chunks") or []).lower()
    global_text = " ".join(constraints.get("global_rag_chunks") or []).lower()
    if not segment_text or not global_text:
        return
    planned = constraints.get("planned_days") or ()
    for day in itinerary.days:
        if day.day_number in planned:
            continue  # chosen from this city's verified venues
        for act in _activities(day):
            name = _lead_name(act)
            if len(name) <= 3:
                continue
            if name not in global_text:
                found.poi_soft.append(
                    f"Day {day.day_number}: '{name}' was not found in the verified knowledge base (Possible hallucination)."
                )
            elif name not in segment_text:
                act.location = ""
                found.poi_soft.append(
                    f"Day {day.day_number}: [CROSS_CITY_CONTAMINATION] '{name}' belongs to a different city in your itinerary — sanitized to generic activity."
                )


# ── Soft quality ──────────────────────────────────────────────────────────────


def _note_long_routes(itinerary: Itinerary, found: _Findings) -> None:
    for day in itinerary.days:
        stops = [a for a in _activities(day) if a.is_verified and a.lat is not None and a.lon is not None]
        legs = [_distance_km(a, b) for a, b in zip(stops, stops[1:])]
        for start, end, distance in zip(stops, stops[1:], legs):
            if distance > GEO_SOFT_JUMP_MAX_KM:
                found.quality_soft.append(
                    f"Day {day.day_number}: Distance jump of {distance:.1f} km from '{start.location}' to '{end.location}'."
                )
        if (
            len(stops) == 3
            and _distance_km(stops[0], stops[2]) <= GEO_BACKTRACK_RADIUS_KM
            and max(legs) > GEO_BACKTRACK_JUMP_KM
        ):
            route = " to ".join(f"'{stop.location}'" for stop in stops)
            found.quality_soft.append(f"Day {day.day_number}: Backtracking note from {route}.")


def _score_quality(itinerary: Itinerary, found: _Findings) -> float:
    """Share of the four soft quality checks that pass."""
    days = itinerary.days
    text = " ".join(f"{d.title} {_descriptions(d)}" for d in days).lower()
    titles = [d.title.strip().lower() for d in days if d.title.strip()]
    interests = [i.value for i in itinerary.trip_request.interests]
    checks = [
        (
            any(i in text or any(kw in text for kw in _get_keywords_for_interest(i)) for i in interests),
            "Preference match warning: Generated activities do not strongly reflect user's selected interests.",
        ),
        (
            all(getattr(d.meals, meal) for d in days for meal in MEALS),
            "Meal suggestions warning: Some days are missing specific breakfast, lunch, or dinner suggestions.",
        ),
        (
            all(d.tips for d in days),
            "Tips warning: Missing practical insider tips on some days.",
        ),
        (
            len(titles) == len(set(titles)),
            "Diversity warning: Repetitive daily titles or themes detected across days.",
        ),
    ]
    found.quality_soft.extend(warning for passed, warning in checks if not passed)
    return sum(passed for passed, _ in checks) / len(checks)


_COMMON_WORDS = {"the", "and", "for", "with", "from", "that", "this", "are", "you", "your", "have"}


def _note_repeated_words(itinerary: Itinerary, found: _Findings) -> None:
    seen: set[str] = set()
    repeated: list[str] = []
    for day in itinerary.days:
        tokens = {
            t.strip(",.:;") for t in _descriptions(day).lower().split() if len(t) > 4 and t not in _COMMON_WORDS
        }
        repeated.extend(t for t in tokens if t in seen and t not in repeated)
        seen |= tokens
    if repeated:
        found.quality_soft.append(
            "Cross-day repetition warning: The following activity references appear on multiple days: "
            + ", ".join(repeated[:5])
            + "."
        )


def _build_resolutions(itinerary: Itinerary, over_budget: bool) -> list[ResolutionOption]:
    """Choices offered to the user when the plan breaks a hard rule."""
    options = [
        ResolutionOption(
            id="relax_constraints",
            label="Kısıtlamaları esnet (Aktiviteleri daha ucuz/uygun seç)",
            action=ResolutionAction(type="append_reason", value="Kısıtlamaları esnet"),
        ),
        ResolutionOption(
            id="retry",
            label="Tekrar Dene",
            action=ResolutionAction(type="retry", value="retry"),
        ),
    ]
    if over_budget and itinerary.trip_request.budget.value != "high":
        options.insert(0, ResolutionOption(
            id="increase_budget",
            label="Günlük bütçeyi bir üst seviyeye çıkar",
            action=ResolutionAction(type="update_budget", value="high"),
        ))
    return options


# Five of these only clean up in place, so they always count as passed
_TOTAL_HARD_CHECKS = 12


class ItineraryValidator:
    """
    Evaluates an Itinerary against user requests and explicit evaluation constraints.
    """

    @classmethod
    def validate(
        cls,
        itinerary: Itinerary,
        constraints: dict | None = None,
    ) -> ViolationReport:
        """
        Cleans the itinerary up in place, runs every check and reports what was found.
        The order matters: later steps rely on what the earlier ones cleared or grounded.
        """
        constraints = constraints or {}
        found = _Findings()

        _normalize_currencies(itinerary)
        passed = [
            _check_border_crossings(itinerary, found),
            _check_duration(itinerary, constraints.get("expected_days"), found),
            _check_budget(itinerary, constraints, found),
            _check_monday_closures(itinerary, found),
            _check_flow(itinerary, found),
        ]
        _check_city_mapping(itinerary, constraints, found)
        repeated_meals = _clear_repeats(itinerary, found, constraints.get("planned_days") or ())
        _clear_places_outside_city(itinerary, constraints, found)
        passed.append(_check_dining_present(itinerary, found))
        _clear_places_of_other_cities(itinerary, constraints, found)
        found.poi_soft += VenueGrounder(
            itinerary,
            constraints.get("poi_registry"),
            repeated_meals,
            constraints.get("venues_on_other_days") or (),
            constraints.get("venues_of_replaced_day") or (),
            constraints.get("planned_days") or (),
        ).ground()
        passed.append(_check_distances(itinerary, constraints, found))
        _note_long_routes(itinerary, found)
        quality_score = _score_quality(itinerary, found)
        _note_repeated_words(itinerary, found)

        hard_violations = found.structural_hard + found.user_constraint_hard
        over_budget = any("budget" in v.lower() for v in hard_violations)
        if hard_violations:
            logger.error("VALIDATION FAILED. Hard Violations: %s", hard_violations)
            logger.error(
                "=== RAW LLM RESPONSE ===\n%s\n======================",
                itinerary.raw_response,
            )

        return ViolationReport(
            is_valid=not hard_violations,
            structural_hard=found.structural_hard,
            user_constraint_hard=found.user_constraint_hard,
            poi_soft=found.poi_soft,
            quality_soft=found.quality_soft,
            hard_violations=hard_violations,
            soft_warnings=found.poi_soft + found.quality_soft,
            resolutions=_build_resolutions(itinerary, over_budget) if hard_violations else [],
            constraint_score=round(1 - passed.count(False) / _TOTAL_HARD_CHECKS, 2),
            quality_score=round(quality_score, 2),
            severity="CRITICAL" if over_budget else "ERROR",  # CRITICAL asks the user
        )


def _get_keywords_for_interest(interest: str) -> list[str]:
    mapping = {
        "culture": [
            "museum",
            "temple",
            "shrine",
            "history",
            "art",
            "gallery",
            "heritage",
            "palace",
        ],
        "food": [
            "restaurant",
            "sushi",
            "bistro",
            "tasting",
            "ramen",
            "market",
            "cafe",
            "dining",
            "food",
        ],
        "entertainment": [
            "anime",
            "manga",
            "gaming",
            "akihabara",
            "tech",
            "shibuya",
            "nakano",
            "show",
            "theater",
        ],
        "shopping": [
            "mall",
            "boutique",
            "market",
            "street",
            "shopping",
            "store",
            "ginza",
            "harajuku",
        ],
        "nature": [
            "garden",
            "park",
            "bamboo",
            "river",
            "mountain",
            "scenic",
            "view",
            "walk",
        ],
    }
    return mapping.get(interest.lower(), [interest.lower()])
