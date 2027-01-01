"""
Domain service: PromptBuilder.

Pure function — no I/O, no external dependencies, fully unit-testable.
Assembles the RAG-augmented prompt string from structured inputs.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Iterable

from backend.domain.models.trip_request import BudgetLevel, TripRequest
from backend.domain.services import constraint_map as _constraint_map

logger = logging.getLogger(__name__)

MEALS = ("Breakfast", "Lunch", "Dinner")
# " - Name (category), address" as written by planner_node
_DINING_LINE = re.compile(r"^\s*-\s*(.+?)(?:\s+\([a-z_ ]+\)(?:,.*)?)?$")

# ── Prompt template ────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are Cartena, an expert travel itinerary planner. Your task is to write high-quality, structured day-by-day travel plans.

[GROUNDING & PLANNING RULES]
- Focus strictly on generating the requested day-by-day travel plan.
- Start directly with "Day 1: " and generate all requested days and sections completely.
- LANGUAGE: Write all place names, restaurant names, and descriptions in ENGLISH / Latin script.
- VENUE SELECTION: Select daytime activities (Morning, Afternoon, Evening) from the recommended attractions list, and meals (Breakfast, Lunch, Dinner) from the [DINING] list of the same day. Use exact place names as provided.
- RESTAURANTS: When a meal line already names a restaurant, keep that name and fill in only the food and price. Never swap in another restaurant.
- VARIETY: Recommend distinct attractions and dining spots for each slot without repeating venues.
- EVENING: Never put a museum, palace or covered bazaar in the Evening slot (closed). Use towers, squares, viewpoints, waterfronts or lively districts.
- PRICE ESTIMATES: Provide realistic price estimates in USD (e.g., '(Free)', '(~$10)', 'Breakfast: Bakery — Pastry & coffee (~$5/person)').
- Keep descriptions concise and practical. Do not output coordinates or distances.

[STRICT OUTPUT FORMAT — FOLLOW EXACTLY]
- Start immediately with "Day 1: " (or the first requested day). No conversational preamble, apologies, refusal statements, or meta-commentary.
- Each day uses this exact structure:
  Day N: [Title]
  City: [city name]
  Morning:
    HH:MM - HH:MM — [Place name] (~Xh, ~price) — [one sentence]
  Afternoon:
    HH:MM - HH:MM — [Place name] (~Xh, ~price) — [one sentence]
  Evening:
    HH:MM - HH:MM — [Place name] (~Xh, ~price) — [one sentence]
  Local Transport: [brief note]
  Breakfast: [Name (Area) — food, ~price/person]
  Lunch: [Name (Area) — food, ~price/person]
  Dinner: [Name (Area) — food, ~price/person]
  Tips:
  - [one practical tip]
- Write exactly the number of days requested. Do not stop early.
- Keep each activity description to one short sentence.
"""

_PLANNED_SYSTEM_PROMPT = """\
You are Cartena, a travel writer. The places, restaurants, order and times of a trip are already decided. \
You only write one short sentence about each place.

[RULES]
- Answer in English with exactly the lines of the format you are given, in the same order.
- Keep every place and restaurant name exactly as written. Never add, swap or leave out one.
- Replace each [sentence] with one sentence of 8 to 20 words on what a visitor sees or does there. \
Say something particular to that place. Do not mention the other places.
- Replace each [dish] with a typical dish or drink, 2 to 6 words.
- Replace [tip] with one practical tip for the day.
- Never write prices, times, opening hours, ticket or transport details, distances or any other figures.
- Start directly with "Day". No introduction, no closing remarks.
"""

_PLANNED_USER_TEMPLATE = """\
Trip to {destination}. Interests: {interests}.
Wishes of the traveller: {notes}
{knowledge}{weather}
Fill in this format:

{skeleton}
"""

_USER_TEMPLATE = """\
[USER REQUEST & CONSTRAINTS]
Destination: {destination}
Duration: {duration_days} days
Budget level: {budget}
Interests: {interests}

[USER NOTES]
{notes}

{trip_context_block}

[BUDGET GUIDANCE]
Budget level: {budget} — estimated daily spending for {destination}: {budget_guidance}
Please keep this budget in mind when recommending places.

[RETRIEVED LOCAL KNOWLEDGE]
{knowledge_header}
{rag_context}
{online_context_block}
{poi_context_block}
{city_transport_block}

Please generate a {duration_days}-day itinerary for {destination} using exactly this format:

{skeleton_block}
"""

