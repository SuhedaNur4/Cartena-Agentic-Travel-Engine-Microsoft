"""
Domain service: ItineraryValidator (Validation & Constraint Engine).

Pure domain logic — zero external I/O or infrastructure dependencies.
Evaluates generated Itinerary objects against hard and soft constraints.
Produces a ViolationReport that can either certify validity or generate
a targeted repair prompt for the LLM re-plan loop.
"""

from __future__ import annotations

import re
import math
from dataclasses import dataclass, field
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock
from backend.domain.models.trip_request import BudgetLevel
from backend.domain.models.resolution import ResolutionOption


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great circle distance in kilometers between two points."""
    R = 6371.0
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )
    c = 2 * math.asin(math.sqrt(a))
    return R * c


@dataclass
class ViolationReport:
    """Structured validation report separating hard violations from soft quality metrics."""

    is_valid: bool
    hard_violations: list[str] = field(default_factory=list)
    soft_warnings: list[str] = field(default_factory=list)
    resolutions: list[ResolutionOption] = field(default_factory=list)
    constraint_score: float = 1.0
    quality_score: float = 1.0
    severity: str = "ERROR"

    @property
    def target_days(self) -> list[int]:
        """Extracts which days need targeted repair based on specific violation tags."""
        days = set()
        for v in self.hard_violations:
            if "[CITY_MISMATCH Day" in v:
                import re

                match = re.search(r"\[CITY_MISMATCH Day (\d+)\]", v)
                if match:
                    days.add(int(match.group(1)))
            elif "[DURATION_MISMATCH]" in v:
                # If duration mismatch, we usually need to regenerate the missing days.
                # However, since we don't know exactly which days are missing here,
                # we return an empty list or rely on the caller to calculate it.
                pass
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

        repair_instruction = "Please fix the following issues.\n"
        if has_city_violation:
            repair_instruction += (
                "City allocation issue detected.\n"
                "Please ensure all activities for a given day are physically located in the assigned city.\n"
            )

        return (
            "The generated itinerary has some issues:\n"
            f"{violations_text}\n\n"
            f"{repair_instruction}"
            "Please return the complete day block for the requested days.\n"
        )


_COUNTRY_CURRENCY = {
    "Germany": "EUR",
    "France": "EUR",
    "Italy": "EUR",
    "Spain": "EUR",
    "Netherlands": "EUR",
    "Austria": "EUR",
    "Greece": "EUR",
    "Portugal": "EUR",
    "Czech Republic": "CZK",
    "Serbia": "RSD",
    "Japan": "JPY",
    "Turkey": "TRY",
    "United Kingdom": "GBP",
    "United States": "USD",
    "Switzerland": "CHF",
    "Poland": "PLN",
    "Hungary": "HUF",
    "Croatia": "EUR",
    "Thailand": "THB",
    "Vietnam": "VND",
    "India": "INR",
    "China": "CNY",
}

def _resolve_country_for_city(city: str, tc) -> str:
    if not tc or not tc.travel_legs:
        return "Unknown"
    
    city_lower = city.lower().strip()
    for leg in tc.travel_legs:
        if leg.from_destination.lower().strip() == city_lower:
            return leg.from_country
        if leg.to_destination.lower().strip() == city_lower:
            return leg.to_country
    return "Unknown"

def _normalize_currencies(itinerary: Itinerary):
    """
    Passively normalizes cost estimates by stripping hallucinated LLM currency symbols ($, €, ¥)
    and appending the authoritative country currency.
    """
    for day in itinerary.days:
        country = _resolve_country_for_city(day.city or itinerary.destination, itinerary.trip_request.trip_context)
        currency_code = _COUNTRY_CURRENCY.get(country, "USD")  # fallback to USD
        
        for activity in [day.morning, day.afternoon, day.evening]:
            cost = activity.cost_estimate
            if cost and cost.strip():
                # Extract numbers
                import re
                nums = re.sub(r'[^\d.,]', '', cost)
                if nums:
                    activity.cost_estimate = f"{nums} {currency_code}"
                    
        meals = day.meals
        for attr in ['breakfast', 'lunch', 'dinner']:
            meal_text = getattr(meals, attr)
            if meal_text and meal_text.strip():
                # Find something like "~$20" or "~20"
                import re
                def replacer(match):
                    return f"{match.group(1)} {currency_code}"
                
                # Replaces symbols followed by numbers, e.g. "$20" -> "20 RSD"
                new_text = re.sub(r'[\$€¥£]\s*([\d.,]+)', replacer, meal_text)
                
                # Check for bare numbers if they are clearly prices? Too risky. 
                # Just stripping the prefix symbols works for most LLM output.
                setattr(meals, attr, new_text)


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
        Executes all validation checks and returns a complete ViolationReport.
        """
        _normalize_currencies(itinerary)
        
        constraints = constraints or {}
        hard_violations: list[str] = []
        soft_warnings: list[str] = []

        total_hard_checks = 9  # Increased for new Grounding & Duplicate checks
        passed_hard_checks = 0

        # ── 0. Trip Context & Geographical Routing Check (Hard) ───────────────
        tc = itinerary.trip_request.trip_context
        trip_context_passed = True

        if tc:
            # Check 1: Arrival airport must match first destination country
            if tc.travel_legs:
                first_leg = tc.travel_legs[0]
                # If LLM suggests a train but it's an international flight context
                for leg in tc.travel_legs:
                    if leg.is_international and leg.transport_mode not in [
                        "flight",
                        "ferry",
                    ]:
                        # If LLM suggests a domestic transport for international leg

                        # We must check the generated itinerary text to see if it violates this!
                        # Since the LLM text is what we are validating.
                        pass

            # Actually, we should check if the itinerary text suggests train for an international leg.
            for day in itinerary.days:
                day_text = f"{day.title} {day.morning.description} {day.afternoon.description} {day.evening.description} {day.morning.transport_suggestion} {day.afternoon.transport_suggestion} {day.evening.transport_suggestion}".lower()

                if tc.travel_legs:
                    for leg in tc.travel_legs:
                        # If leg is international, ensure LLM didn't suggest a train/bus between them.
                        if leg.is_international:
                            # Look for transitions mentioning the from/to cities and train
                            if (
                                leg.to_destination.lower() in day_text
                                and leg.from_destination.lower() in day_text
                            ):
                                if any(
                                    t in day_text
                                    for t in [
                                        "train",
                                        "bus",
                                        "subway",
                                        "metro",
                                        "drive",
                                        "car",
                                    ]
                                ):
                                    if (
                                        "flight" not in day_text
                                        and "fly" not in day_text
                                        and "airport" not in day_text
                                    ):
                                        hard_violations.append(
                                            f"Day {day.day_number}: Suggested domestic transport (train/bus/car) for an international border crossing between {leg.from_destination}, {leg.from_country} and {leg.to_destination}, {leg.to_country}."
                                        )
                                        trip_context_passed = False
                                        break

        if trip_context_passed:
            passed_hard_checks += 1

        # ── 1. Duration & Structure Check (Hard) ─────────────────────────────
        expected_days = constraints.get("expected_days")
        target = expected_days if expected_days is not None else itinerary.duration_days
        
        if not itinerary.is_complete(expected_days):
            hard_violations.append(
                f"[DURATION_MISMATCH] Duration mismatch: You generated {len(itinerary.days)} days, but you MUST generate exactly {target} days. Do not stop early or generate extra days."
            )
        else:
            passed_hard_checks += 1

        # ── 2. Budget Adherence Check (Hard) ─────────────────────────────────
        budget_passed = True
        daily_limit_jpy = (
            constraints.get("daily_budget_limit")
            if constraints.get("currency") == "JPY"
            else None
        )
        daily_limit_eur = (
            constraints.get("daily_budget_limit")
            if constraints.get("currency") == "EUR"
            else None
        )

        for day in itinerary.days:
            # Check if text explicitly mentions costs exceeding limits
            day_text = f"{day.morning.description} {day.afternoon.description} {day.evening.description} {day.morning.cost_estimate} {day.afternoon.cost_estimate} {day.evening.cost_estimate}"

            # Simple numeric regex check for JPY amounts exceeding limit
            if daily_limit_jpy:
                amounts = [
                    int(re.sub(r"[^\d]", "", m))
                    for m in re.findall(
                        r"(\d{1,3}(?:,\d{3})+|\d{4,6})\s*(?:JPY|yen|Yen|¥)", day_text
                    )
                ]
                if any(a > daily_limit_jpy for a in amounts):
                    hard_violations.append(
                        f"Day {day.day_number}: Suggested activity cost exceeds daily budget limit of {daily_limit_jpy:,} JPY."
                    )
                    budget_passed = False
                    break

            # Check for luxury mentions when budget is LOW/BUDGET
            if itinerary.trip_request.budget == BudgetLevel.LOW:
                if any(
                    w in day_text.lower()
                    for w in [
                        "luxury",
                        "fine dining",
                        "expensive",
                        "3-star michelin",
                        "high-end",
                    ]
                ):
                    hard_violations.append(
                        f"Day {day.day_number}: Luxury/expensive dining or activity suggested for a budget-level trip."
                    )
                    budget_passed = False
                    break

        if budget_passed:
            passed_hard_checks += 1

        # ── 3. Opening Hours & Date Constraints Check (Hard) ─────────────────
        hours_passed = True
        notes_lower = itinerary.trip_request.notes.lower()

        # Check Monday closures or early closing constraints
        for day in itinerary.days:
            day_full_text = f"{day.title} {day.morning.description} {day.afternoon.description} {day.evening.description}".lower()

            # Rule: If user notes mention Monday closure (e.g. Vatican/Museums), check if scheduled
            if "closed on monday" in notes_lower or "monday closure" in notes_lower:
                if "monday" in day.title.lower() and any(
                    k in day_full_text
                    for k in ["museum", "gallery", "vatican", "national museum"]
                ):
                    hard_violations.append(
                        f"Day {day.day_number} ({day.title}): Scheduled a museum/gallery on a Monday despite closure notes."
                    )
                    hours_passed = False
                    break

            # Rule: If temple closing early at 17:00 (Kyoto rule), evening must not be temple visit
            if (
                "kyoto" in itinerary.destination.lower()
                or "close early" in notes_lower
                or "17:00" in notes_lower
            ):
                if any(
                    k in day.evening.description.lower()
                    for k in [
                        "temple",
                        "shrine",
                        "kinkaku-ji",
                        "kiyomizu-dera",
                        "fushimi inari",
                    ]
                ):
                    # Note: Fushimi Inari is open 24/7, but standard temples close at 17:00
                    if not any(
                        open_late in day.evening.description.lower()
                        for open_late in ["fushimi inari", "gion", "pontocho"]
                    ):
                        soft_warnings.append(
                            f"Day {day.day_number}: Evening activity suggests visiting a temple/shrine after typical 17:00 closing time."
                        )
                        break

        if hours_passed:
            passed_hard_checks += 1

        # ── 4. Time Overlap & Flow Check (Hard) ──────────────────────────────
        flow_passed = True
        for day in itinerary.days:
            if (
                not day.morning.description.strip()
                and not day.afternoon.description.strip()
                and not day.evening.description.strip()
            ):
                hard_violations.append(
                    f"Day {day.day_number}: Missing time-slot descriptions (entire day is empty)."
                )
                flow_passed = False
                break

            # Check repetition within the same day
            if day.morning.description.strip() == day.afternoon.description.strip():
                hard_violations.append(
                    f"Day {day.day_number}: Morning and afternoon activities are identical."
                )
                flow_passed = False
                break

        if flow_passed:
            passed_hard_checks += 1

        # ── 5. Distance & Geographic Grouping Check (Hard) ───────────────────
        distance_passed = True
        walking_tol = constraints.get("walking_tolerance", "unspecified")
        group_required = constraints.get("group_nearby_required", False)

        for day in itinerary.days:
            points = [
                p
                for p in (day.morning, day.afternoon, day.evening)
                if p.lat is not None and p.lon is not None
            ]
            if len(points) >= 2:
                # Calculate total distance
                total_dist = sum(
                    _haversine(
                        points[i].lat,
                        points[i].lon,
                        points[i + 1].lat,
                        points[i + 1].lon,
                    )
                    for i in range(len(points) - 1)
                )

                # Extremely rough heuristic: more than 150km in a single day of local activities is a hallucinated route or extreme inter-city backtracking
                if total_dist > 150.0:
                    hard_violations.append(
                        f"Day {day.day_number}: Activities are geographically dispersed ({total_dist:.0f} km total transit). Route is highly inefficient or unrealistic."
                    )
                    distance_passed = False
                    break

                # Check for backtracking if 3 points exist (A -> B -> C)
                if len(points) == 3:
                    dist_AB = _haversine(
                        points[0].lat, points[0].lon, points[1].lat, points[1].lon
                    )
                    dist_BC = _haversine(
                        points[1].lat, points[1].lon, points[2].lat, points[2].lon
                    )
                    dist_AC = _haversine(
                        points[0].lat, points[0].lon, points[2].lat, points[2].lon
                    )

                    # Triangle inequality: if AB + BC is much greater than AC, we're zig-zagging.
                    # Specifically, if AC is very short (< 5km) but AB and BC are long (> 20km).
                    if dist_AC < 5.0 and dist_AB > 20.0 and dist_BC > 20.0:
                        hard_violations.append(
                            f"Day {day.day_number}: Severe backtracking detected. Morning and Evening are close, but Afternoon is very far."
                        )
                        distance_passed = False
                        break

        # Only enforce walking distance when user has EXPLICITLY stated a low tolerance
        if walking_tol == "low":
            for day in itinerary.days:
                day_text = f"{day.morning.description} {day.afternoon.description} {day.evening.description}".lower()
                if any(
                    k in day_text
                    for k in [
                        "long walk",
                        "hike",
                        "walk across the city",
                        "hours of walking",
                    ]
                ):
                    hard_violations.append(
                        f"Day {day.day_number}: Suggests long walking/hiking despite low walking tolerance constraint."
                    )
                    distance_passed = False
                    break

        if distance_passed:
            passed_hard_checks += 1

        # ── 6. Expected City Mapping Check (Hard) ────────────────────────────
        mapping_passed = True
        expected_mapping = constraints.get("expected_day_mapping")
        if expected_mapping:
            for day in itinerary.days:
                expected_city = expected_mapping.get(day.day_number)
                if expected_city:
                    expected_lower = expected_city.lower()

                    # 6.1 Check day.city
                    parsed_city = day.city.strip().lower()
                    if (
                        parsed_city
                        and expected_lower not in parsed_city
                        and parsed_city not in expected_lower
                    ):
                        hard_violations.append(
                            f"[CITY_MISMATCH Day {day.day_number}] Day city allocated to '{expected_city}' but generated as '{day.city}'."
                        )
                        mapping_passed = False
                        break

                    # 6.2 Check activity cities
                    activity_mismatch = False
                    for act in [day.morning, day.afternoon, day.evening]:
                        if (
                            act.city
                            and expected_lower not in act.city.lower()
                            and act.city.lower() not in expected_lower
                        ):
                            hard_violations.append(
                                f"[CITY_MISMATCH Day {day.day_number}] Activity '{act.description}' located in '{act.city}', expected '{expected_city}'."
                            )
                            mapping_passed = False
                            activity_mismatch = True
                            break
                    if activity_mismatch:
                        break

                    # 6.3 Check dining cities
                    dining_mismatch = False
                    meals = day.meals
                    for meal_city, meal_name in [
                        (meals.breakfast_city, "Breakfast"),
                        (meals.lunch_city, "Lunch"),
                        (meals.dinner_city, "Dinner"),
                    ]:
                        if (
                            meal_city
                            and expected_lower not in meal_city.lower()
                            and meal_city.lower() not in expected_lower
                        ):
                            hard_violations.append(
                                f"[CITY_MISMATCH Day {day.day_number}] {meal_name} located in '{meal_city}', expected '{expected_city}'."
                            )
                            mapping_passed = False
                            dining_mismatch = True
                            break
                    if dining_mismatch:
                        break

        # ── 7. Duplicate Activity & Dining Check (Hard) ───────────────────────────
        duplicate_passed = True
        seen_venues = set()
        for day in itinerary.days:
            # Check activities
            for act in [day.morning, day.afternoon, day.evening]:
                name = ""
                if act.location:
                    name = act.location.strip().lower()
                elif act.description:
                    parts = act.description.split('—')
                    if len(parts) >= 2 and ':' in parts[0] and '-' in parts[0]:
                        # Skip the time part, take the venue part
                        name = parts[1].split('(~')[0].strip().lower()
                    else:
                        name = parts[0].strip().lower()
                        
                if name and len(name) > 3 and name not in {"city center", "old town", "hotel", "airport"}:
                    if name in seen_venues:
                        hard_violations.append(f"Day {day.day_number}: Duplicate activity/venue detected: '{name}'. Do not repeat venues.")
                        duplicate_passed = False
                        break
                    seen_venues.add(name)
            if not duplicate_passed:
                break
                
            # Check dining
            meals = day.meals
            for meal_venue in [meals.breakfast, meals.lunch, meals.dinner]:
                if not meal_venue: continue
                # Extract venue name before dash if present (e.g. "Café Kleist - Breakfast sandwich")
                venue = meal_venue.split('-')[0].split('—')[0].strip().lower()
                if venue and len(venue) > 3:
                    # Strip AI Suggestion if model included it
                    venue = venue.replace("ai suggestion", "").strip()
                    if venue in seen_venues:
                        hard_violations.append(f"Day {day.day_number}: Duplicate dining venue detected: '{venue}'. Do not repeat restaurants.")
                        duplicate_passed = False
                        break
                    seen_venues.add(venue)
            if not duplicate_passed:
                break

        if duplicate_passed:
            passed_hard_checks += 1

        # ── 8. POI Grounding & Cross-City Contamination (Hard/Soft) ───────────────
        grounding_passed = True
        global_rag = constraints.get("global_rag_chunks", [])
        segment_rag = constraints.get("segment_rag_chunks", [])
        
        if segment_rag and global_rag:
            segment_rag_text = " ".join(segment_rag).lower()
            global_rag_text = " ".join(global_rag).lower()
            
            for day in itinerary.days:
                for act in [day.morning, day.afternoon, day.evening]:
                    name = act.location.strip().lower() if act.location else act.description.split('—')[0].strip().lower()
                    if name and len(name) > 3:
                        in_segment = name in segment_rag_text
                        in_global = name in global_rag_text
                        
                        if in_global and not in_segment:
                            # Cross-city contamination! It's in the KB but for another city.
                            hard_violations.append(
                                f"Day {day.day_number}: [CROSS_CITY_CONTAMINATION] '{name}' belongs to a different city in your itinerary! Do not include it in {day.city}."
                            )
                            grounding_passed = False
                        elif not in_global:
                            # Not in KB at all. Soft warning.
                            soft_warnings.append(
                                f"Day {day.day_number}: '{name}' was not found in the verified knowledge base (Possible hallucination)."
                            )
        
        if grounding_passed:
            passed_hard_checks += 1

        # ── Calculate Hard Constraint Score ──────────────────────────────────
        constraint_score = max(0.0, passed_hard_checks / total_hard_checks)
        is_valid = len(hard_violations) == 0

        if not is_valid:
            import logging

            logger = logging.getLogger(__name__)
            logger.error("VALIDATION FAILED. Hard Violations: %s", hard_violations)
            logger.error(
                "=== RAW LLM RESPONSE ===\n%s\n======================",
                itinerary.raw_response,
            )

        # ── 6. Soft Quality Metrics & Scoring (Soft) ─────────────────────────
        total_soft_checks = 4
        passed_soft_checks = 0

        # Quality 1: Preference Match
        interests = [i.value for i in itinerary.trip_request.interests]
        all_text_lower = " ".join(
            f"{d.title} {d.morning.description} {d.afternoon.description} {d.evening.description}"
            for d in itinerary.days
        ).lower()

        pref_matched = any(
            interest in all_text_lower
            or any(kw in all_text_lower for kw in _get_keywords_for_interest(interest))
            for interest in interests
        )
        if pref_matched:
            passed_soft_checks += 1
        else:
            soft_warnings.append(
                "Preference match warning: Generated activities do not strongly reflect user's selected interests."
            )

        # Quality 2: Meal Suggestions Presence
        meals_complete = all(
            d.meals.breakfast and d.meals.lunch and d.meals.dinner
            for d in itinerary.days
        )
        if meals_complete:
            passed_soft_checks += 1
        else:
            soft_warnings.append(
                "Meal suggestions warning: Some days are missing specific breakfast, lunch, or dinner suggestions."
            )

        # Quality 3: Actionable Tips
        tips_present = all(len(d.tips) >= 1 for d in itinerary.days)
        if tips_present:
            passed_soft_checks += 1
        else:
            soft_warnings.append(
                "Tips warning: Missing practical insider tips on some days."
            )

        # Quality 4: Absence of Cross-Day POI Repetition (soft warning)
        # Hard violations are NOT raised for repetition — some repeat visits are legitimate
        # (e.g., transiting through the same station). Only flag identical day titles.
        titles = [d.title.strip().lower() for d in itinerary.days if d.title.strip()]
        if len(titles) == len(set(titles)):
            passed_soft_checks += 1
        else:
            soft_warnings.append(
                "Diversity warning: Repetitive daily titles or themes detected across days."
            )

        # Cross-day POI name repetition: soft warning only
        all_day_descriptions = []
        for d in itinerary.days:
            day_blob = (
                f"{d.morning.description} {d.afternoon.description} {d.evening.description}"
            ).lower()
            all_day_descriptions.append(day_blob)

        # Build a set of significant location tokens (3+ chars, not stop-words)
        _STOP = {
            "the",
            "and",
            "for",
            "with",
            "from",
            "that",
            "this",
            "are",
            "you",
            "your",
            "have",
        }
        seen_pois: dict[str, int] = {}  # poi_token -> first day number
        repeated: list[str] = []
        for day_idx, blob in enumerate(all_day_descriptions, start=1):
            tokens = set(
                t.strip(",.:;") for t in blob.split() if len(t) > 4 and t not in _STOP
            )
            for token in tokens:
                if token in seen_pois and seen_pois[token] != day_idx:
                    if token not in repeated:
                        repeated.append(token)
                else:
                    seen_pois.setdefault(token, day_idx)
        if repeated:
            soft_warnings.append(
                f"Cross-day repetition warning: The following activity references appear on multiple days: "
                + ", ".join(repeated[:5])
                + "."
            )

        quality_score = max(0.0, passed_soft_checks / total_soft_checks)

        # ── 7. Generate HITL Resolutions for Hard Violations ────────────────
        resolutions = []
        severity = "ERROR"
        if not is_valid:
            from backend.domain.models.resolution import (
                ResolutionOption,
                ResolutionAction,
            )

            # Check if budget was a problem
            budget_failed = any("budget" in v.lower() for v in hard_violations)
            if budget_failed:
                severity = "CRITICAL"  # Trigger HITL
                if itinerary.trip_request.budget.value != "high":
                    resolutions.append(
                        ResolutionOption(
                            id="increase_budget",
                            label="Günlük bütçeyi bir üst seviyeye çıkar",
                            action=ResolutionAction(type="update_budget", value="high"),
                        )
                    )

            # Generic resolutions (always added on failure as fallback logic if user wants to override)
            resolutions.append(
                ResolutionOption(
                    id="relax_constraints",
                    label="Kısıtlamaları esnet (Aktiviteleri daha ucuz/uygun seç)",
                    action=ResolutionAction(
                        type="append_reason", value="Kısıtlamaları esnet"
                    ),
                )
            )
            resolutions.append(
                ResolutionOption(
                    id="retry",
                    label="Tekrar Dene",
                    action=ResolutionAction(type="retry", value="retry"),
                )
            )

        return ViolationReport(
            is_valid=is_valid,
            hard_violations=hard_violations,
            soft_warnings=soft_warnings,
            resolutions=resolutions,
            constraint_score=round(constraint_score, 2),
            quality_score=round(quality_score, 2),
            severity=severity,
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
