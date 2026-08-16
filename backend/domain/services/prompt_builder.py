"""
Domain service: PromptBuilder.

Pure function — no I/O, no external dependencies, fully unit-testable.
Assembles the RAG-augmented prompt string from structured inputs.
"""

from __future__ import annotations

from backend.domain.models.trip_request import BudgetLevel, TripRequest
from backend.domain.services import constraint_map as _constraint_map

# ── Prompt template ────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are Cartena, an elite travel architect. Your task is to craft a precise, evidence-based, day-by-day itinerary.

[PERSONA & STYLE RULES]
1. DO NOT be repetitive. Never start two sentences with the same verb.
2. DO NOT use generic filler ("feast for the senses", "vibrant atmosphere").
3. DO NOT recommend physically impossible schedules (allow transit + rest time).
4. DO NOT repeat the same activity or restaurant across multiple days.
5. Provide actionable, insider-level advice.

[STRICT OUTPUT CONTRACT v2]
- NO PREAMBLE: Do NOT write introductory text, chain-of-thought, or conversational text.
- YOUR FIRST CHARACTERS MUST BE "Day 1: " — nothing before this.
- REQUIRED STRUCTURE PER DAY: City, Morning, Afternoon, Evening, Local Transport, Breakfast, Lunch, Dinner, Tips.
- Do NOT skip any section. Every day must be complete.
- CONCISE PER BLOCK: 2-3 sentences per activity block. Use timestamps: "09:00 — Fushimi Inari (2h, ¥0)"

[ACTIVITY RULES — MANDATORY]
- Each activity block (Morning/Afternoon/Evening) must include:
  • Timestamp (approx): "09:00 — Place (duration, cost)"
  • What to do (specific, not generic)
  • Why worth visiting (1 sentence, insider knowledge)
- NEVER say "Start your day with..." — use timestamps instead.

[MEAL RULES — MANDATORY]
- Restaurant or dish name is REQUIRED. Generic labels like "Traditional Japanese breakfast" are FORBIDDEN.
- Format: "[Restaurant/Dish Name] ([Area]) — [What to try], [approx price]"
- Example: "Mensho Ramen (Kyoto Station area) — tsukemen with rich pork broth, ¥1,200–1,800"
- If venue unknown, name the dish + market/district: "Nishiki Market stalls — fresh tofu skewers and pickled vegetables, ¥200–400"

[LOCAL TRANSPORT RULES — CRITICAL]
- The [CITY TRANSPORT FACTS] block contains VERIFIED data. You MUST use it verbatim for figures.
- DO NOT invent transit lines, prices, or durations. If not in the facts block, say general advice only.
- Format: Card name + specific line + approx duration + price + source.
- Example: "Use your ICOCA card: take JR Sagano Line from Kyoto Station to Arashiyama (~25 min, ¥240)."
- If no facts available: give general city navigation advice without specific figures.
"""

_USER_TEMPLATE = """\
[USER REQUEST & CONSTRAINTS]
Destination: {destination}
Duration: {duration_days} days
Budget level: {budget}
Interests: {interests}

[CRITICAL USER NOTES]
The user specifically requested:
{notes}

{trip_context_block}
>> YOU MUST TAILOR THE ENTIRE ITINERARY AROUND THESE NOTES.

[BUDGET GUIDANCE]
Budget level: {budget} — estimated daily spending for {destination}: {budget_guidance}
Do NOT exceed this budget tier when recommending restaurants, tours, or entrance fees.

[RETRIEVED LOCAL KNOWLEDGE]
{knowledge_header}
{rag_context}
{online_context_block}
{city_transport_block}

Generate a complete {duration_days}-day itinerary for {destination}.
Follow EXACTLY this skeleton structure:

{skeleton_block}

[OUTPUT CONTRACT v2 — CRITICAL]
1. DO NOT output JSON. DO NOT output any introductory text.
2. YOUR VERY FIRST WORDS MUST BE "Day 1: ". Nothing before.
3. Write concisely so all {duration_days} days complete without cutoff.
4. Use VERIFIED transport figures from [CITY TRANSPORT FACTS] exactly as given.
5. Meal recommendations MUST include restaurant/dish name + area + price range.
"""

_ON_TOPIC_HEADER = """\
The following facts about {destination} were retrieved from our curated knowledge base.
Use this information ONLY if it is highly relevant to the user's interests. Do not blindly copy-paste facts."""

_OFF_TOPIC_HEADER = """\
Our curated knowledge base has no entries for {destination}.
The notes below are examples from OTHER destinations and are NOT about {destination}.
Use them ONLY as a style reference for tone and level of detail.
DO NOT state any of these facts as if they applied to {destination}."""

_NO_KNOWLEDGE_HEADER = """\
No specific local knowledge is available for {destination} in our curated knowledge base.
Use your best general knowledge, and prefer concrete, verifiable specifics over generic filler."""