_ON_TOPIC_HEADER = """\
The following facts about {destination} were retrieved from our curated knowledge base.
Use this information ONLY if it is highly relevant to the user's interests. Do not blindly copy-paste facts."""

_OFF_TOPIC_HEADER = """\
Our curated knowledge base has no entries for {destination}.
The notes below are examples from OTHER destinations and are NOT about {destination}.
Use them ONLY as a style reference for tone and level of detail."""

_NO_KNOWLEDGE_HEADER = """\
No specific local knowledge is available for {destination} in our curated knowledge base.
Use your comprehensive geographic knowledge of {destination} to craft a vivid, structured day-by-day travel plan with concrete, visitable highlights."""


def build(
    request: TripRequest,
    rag_chunks: list[str],
    online_context: list[str] | None = None,
    poi_context: list[str] | None = None,
    daily_poi_context: dict[int, list[str]] | None = None,
    daily_dining_context: dict[int, list[str]] | None = None,
    chunks_are_off_topic: bool = False,
    target_days: list[int] | None = None,
    user_replan_reason: str = "",
    city_transport_facts: list | None = None,
    day_to_city: dict[int, str] | None = None,
    target_city: str = "",
    is_repair: bool = False,
    venues_to_avoid: Iterable[str] = (),
    day_plans: dict[int, dict[str, list[str]]] | None = None,
) -> tuple[str, str]:
    """
    RAG + evidence destekli prompt üretir.

    city_transport_facts: list[CityTransportFact] — from TransportResearchService.
    LLM receives this as [CITY TRANSPORT FACTS] and must use figures verbatim.
    """
    t0 = time.monotonic()

    dest_str = target_city if target_city else ", ".join(request.destinations)
    if day_plans and target_days and all(day in day_plans for day in target_days):
        return _PLANNED_SYSTEM_PROMPT, _planned_prompt(
            request, dest_str, target_days, day_plans, day_to_city or {},
            facts=[] if chunks_are_off_topic else rag_chunks, weather=online_context or [],
        )

    if not rag_chunks:
        knowledge_header = _NO_KNOWLEDGE_HEADER.format(destination=dest_str)
        rag_context = ""
    elif chunks_are_off_topic:
        knowledge_header = _OFF_TOPIC_HEADER.format(destination=dest_str)
        rag_context = "\n\n".join(
            f"[STYLE REFERENCE — NOT about {dest_str}]\n{chunk}" for chunk in rag_chunks
        )
    else:
        knowledge_header = _ON_TOPIC_HEADER.format(destination=dest_str)
        rag_context = "\n\n".join(
            f"[KB FACT {i} — {dest_str}]\n{chunk}"
            for i, chunk in enumerate(rag_chunks, 1)
        )

    online_context_block = ""
    if online_context:
        items = "\n".join(f"• {item}" for item in online_context)
        online_context_block = (
            f"\n[LIVE CONTEXT]\n"
            f"Current real-world information for {dest_str}:\n{items}\n"
        )

    poi_context_block = ""
    if (daily_poi_context or daily_dining_context) and target_days:
        poi_context_block = (
            f"\n[RECOMMENDED PLACES FOR {dest_str.upper()}]\n"
            f"Select daytime activities from [ACTIVITIES] and meals from [DINING] below.\n"
            f"RULES:\n"
            f"1. For Morning/Afternoon/Evening: prioritize selecting from [ACTIVITIES] list for that day. Never use cafes/restaurants for main activities.\n"
            f"2. For Breakfast/Lunch/Dinner: keep the restaurant written on each meal line of the format below. Never invent a restaurant.\n"
            f"3. If specific database venues are limited for an interest (e.g. culture/nature), recommend prominent genuine landmarks, scenic coastal viewpoints, beaches, old town districts, or traditional architecture in {dest_str}.\n"
            f"4. Provide the full itinerary for every day including all sections.\n"
            f"5. Do NOT generate or guess coordinates (lat/lon). Coordinates are assigned by Python, not you.\n"
        )
        segment_has_dining = any((daily_dining_context or {}).get(d) for d in target_days)
        for day_num in target_days:
            poi_context_block += f"\n--- DAY {day_num} RECOMMENDED VENUES ---\n"
            
            poi_context_block += "[ACTIVITIES — use these for Morning/Afternoon/Evening]\n"
            if daily_poi_context and day_num in daily_poi_context and daily_poi_context[day_num]:
                poi_context_block += "\n".join(daily_poi_context[day_num]) + "\n\n"
            else:
                poi_context_block += f"Recommend prominent landmarks, scenic viewpoints, historic districts, traditional architecture, or public walks in {dest_str}.\n\n"
                
            poi_context_block += "[DINING — use these for Breakfast/Lunch/Dinner]\n"
            day_dining = (daily_dining_context or {}).get(day_num) or []
            if segment_has_dining:
                poi_context_block += "".join(f"{line}\n" for line in day_dining)
            else:
                poi_context_block += f"Recommend authentic local culinary specialties and traditional eateries in {dest_str}.\n"
    elif poi_context:
        items = "\n".join(poi_context)
        poi_context_block = (
            f"\n[VERIFIED VENUES (POIs)]\n"
            f"The following real-world venues were retrieved from maps data for {dest_str}.\n"
            f"RULES:\n"
            f"1. PREFER selecting from these exact venue names: activities for daytime slots, dining for meals.\n"
            f"2. If a slot is not covered in this list, recommend well-known landmarks or authentic local specialties in {dest_str}.\n"
            f"3. Do NOT invent venues. Do NOT generate, guess, or fabricate coordinates (lat/lon).\n"
            f"{items}\n"
        )


    interests_str = ", ".join(i.value if hasattr(i, "value") else str(i) for i in request.interests)

    # Handle Partial / Targeted Regeneration Mode
    if target_days:
        skeleton_block = get_skeleton(
            request.duration_days,
            target_days=target_days,
            day_to_city=day_to_city,
            daily_dining_context=daily_dining_context,
        )

        # Build targeted instructions
        partial_notes = []
        if request.notes:
            partial_notes.append(request.notes.strip())
        if user_replan_reason:
            partial_notes.append(
                f"User note specifically for targeted repair: {user_replan_reason}"
            )

        notes_str = "\n".join(partial_notes) if partial_notes else "None provided."

        # Append strict instructions to only generate the target days
        days_str = ", ".join(f"Day {d}" for d in target_days)
        if is_repair:
            notes_str += f"\n\n[REPAIR INSTRUCTIONS]\n"
            notes_str += f"Please regenerate only {days_str}.\n"
        else:
            notes_str += f"\n\n[SEGMENT INSTRUCTIONS]\n"
            notes_str += f"Please generate only {days_str} for this segment.\n"

        if venues_to_avoid:
            avoid = ", ".join(dict.fromkeys(venues_to_avoid))
            notes_str += f"Choose other places than these, the trip already has them: {avoid}.\n"

        if day_to_city:
            notes_str += "[DAY ALLOCATION]\n"
            for day_num in target_days:
                if day_num in day_to_city:
                    notes_str += f"Day {day_num}: {day_to_city[day_num]}\n"

        duration_for_prompt = len(target_days)
    else:
        notes_str = request.notes.strip() if request.notes else "None provided."

        if hasattr(request, "allocations") and request.allocations and day_to_city:
            alloc_str = ", ".join(
                f"{v} days in {k}" for k, v in request.allocations.items()
            )
            notes_str += f"\n\n[TRIP ALLOCATION]\n"
            notes_str += f"Please distribute the {request.duration_days} days as follows: {alloc_str}.\n\n"

            notes_str += "[DAY ALLOCATION]\n"
            for day_num, city in day_to_city.items():
                notes_str += f"Day {day_num}: {city}\n"

        skeleton_block = get_skeleton(request.duration_days, day_to_city=day_to_city)
        duration_for_prompt = request.duration_days

    budget_guidance = _build_budget_guidance(request)

    trip_context_block = ""
    if request.trip_context:
        tc = request.trip_context
        trip_context_block = (
            "[TRIP CONTEXT & TRAVEL LEGS — DETERMINISTIC, DO NOT CHANGE]\n"
        )
        trip_context_block += f"Origin: {tc.origin_city}, {tc.origin_country}\n"
        if tc.departure_airport:
            trip_context_block += f"Departure Airport: {tc.departure_airport}\n"
        if tc.return_airport:
            trip_context_block += f"Return Airport: {tc.return_airport}\n"
        if tc.departure_date and tc.return_date:
            trip_context_block += f"Dates: {tc.departure_date} to {tc.return_date}\n"
        if tc.travel_legs:
            trip_context_block += "Travel Route (fixed — DO NOT reorder or change):\n"
            for leg in tc.travel_legs:
                is_intl = getattr(leg, "is_international", False)
                is_ret = getattr(leg, "is_return", False)
                mode_note = "FLIGHT REQUIRED" if is_intl else leg.transport_mode
                ret_note = " [RETURN LEG]" if is_ret else ""
                trip_context_block += (
                    f" - {leg.from_destination}, {leg.from_country} → {leg.to_destination}, "
                    f"{leg.to_country} ({mode_note}){ret_note}\n"
                )
        trip_context_block += (
            "\nPlease follow this route in order. "
            "Note: International legs require flights.\n"
        )

    # Build city transport facts block (evidence layer → LLM reads, does not invent)
    city_transport_block = ""
    if city_transport_facts:
        city_transport_block = build_city_transport_context(city_transport_facts)

    user_prompt = _USER_TEMPLATE.format(
        destination=dest_str,
        duration_days=duration_for_prompt,
        budget=request.budget.value,
        interests=interests_str,
        notes=notes_str,
        knowledge_header=knowledge_header,
        rag_context=rag_context,
        online_context_block=online_context_block,
        poi_context_block=poi_context_block,
        city_transport_block=city_transport_block,
        skeleton_block=skeleton_block,
        budget_guidance=budget_guidance,
        trip_context_block=trip_context_block,
    )

    duration_ms = (time.monotonic() - t0) * 1000
    logger.info("prompt_builder.build() execution time: %.2f ms", duration_ms)

    return _SYSTEM_PROMPT, user_prompt


