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

# ── Geographic Route Thresholds ──────────────────────────────────────────────
GEO_HARD_JUMP_MAX_KM = 50.0
GEO_SOFT_JUMP_MAX_KM = 25.0
GEO_BACKTRACK_RADIUS_KM = 3.0
GEO_BACKTRACK_JUMP_KM = 15.0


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
        import re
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
        has_geographic_inefficiency = any("[GEOGRAPHIC_INEFFICIENCY" in v for v in self.hard_violations)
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
            import re as _re
            for v in self.hard_violations:
                m = _re.search(r"exactly (\d+) days", v)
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
def _normalize_currencies(itinerary: Itinerary):
    """
    Cleans and standardizes cost estimates on activities and meal suggestions.
    Ensures estimates are formatted cleanly in USD without text mangling.
    """
    for day in itinerary.days:
        for activity in [day.morning, day.afternoon, day.evening]:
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
    import unicodedata
    import re
    # Remove accents
    name = "".join(c for c in unicodedata.normalize("NFD", name) if unicodedata.category(c) != "Mn")
    name = name.lower()
    # Remove punctuation
    name = re.sub(r'[^\w\s]', ' ', name)
    # Remove common stop words for venues
    stopwords = {"cafe", "café", "restaurant", "club", "bar", "park", "museum", "the", "a", "an", "at", "in"}
    words = [w for w in name.split() if w not in stopwords]
    return " ".join(words)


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
        structural_hard: list[str] = []
        user_constraint_hard: list[str] = []
        poi_soft: list[str] = []
        quality_soft: list[str] = []

        total_hard_checks = 12
        passed_hard_checks = 0

        # ── 0. Trip Context & Geographical Routing Check (Hard) ───────────────
        tc = itinerary.trip_request.trip_context
        trip_context_passed = True

        if tc:
            # Check 1: Arrival airport must match first destination country
            if tc.travel_legs:
                first_leg = tc.travel_legs[0]
                for leg in tc.travel_legs:
                    if leg.is_international and leg.transport_mode not in [
                        "flight",
                        "ferry",
                    ]:
                        pass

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
                                        user_constraint_hard.append(
                                            f"Day {day.day_number}: Suggested domestic transport (train/bus/car) for an international border crossing between {leg.from_destination}, {leg.from_country} and {leg.to_destination}, {leg.to_country}."
                                        )
                                        trip_context_passed = False
                                        break

        if trip_context_passed:
            passed_hard_checks += 1

        # ── 1. Duration & Structure Check (Structural Hard) ───────────────────
        expected_days = constraints.get("expected_days")
        target = expected_days if expected_days is not None else itinerary.duration_days
        
        if not itinerary.is_complete(expected_days):
            structural_hard.append(
                f"[DURATION_MISMATCH] Duration mismatch: You generated {len(itinerary.days)} days, but you MUST generate exactly {target} days. Do not stop early or generate extra days."
            )
        else:
            passed_hard_checks += 1

        # ── 2. Budget Adherence Check (User Constraint Hard) ─────────────────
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
                    user_constraint_hard.append(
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
                    user_constraint_hard.append(
                        f"Day {day.day_number}: Luxury/expensive dining or activity suggested for a budget-level trip."
                    )
                    budget_passed = False
                    break

        if budget_passed:
            passed_hard_checks += 1

        # ── 3. Opening Hours & Date Constraints Check (User Constraint Hard) ─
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
                    user_constraint_hard.append(
                        f"Day {day.day_number} ({day.title}): Scheduled a museum/gallery on a Monday despite closure notes."
                    )
                    hours_passed = False
                    break

        if hours_passed:
            passed_hard_checks += 1

        # ── 4. Time Overlap & Flow Check (Structural Hard) ───────────────────
        flow_passed = True
        for day in itinerary.days:
            if (
                not day.morning.description.strip()
                and not day.afternoon.description.strip()
                and not day.evening.description.strip()
            ):
                structural_hard.append(
                    f"Day {day.day_number}: Missing time-slot descriptions (entire day is empty)."
                )
                flow_passed = False
                break

            # Check repetition within the same day
            if day.morning.description.strip() == day.afternoon.description.strip():
                structural_hard.append(
                    f"Day {day.day_number}: Morning and afternoon activities are identical."
                )
                flow_passed = False
                break

        if flow_passed:
            passed_hard_checks += 1

        # ── 5. Distance & Geographic Grouping Check (User Constraint Hard) ───
        distance_passed = True
        walking_tol = constraints.get("walking_tolerance", "unspecified")

        for day in itinerary.days:
            points = [
                p
                for p in (day.morning, day.afternoon, day.evening)
                if p.lat is not None and p.lon is not None
            ]
            if len(points) >= 2:
                total_dist = sum(
                    _haversine(
                        points[i].lat,
                        points[i].lon,
                        points[i + 1].lat,
                        points[i + 1].lon,
                    )
                    for i in range(len(points) - 1)
                )

                if total_dist > 150.0:
                    user_constraint_hard.append(
                        f"Day {day.day_number}: Activities are geographically dispersed ({total_dist:.0f} km total transit). Route is highly inefficient or unrealistic."
                    )
                    distance_passed = False
                    break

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

                    if dist_AC < 5.0 and dist_AB > 20.0 and dist_BC > 20.0:
                        user_constraint_hard.append(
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
                    user_constraint_hard.append(
                        f"Day {day.day_number}: Suggests long walking/hiking despite low walking tolerance constraint."
                    )
                    distance_passed = False
                    break

        if distance_passed:
            passed_hard_checks += 1

        # ── 6. Expected City Mapping Check (User Constraint Hard) ────────────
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
                        user_constraint_hard.append(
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
                            user_constraint_hard.append(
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
                            user_constraint_hard.append(
                                f"[CITY_MISMATCH Day {day.day_number}] {meal_name} located in '{meal_city}', expected '{expected_city}'."
                            )
                            mapping_passed = False
                            dining_mismatch = True
                            break
                    if dining_mismatch:
                        break

        # ── 7. Duplicate Activity & Dining Check (POI Soft / In-Place Sanitize) ──
        GENERIC_WHITELIST = {
            "city center", "old town", "hotel", "airport", "beach", "park", 
            "local cafe", "local café", "local restaurant", "traditional restaurant", 
            "traditional local breakfast", "seaside restaurant", "traditional tavern", 
            "local bistro", "historic center", "marina", "public park", "promenade",
            "kaleiçi", "kaleici", "waterfall", "harbor", "bazaar", "market", "viewpoint"
        }

        def _is_duplicate(new_name: str, seen: set[str]) -> bool:
            if not new_name or len(new_name) <= 3: return False
            if new_name in GENERIC_WHITELIST: return False
            for gw in GENERIC_WHITELIST:
                if gw in new_name: return False
            
            # 1. Exact match
            if new_name in seen: return True
            
            # 2. Very conservative substring check (only if extremely similar length)
            for s in seen:
                if len(new_name) > 8 and len(s) > 8:
                    if (new_name in s or s in new_name) and abs(len(new_name) - len(s)) <= 2:
                        return True
            return False

        duplicate_passed = True
        seen_venues = set()
        seen_dining = set()
        for day in itinerary.days:
            # Check activities
            for act in [day.morning, day.afternoon, day.evening]:
                name = ""
                if act.location:
                    name = act.location.strip().lower()
                elif act.description:
                    parts = act.description.split('—')
                    if len(parts) >= 2 and ':' in parts[0] and '-' in parts[0]:
                        name = parts[1].split('(~')[0].strip().lower()
                    else:
                        name = parts[0].strip().lower()
                        
                if _is_duplicate(name, seen_venues):
                    act.location = ""
                    poi_soft.append(
                        f"Day {day.day_number}: Duplicate activity/venue '{name}' sanitized to generic activity."
                    )
                elif name and len(name) > 3:
                    seen_venues.add(name)
                
            # Check dining
            meals = day.meals
            for meal_attr, default_name in [
                ("breakfast", "Local café"),
                ("lunch", "Traditional restaurant"),
                ("dinner", "Local restaurant"),
            ]:
                meal_venue = getattr(meals, meal_attr, "")
                if not meal_venue:
                    continue
                v_clean = meal_venue.split('-')[0].split('—')[0].split('(')[0].strip().lower()
                v_clean = v_clean.replace("ai suggestion", "").strip()
                if _is_duplicate(v_clean, seen_dining):
                    parts = re.split(r'[-—]', meal_venue, maxsplit=1)
                    notes = parts[1].strip() if len(parts) > 1 else ""
                    sanitized = f"{default_name} — {notes}" if notes else default_name
                    setattr(meals, meal_attr, sanitized)
                    poi_soft.append(
                        f"Day {day.day_number}: Duplicate dining venue '{v_clean}' sanitized to '{sanitized}'."
                    )
                elif v_clean and len(v_clean) > 3:
                    seen_dining.add(v_clean)

        if duplicate_passed:
            passed_hard_checks += 1
            
        # ── 7a. Geographic POI Identity (POI Soft) ───────────────────────────
        geo_passed = True
        city_coords = constraints.get("city_coordinates", {}) if constraints else {}
        
        for day in itinerary.days:
            expected_city = getattr(day, "city", "").lower()
            if not expected_city: continue
            
            expected_coords = city_coords.get(expected_city)
            if not expected_coords:
                for c_name, coords in city_coords.items():
                    if c_name in expected_city or expected_city in c_name:
                        expected_coords = coords
                        break
                        
            if not expected_coords: continue
            
            ex_lat, ex_lon = expected_coords
            for act in [day.morning, day.afternoon, day.evening]:
                if act.lat is not None and act.lon is not None:
                    dist = _haversine(act.lat, act.lon, ex_lat, ex_lon)
                    if dist > 50.0:
                        name = act.location or act.description
                        act.lat = None
                        act.lon = None
                        act.is_verified = False
                        act.location = ""
                        poi_soft.append(
                            f"Day {day.day_number}: [POI_OUTSIDE_EXPECTED_CITY] Activity '{name}' was {dist:.1f} km away from {expected_city} center — sanitized coordinates."
                        )
                
        if geo_passed:
            passed_hard_checks += 1

        # ── 7b. Dining Completeness (POI Soft) ────────────────────────────────
        dining_passed = True
        for day in itinerary.days:
            missing = []
            if not day.meals.breakfast or len(day.meals.breakfast) < 5: missing.append("Breakfast")
            if not day.meals.lunch or len(day.meals.lunch) < 5: missing.append("Lunch")
            if not day.meals.dinner or len(day.meals.dinner) < 5: missing.append("Dinner")
                
            if missing:
                poi_soft.append(f"Day {day.day_number}: [MISSING_DINING_RECOMMENDATION] Missing dining recommendations for: {', '.join(missing)}.")
                dining_passed = False
                
        if dining_passed:
            passed_hard_checks += 1

        # ── 8. POI Grounding & Cross-City Contamination (POI Soft) ───────────
        grounding_passed = True
        global_rag = constraints.get("global_rag_chunks", [])
        segment_rag = constraints.get("segment_rag_chunks", [])
        
        if segment_rag and global_rag:
            segment_rag_text = " ".join(segment_rag).lower()
            global_rag_text = " ".join(global_rag).lower()
            
            for day in itinerary.days:
                for act in [day.morning, day.afternoon, day.evening]:
                    name = ""
                    if act.location:
                        name = act.location.strip().lower()
                    elif act.description:
                        parts = act.description.split('—')
                        if len(parts) >= 2 and ':' in parts[0] and '-' in parts[0]:
                            name = parts[1].split('(~')[0].strip().lower()
                        else:
                            name = parts[0].strip().lower()

                    if name and len(name) > 3:
                        in_segment = name in segment_rag_text
                        in_global = name in global_rag_text
                        
                        if in_global and not in_segment:
                            act.location = ""
                            poi_soft.append(
                                f"Day {day.day_number}: [CROSS_CITY_CONTAMINATION] '{name}' belongs to a different city in your itinerary — sanitized to generic activity."
                            )
                        elif not in_global:
                            poi_soft.append(
                                f"Day {day.day_number}: '{name}' was not found in the verified knowledge base (Possible hallucination)."
                            )
        
        if grounding_passed:
            passed_hard_checks += 1

        # ── 8b. POI Concrete Venue Validation & Sanitization (POI Soft) ───────
        poi_validation_passed = True
        poi_registry = constraints.get("poi_registry")
        used_pois_across_trip: set[str] = set()
        used_dining_across_trip: set[str] = set()

        from backend.domain.services.grounded_alternative_selector import (
            GroundedAlternativeSelector,
            is_address_fragment,
            is_generic_dining,
            sanitize_dining_notes,
        )

        def _extract_act_name(act_loc: str, act_desc: str) -> str:
            if act_loc and len(act_loc.strip()) >= 3:
                raw = act_loc.strip()
            elif act_desc:
                # Strip leading time patterns like 09:00 - 12:00 or 09:00-12:00
                d_clean = re.sub(r'^\s*(?:[0-2]?[0-9]:[0-5][0-9]\s*[\-\–\—]\s*[0-2]?[0-9]:[0-5][0-9])\s*[\:\-\–\—\s]*', '', act_desc)
                parts = re.split(r'[\—\–\-\(\~]', d_clean)
                raw = parts[0].strip() if parts else ""
            else:
                raw = ""
            name = re.sub(r'[\*\_\"\'\`]', '', raw).strip()
            name = re.sub(r'^(?:Visit|Explore|Discover|Tour|Walk through|Stroll along|Head to|Spend morning at|Spend afternoon at|Spend evening at|Check out|See|Stop by)\s+', '', name, flags=re.IGNORECASE).strip()
            name = re.sub(r'^(?:the|le|la|les|l\'|der|die|das)\s+', '', name, flags=re.IGNORECASE).strip()
            return name

        for day in itinerary.days:
            # 1. Activities verification and candidate grounding
            day_acts = [day.morning, day.afternoon, day.evening]

            for act in day_acts:
                name = _extract_act_name(act.location or "", act.description or "")
                
                act.is_verified = False
                act.lat = None
                act.lon = None
                
                if not name or len(name) < 3 or is_address_fragment(name):
                    # Try category-compatible grounded alternative
                    alt = None
                    if poi_registry:
                        day_pois = [p for p in poi_registry.pois if p.day == day.day_number]
                        all_pois = list(poi_registry.pois)
                        alt = GroundedAlternativeSelector.select_alternative(
                            requested_name="landmark",
                            slot_description=act.description or "",
                            target_sub_category="activity",
                            available_pois=day_pois + all_pois,
                            used_pois=used_pois_across_trip,
                        )
                    if alt:
                        act.is_verified = True
                        act.lat = alt.latitude
                        act.lon = alt.longitude
                        act.location = alt.name
                        if not act.description:
                            time_slot = "09:00 - 12:00" if act == day.morning else "13:30 - 17:00" if act == day.afternoon else "18:30 - 21:00"
                            act.description = f"{time_slot} — {alt.name} — Visit and explore."
                        used_pois_across_trip.add(alt.name.lower())
                    else:
                        act.location = ""
                    continue

                # Check POI Registry with strict semantic equivalence
                matched_poi = None
                if poi_registry:
                    matched_poi = poi_registry.lookup_by_name(name)

                is_duplicate = matched_poi and matched_poi.name.lower() in used_pois_across_trip

                if matched_poi and not is_duplicate:
                    act.is_verified = True
                    act.lat = matched_poi.latitude
                    act.lon = matched_poi.longitude
                    act.location = matched_poi.name
                    used_pois_across_trip.add(matched_poi.name.lower())
                else:
                    # Semantic Grounding Principle with Safe Grounded Alternative:
                    # If entity is unverified or already used on a previous day,
                    # try to select a strictly category-compatible, unused verified POI.
                    alt = None
                    if poi_registry:
                        day_pois = [p for p in poi_registry.pois if p.day == day.day_number]
                        all_pois = list(poi_registry.pois)
                        alt = GroundedAlternativeSelector.select_alternative(
                            requested_name=name,
                            slot_description=act.description or "",
                            target_sub_category="activity",
                            available_pois=day_pois + all_pois,
                            used_pois=used_pois_across_trip,
                        )
                    if alt:
                        act.is_verified = True
                        act.lat = alt.latitude
                        act.lon = alt.longitude
                        act.location = alt.name
                        used_pois_across_trip.add(alt.name.lower())
                        if name and name in act.description:
                            act.description = act.description.replace(name, alt.name)
                    else:
                        act.is_verified = False
                        act.lat = None
                        act.lon = None
                        act.location = ""
                        poi_soft.append(
                            f"[UNVERIFIED_VENUE Day {day.day_number}] Venue '{name}' unverified."
                        )

            # 2. Dining verification, deduplication, and sanitization
            used_dining_same_day: set[str] = set()

            for meal_attr in ("breakfast", "lunch", "dinner"):
                meal_val = getattr(day.meals, meal_attr, "") or ""
                
                # Split on any dash or paren
                parts = re.split(r'[\—\–\-\(\~]', meal_val)
                v_raw = parts[0].strip() if parts else ""
                v_raw = re.sub(r'[\*\_\"\'\`]', '', v_raw).strip()
                v_raw = re.sub(r'^(?:Have breakfast at|Have lunch at|Have dinner at|Dine at|Eat at|Breakfast at|Lunch at|Dinner at|Grab a bite at|Enjoy breakfast at|Enjoy lunch at|Enjoy dinner at)\s+', '', v_raw, flags=re.IGNORECASE).strip()
                v_raw = re.sub(r'^(?:the|le|la|les|l\'|der|die|das)\s+', '', v_raw, flags=re.IGNORECASE).strip()
                
                notes_parts = re.split(r'[\—\–\-]', meal_val, maxsplit=1)
                raw_notes = notes_parts[1].strip() if len(notes_parts) > 1 else ""
                clean_notes = sanitize_dining_notes(raw_notes)

                # Prioritize day's destination dining POIs
                available_dining: list[Any] = []
                if poi_registry:
                    day_dining = [p for p in poi_registry.pois if p.day == day.day_number and p.sub_category == "dining"]
                    all_dining = [p for p in poi_registry.pois if p.sub_category == "dining"]
                    available_dining = day_dining + all_dining

                if not v_raw or is_address_fragment(v_raw) or is_generic_dining(v_raw):
                    # Hard-block generic dining by selecting an authentic verified alternative
                    alt_dining = None
                    if available_dining:
                        alt_dining = GroundedAlternativeSelector.select_alternative(
                            requested_name="restaurant",
                            slot_description=clean_notes,
                            target_sub_category="dining",
                            available_pois=available_dining,
                            used_pois=used_dining_across_trip,
                        )
                    if alt_dining:
                        setattr(day.meals, f"{meal_attr}_venue", alt_dining.name)
                        setattr(day.meals, f"{meal_attr}_lat", alt_dining.latitude)
                        setattr(day.meals, f"{meal_attr}_lon", alt_dining.longitude)
                        sanitized = f"{alt_dining.name} — {clean_notes}" if clean_notes else alt_dining.name
                        setattr(day.meals, meal_attr, sanitized)
                        used_dining_same_day.add(alt_dining.name.lower())
                        used_dining_across_trip.add(alt_dining.name.lower())
                    else:
                        # ZERO fallback hallucination: do not invent fake generic names
                        setattr(day.meals, f"{meal_attr}_venue", "")
                        setattr(day.meals, f"{meal_attr}_lat", None)
                        setattr(day.meals, f"{meal_attr}_lon", None)
                        setattr(day.meals, meal_attr, clean_notes if clean_notes else "")
                    continue
                    
                matched_dining = poi_registry.lookup_by_name(v_raw) if poi_registry else None
                is_din_dup = (
                    matched_dining and (
                        matched_dining.name.lower() in used_dining_same_day
                        or matched_dining.name.lower() in used_dining_across_trip
                    )
                )

                if matched_dining and not is_din_dup:
                    setattr(day.meals, f"{meal_attr}_venue", matched_dining.name)
                    setattr(day.meals, f"{meal_attr}_lat", matched_dining.latitude)
                    setattr(day.meals, f"{meal_attr}_lon", matched_dining.longitude)
                    sanitized = f"{matched_dining.name} — {clean_notes}" if clean_notes else matched_dining.name
                    setattr(day.meals, meal_attr, sanitized)
                    used_dining_same_day.add(matched_dining.name.lower())
                    used_dining_across_trip.add(matched_dining.name.lower())
                else:
                    alt_dining = None
                    if available_dining:
                        alt_dining = GroundedAlternativeSelector.select_alternative(
                            requested_name=v_raw,
                            slot_description=clean_notes,
                            target_sub_category="dining",
                            available_pois=available_dining,
                            used_pois=used_dining_across_trip,
                        )
                    if alt_dining:
                        setattr(day.meals, f"{meal_attr}_venue", alt_dining.name)
                        setattr(day.meals, f"{meal_attr}_lat", alt_dining.latitude)
                        setattr(day.meals, f"{meal_attr}_lon", alt_dining.longitude)
                        sanitized = f"{alt_dining.name} — {clean_notes}" if clean_notes else alt_dining.name
                        setattr(day.meals, meal_attr, sanitized)
                        used_dining_same_day.add(alt_dining.name.lower())
                        used_dining_across_trip.add(alt_dining.name.lower())
                    else:
                        setattr(day.meals, f"{meal_attr}_venue", "")
                        setattr(day.meals, f"{meal_attr}_lat", None)
                        setattr(day.meals, f"{meal_attr}_lon", None)
                        setattr(day.meals, meal_attr, clean_notes if clean_notes else "")

            # 3. Known Closed Days / Opening Hours Awareness
            KNOWN_CLOSED_DAYS = {
                "louvre": (1, "Tuesday"),
                "orsay": (0, "Monday"),
                "pompidou": (1, "Tuesday"),
                "vatican": (6, "Sunday"),
                "uffizi": (0, "Monday"),
                "borghese": (0, "Monday"),
            }
            trip_req = getattr(itinerary, "trip_request", None) or constraints.get("trip_request")
            if trip_req and getattr(trip_req, "start_date", None):
                from datetime import timedelta
                s_date = trip_req.start_date
                day_date = s_date + timedelta(days=day.day_number - 1)
                day_weekday = day_date.weekday()
                for act in day_acts:
                    loc_lower = (act.location or "").lower()
                    for venue_key, (closed_day, day_name) in KNOWN_CLOSED_DAYS.items():
                        if venue_key in loc_lower and day_weekday == closed_day:
                            warn_msg = f"[OPENING_HOURS Day {day.day_number}] {act.location} is typically closed on {day_name}s."
                            poi_soft.append(warn_msg)
                            if hasattr(day, "tips") and isinstance(day.tips, list):
                                day.tips.append(f"Note: {act.location} is typically closed on {day_name}s. Confirm opening hours in advance.")
                        
        if poi_validation_passed:
            passed_hard_checks += 1
            
        # ── 8c. Geographic Route Efficiency (Quality Soft) ────────────────────
        geo_route_passed = True
        for day in itinerary.days:
            activities = [day.morning, day.afternoon, day.evening]
            verified_acts = [
                act for act in activities
                if act.is_verified and act.lat is not None and act.lon is not None
            ]
            
            if len(verified_acts) >= 2:
                for i in range(len(verified_acts) - 1):
                    act_from = verified_acts[i]
                    act_to = verified_acts[i+1]
                    dist_km = _haversine(act_from.lat, act_from.lon, act_to.lat, act_to.lon)
                    
                    if dist_km > GEO_SOFT_JUMP_MAX_KM:
                        quality_soft.append(
                            f"Day {day.day_number}: Distance jump of {dist_km:.1f} km from '{act_from.location}' to '{act_to.location}'."
                        )
                
                if len(verified_acts) == 3:
                    a, b, c = verified_acts[0], verified_acts[1], verified_acts[2]
                    dist_a_c = _haversine(a.lat, a.lon, c.lat, c.lon)
                    dist_a_b = _haversine(a.lat, a.lon, b.lat, b.lon)
                    dist_b_c = _haversine(b.lat, b.lon, c.lat, c.lon)
                    
                    if dist_a_c <= GEO_BACKTRACK_RADIUS_KM and (dist_a_b > GEO_BACKTRACK_JUMP_KM or dist_b_c > GEO_BACKTRACK_JUMP_KM):
                        quality_soft.append(
                            f"Day {day.day_number}: Backtracking note from '{a.location}' to '{b.location}' to '{c.location}'."
                        )

        if geo_route_passed:
            passed_hard_checks += 1
            
        # ── Calculate Constraint Score ───────────────────────────────────────
        hard_violations = structural_hard + user_constraint_hard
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
            quality_soft.append(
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
            quality_soft.append(
                "Meal suggestions warning: Some days are missing specific breakfast, lunch, or dinner suggestions."
            )

        # Quality 3: Actionable Tips
        tips_present = all(len(d.tips) >= 1 for d in itinerary.days)
        if tips_present:
            passed_soft_checks += 1
        else:
            quality_soft.append(
                "Tips warning: Missing practical insider tips on some days."
            )

        # Quality 4: Absence of Cross-Day POI Repetition (soft warning)
        titles = [d.title.strip().lower() for d in itinerary.days if d.title.strip()]
        if len(titles) == len(set(titles)):
            passed_soft_checks += 1
        else:
            quality_soft.append(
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
        seen_pois: dict[str, int] = {}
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
            quality_soft.append(
                f"Cross-day repetition warning: The following activity references appear on multiple days: "
                + ", ".join(repeated[:5])
                + "."
            )

        soft_warnings = poi_soft + quality_soft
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
            structural_hard=structural_hard,
            user_constraint_hard=user_constraint_hard,
            poi_soft=poi_soft,
            quality_soft=quality_soft,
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