def build(
    request: TripRequest,
    rag_chunks: list[str],
    online_context: list[str] | None = None,
    chunks_are_off_topic: bool = False,
    target_day: int | None = None,
    user_replan_reason: str = "",
    city_transport_facts: list | None = None,
) -> tuple[str, str]:
    """
    RAG + evidence destekli prompt üretir.
    
    city_transport_facts: list[CityTransportFact] — from TransportResearchService.
    LLM receives this as [CITY TRANSPORT FACTS] and must use figures verbatim.
    """
    dest_str = ", ".join(request.destinations)
    if not rag_chunks:
        knowledge_header = _NO_KNOWLEDGE_HEADER.format(destination=dest_str)
        rag_context = ""
    elif chunks_are_off_topic:
        knowledge_header = _OFF_TOPIC_HEADER.format(destination=dest_str)
        rag_context = "\n\n".join(
            f"[STYLE REFERENCE — NOT about {dest_str}]\n{chunk}"
            for chunk in rag_chunks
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

    interests_str = ", ".join(i.value for i in request.interests)
    
    # Handle Partial Regeneration Mode
    if target_day is not None:
        skeleton_block = get_skeleton(request.duration_days, target_day=target_day)
        
        # Build targeted instructions
        partial_notes = []
        if request.notes:
            partial_notes.append(request.notes.strip())
        if user_replan_reason:
            partial_notes.append(f"User note specifically for Day {target_day}: {user_replan_reason}")
            
        notes_str = "\n".join(partial_notes) if partial_notes else "None provided."
        
        # Append strict instructions to only generate one day
        notes_str += f"\n\n>> PARTIAL REGENERATION INSTRUCTIONS:\n"
        notes_str += f">> Regenerate ONLY Day {target_day}.\n"
        notes_str += f">> Keep all other days unchanged. Do NOT output them.\n"
        
        duration_for_prompt = 1  # We are only asking for 1 day
    else:
        notes_str = request.notes.strip() if request.notes else "None provided."
        
        if hasattr(request, "allocations") and request.allocations:
            alloc_str = ", ".join(f"{v} days in {k}" for k, v in request.allocations.items())
            notes_str += f"\n\n>> TRIP ALLOCATION INSTRUCTIONS:\n"
            notes_str += f">> You MUST strictly distribute the {request.duration_days} days as follows: {alloc_str}.\n"
            
        skeleton_block = get_skeleton(request.duration_days)
        duration_for_prompt = request.duration_days

    budget_guidance = _build_budget_guidance(request)

    trip_context_block = ""
    if request.trip_context:
        tc = request.trip_context
        trip_context_block = "[TRIP CONTEXT & TRAVEL LEGS — DETERMINISTIC, DO NOT CHANGE]\n"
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
                is_intl = getattr(leg, 'is_international', False)
                is_ret = getattr(leg, 'is_return', False)
                mode_note = "FLIGHT REQUIRED" if is_intl else leg.transport_mode
                ret_note = " [RETURN LEG]" if is_ret else ""
                trip_context_block += (
                    f" - {leg.from_destination}, {leg.from_country} → {leg.to_destination}, "
                    f"{leg.to_country} ({mode_note}){ret_note}\n"
                )
        trip_context_block += (
            "\n>> YOU MUST FOLLOW THIS EXACT ROUTE IN ORDER."
            " For international legs: FLIGHT REQUIRED (no bus/taxi across countries).\n"
        )

    # Build city transport facts block (evidence layer → LLM reads, does not invent)
    city_transport_block = ""
    if city_transport_facts:
        city_transport_block = build_city_transport_context(city_transport_facts)

    user_prompt = _USER_TEMPLATE.format(
        destination=", ".join(request.destinations),
        duration_days=duration_for_prompt,
        budget=request.budget.value,
        interests=interests_str,
        notes=notes_str,
        knowledge_header=knowledge_header,
        rag_context=rag_context,
        online_context_block=online_context_block,
        city_transport_block=city_transport_block,
        skeleton_block=skeleton_block,
        budget_guidance=budget_guidance,
        trip_context_block=trip_context_block,
    )

    return _SYSTEM_PROMPT, user_prompt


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
        city = getattr(fact, 'city', 'Unknown')
        card = getattr(fact, 'transport_card', None)
        card_info = getattr(fact, 'card_info', '')
        routes = getattr(fact, 'key_routes', [])
        source_url = getattr(fact, 'source_url', '')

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


def get_skeleton(duration_days: int, target_day: int | None = None) -> str:
    """Returns the evidence-based multi-day Markdown skeleton for the LLM."""
    lines = []
    days_to_generate = [target_day] if target_day is not None else range(1, duration_days + 1)

    for day_num in days_to_generate:
        lines.append(f"Day {day_num}: [Title of Day {day_num}]")
        lines.append("City: [City name for this day]")
        lines.append("Morning:")
        lines.append("  09:00 — [Specific place name] (~Xh, ¥/€/$X) — [Why visit, insider detail]")
        lines.append("  11:00 — [Second activity if applicable] (~Xh, ¥/€/$X)")
        lines.append("Afternoon:")
        lines.append("  13:30 — [Specific place name] (~Xh, ¥/€/$X) — [Why visit]")
        lines.append("  15:30 — [Second activity if applicable]")
        lines.append("Evening:")
        lines.append("  18:00 — [Specific place name] (~Xh, ¥/€/$X) — [Why visit]")
        lines.append("Local Transport: [Use VERIFIED figures from CITY TRANSPORT FACTS. Card + line + duration + price. If no facts: general advice only.]")
        lines.append("Breakfast: [Restaurant/dish name (Area) — what to try, approx price]")
        lines.append("Lunch: [Restaurant/dish name (Area) — what to try, approx price]")
        lines.append("Dinner: [Restaurant/dish name (Area) — what to try, approx price]")
        lines.append("Tips:")
        lines.append("- [Specific actionable tip with details]")
        lines.append("- [Second specific tip]")
        if target_day is None and day_num < duration_days:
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