def _planned_prompt(
    request: TripRequest,
    destination: str,
    days: Iterable[int],
    day_plans: dict[int, dict[str, list[str]]],
    day_to_city: dict[int, str],
    facts: Iterable[str],
    weather: Iterable[str],
) -> str:
    """Asks only for the sentences about places that are already chosen."""
    lines = []
    for day in days:
        plan = day_plans[day]
        lines.append(f"Day {day}: {day_to_city.get(day, destination)}")
        for slot in ("Morning", "Afternoon", "Evening"):
            if plan[slot.lower()]:
                lines.append(f"{slot}:")
                lines += [f"- {name} — [sentence]" for name in plan[slot.lower()]]
        lines += [f"{meal}: {name} — [dish]" for meal in MEALS for name in plan[meal.lower()]]
        lines += ["Tips:", "- [tip]", ""]

    def block(title: str, items: Iterable[str]) -> str:
        text = "\n".join(f"- {item}" for item in items)
        return f"\n{title}\n{text}\n" if text else ""

    return _PLANNED_USER_TEMPLATE.format(
        destination=destination,
        interests=", ".join(getattr(i, "value", str(i)) for i in request.interests),
        notes=request.notes.strip() or "none",
        knowledge=block("Facts you may use:", facts),
        weather=block("Weather:", weather),
        skeleton="\n".join(lines).strip(),
    )


def build_city_transport_context(facts: list) -> str:
    """
    Convert CityTransportFact list into a [CITY TRANSPORT FACTS] prompt block.
    LLM must use these figures verbatim; it must not invent alternatives.
    """
    if not facts:
        return ""
    lines = ["\n[CITY TRANSPORT FACTS — USE VERBATIM, DO NOT INVENT]"]
    lines.append(
        "The following intra-city transport data is verified. "
        "Use exact lines, prices, durations as stated. "
        "Do NOT modify figures or invent alternatives."
    )
    for fact in facts:
        city = getattr(fact, "city", "Unknown")
        card = getattr(fact, "transport_card", None)
        card_info = getattr(fact, "card_info", "")
        routes = getattr(fact, "key_routes", [])
        source_url = getattr(fact, "source_url", "")

        lines.append(f"\n--- {city} ---")
        if card:
            lines.append(f"Transport Card: {card}")
        if card_info:
            lines.append(f"Card Info: {card_info}")
        for r in routes:
            price_str = ""
            if r.price is not None and r.currency:
                price_str = f", {r.price} {r.currency}"
            lines.append(
                f"  Route: {r.from_place} → {r.to_place} "
                f"via {r.line} (~{r.duration_minutes} min{price_str})"
                + (f" [Source: {r.source}]" if r.source else "")
            )
        if source_url:
            lines.append(f"  Official source: {source_url}")
    return "\n".join(lines) + "\n"


def _assign_meal_restaurants(
    days: Iterable[int], daily_dining_context: dict[int, list[str]] | None
) -> dict[int, list[str]]:
    """
    One restaurant name per meal and day. A small LLM told to pick from a list still
    invents and repeats names, so the choice is made here and it only describes the food.
    """
    context = daily_dining_context or {}
    if not any(context.get(day) for day in days):
        return {day: ["[Name (Area)]"] * len(MEALS) for day in days}

    assigned = {}
    for day in days:
        # Cafes first: they are the ones that serve breakfast
        lines = sorted(context.get(day) or [], key=lambda line: "(cafe)" not in line)
        names = [_DINING_LINE.sub(r"\1", line) for line in lines[: len(MEALS)]]
        assigned[day] = names + ["Local restaurant"] * (len(MEALS) - len(names))
    return assigned


def get_skeleton(
    duration_days: int,
    target_days: list[int] | None = None,
    day_to_city: dict[int, str] | None = None,
    daily_dining_context: dict[int, list[str]] | None = None,
) -> str:
    """Returns the evidence-based multi-day Markdown skeleton for the LLM."""
    lines = []
    days_to_generate = (
        target_days if target_days is not None else range(1, duration_days + 1)
    )

    meal_restaurants = _assign_meal_restaurants(days_to_generate, daily_dining_context)

    for day_num in days_to_generate:
        city_name = (
            day_to_city.get(day_num, "the city")
            if day_to_city
            else "the city"
        )
        lines.append(f"Day {day_num}: {city_name} Highlights & Cultural Discovery")
        lines.append(f"City: {city_name}")
        lines.append("Morning:")
        lines.append(
            "  09:00 - 12:00 — [Specific place name in "
            + city_name
            + "] (~Xh, ~price) — [1 short sentence]"
        )
        lines.append("Afternoon:")
        lines.append(
            "  13:30 - 17:00 — [Specific place name in "
            + city_name
            + "] (~Xh, ~price) — [1 short sentence]"
        )
        lines.append("Evening:")
        lines.append(
            "  18:30 - 21:00 — [Specific place name in "
            + city_name
            + "] (~Xh, ~price) — [1 short sentence]"
        )
        lines.append("Local Transport: [VERIFIED figures from facts, or skip]")
        for meal, restaurant in zip(MEALS, meal_restaurants.get(day_num, [])):
            lines.append(f"{meal}: {restaurant} — [food, ~price]")
        lines.append("Tips:")
        lines.append("- [1 short specific tip about " + city_name + "]")
        if target_days is None and day_num < duration_days:
            lines.append("")
    return "\n".join(lines)


def _build_budget_guidance(request: TripRequest) -> str:
    """
    Produce a concise, destination-aware budget sentence for the LLM.

    Examples:
      "~$60/day (activities + meals; budget tier: low)"
      "~$130/day (activities + meals; budget tier: medium)"

    The actual arithmetic enforcement is done by the Python Validator —
    this is only a planning reference to anchor the LLM's suggestions.
    """
    dest_str = ", ".join(request.destinations)
    limit = _constraint_map._daily_budget_usd(request.budget, dest_str)
    tier = request.budget.value
    if limit is None:
        return f"Luxury tier — no daily ceiling. Prioritize quality and exclusivity."
    return f"~${limit}/day (activities + meals; budget tier: {tier})"
