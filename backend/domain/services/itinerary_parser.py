"""
Domain service: ItineraryParser.

Pure function — no I/O, no external dependencies (only stdlib + pydantic for validation).

Parsing strategy (approved in architecture review):
  1. PRIMARY:  Parse raw LLM text as JSON → validate with Pydantic schema.
  2. FALLBACK: If JSON extraction fails, apply regex section-marker parsing.
  3. LAST RESORT: Return a single-day itinerary with the raw text in the description.

This layered approach gives JSON reliability while degrading gracefully on
smaller models that occasionally produce malformed JSON.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from backend.domain.models.itinerary import (
    ActivityBlock,
    Day,
    Itinerary,
    MealSuggestion,
)
from backend.domain.models.trip_request import BudgetLevel, TripRequest

logger = logging.getLogger(__name__)


# ── Pydantic validation schemas (internal — not exposed as API DTOs) ────────────


class _ActivitySchema(BaseModel):
    description: str = ""
    location: str = ""
    city: str = ""
    why_recommended: str = ""
    duration_estimate: str = ""
    cost_estimate: str = ""
    reservation_needed: bool = False
    transport_suggestion: str = ""
    lat: float | None = None
    lon: float | None = None

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        low = v.lower()
        if any(r in low for r in ["i'm sorry", "i cannot", "i apologize", "as an ai"]):
            raise ValueError(f"Refusal text detected in description: {v}")
        return v


class _MealsSchema(BaseModel):
    breakfast: str = ""
    lunch: str = ""
    dinner: str = ""
    breakfast_venue: str = ""
    lunch_venue: str = ""
    dinner_venue: str = ""
    breakfast_city: str = ""
    lunch_city: str = ""
    dinner_city: str = ""
    breakfast_lat: float | None = None
    breakfast_lon: float | None = None
    lunch_lat: float | None = None
    lunch_lon: float | None = None
    dinner_lat: float | None = None
    dinner_lon: float | None = None


class _DaySchema(BaseModel):
    day_number: int
    title: str = ""
    morning: _ActivitySchema = Field(default_factory=_ActivitySchema)
    afternoon: _ActivitySchema = Field(default_factory=_ActivitySchema)
    evening: _ActivitySchema = Field(default_factory=_ActivitySchema)
    local_transport: str = ""  # Intra-city transport (LLM prose from evidence)
    meals: _MealsSchema = Field(default_factory=_MealsSchema)
    budget_estimate: str = "medium"
    tips: list[str] = Field(default_factory=list)

    @field_validator("budget_estimate")
    @classmethod
    def normalize_budget(cls, v: str) -> str:
        valid = {"low", "medium", "high", "luxury"}
        normalized = v.lower().strip()
        return normalized if normalized in valid else "medium"

    @field_validator("tips")
    @classmethod
    def ensure_two_tips(cls, v: list[str]) -> list[str]:
        # Pad or trim to ensure exactly 2 tips
        while len(v) < 2:
            v.append("")
        return v[:2]


class _ItinerarySchema(BaseModel):
    days: list[_DaySchema]


# ── Public parse function ───────────────────────────────────────────────────────


def get_json_schema() -> dict[str, Any]:
    """Return the JSON schema for the itinerary structure, to be used in LLM tools."""
    activity_schema = {
        "type": "object",
        "properties": {
            "description": {"type": "string", "default": ""},
            "location": {"type": "string", "default": ""},
            "city": {"type": "string", "default": ""},
            "lat": {"type": "number", "nullable": True},
            "lon": {"type": "number", "nullable": True},
            "why_recommended": {"type": "string", "default": ""},
            "duration_estimate": {"type": "string", "default": ""},
            "cost_estimate": {"type": "string", "default": ""},
            "reservation_needed": {"type": "boolean", "default": False},
            "transport_suggestion": {"type": "string", "default": ""},
        },
    }

    return {
        "type": "object",
        "properties": {
            "days": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "day_number": {"type": "integer"},
                        "title": {"type": "string", "default": ""},
                        "morning": activity_schema,
                        "afternoon": activity_schema,
                        "evening": activity_schema,
                        "meals": {
                            "type": "object",
                            "properties": {
                                "breakfast": {"type": "string", "default": ""},
                                "lunch": {"type": "string", "default": ""},
                                "dinner": {"type": "string", "default": ""},
                                "breakfast_venue": {"type": "string", "default": ""},
                                "lunch_venue": {"type": "string", "default": ""},
                                "dinner_venue": {"type": "string", "default": ""},
                                "breakfast_city": {"type": "string", "default": ""},
                                "lunch_city": {"type": "string", "default": ""},
                                "dinner_city": {"type": "string", "default": ""},
                                "breakfast_lat": {"type": "number", "nullable": True},
                                "breakfast_lon": {"type": "number", "nullable": True},
                                "lunch_lat": {"type": "number", "nullable": True},
                                "lunch_lon": {"type": "number", "nullable": True},
                                "dinner_lat": {"type": "number", "nullable": True},
                                "dinner_lon": {"type": "number", "nullable": True},
                            },
                        },
                        "budget_estimate": {"type": "string", "default": "medium"},
                        "tips": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["day_number"],
                },
            }
        },
        "required": ["days"],
    }


def parse(
    raw_response: str,
    trip_request: TripRequest,
    model_used: str,
    day_to_city: dict[int, str] | None = None,
    expected_days: int | None = None,
) -> Itinerary:
    """
    Parse the LLM's raw text output into an Itinerary domain model.

    Attempts JSON parsing first, falls back to regex, then returns a
    best-effort single-day itinerary if all else fails.
    """
    actual_expected_days = expected_days if expected_days is not None else trip_request.duration_days
    # --- Diagnostic Logging ---
    logger.info("=== DIAGNOSTIC: RAW LLM RESPONSE ===")
    logger.info("Response length: %d characters", len(raw_response))
    if len(raw_response) > 2000:
        logger.info("First 1000 chars:\n%s", raw_response[:1000])
        logger.info("...\nLast 1000 chars:\n%s", raw_response[-1000:])
    else:
        logger.info("Full response:\n%s", raw_response)
    
    is_truncated_heuristic = not raw_response.rstrip().endswith("}")
    logger.info("Ends with '}': %s", not is_truncated_heuristic)
    logger.info("====================================")

    # --- Early refusal detection ---
    # If the LLM output is very short and contains refusal phrases, fail immediately
    # rather than wasting a repair cycle on garbage output.
    stripped = raw_response.strip()
    _REFUSAL_PHRASES = [
        "i'm sorry",
        "i cannot",
        "i can't",
        "i apologize",
        "as an ai",
        "not able to assist",
        "unable to assist",
    ]
    if len(stripped) < 300 and any(p in stripped.lower() for p in _REFUSAL_PHRASES):
        logger.error("LLM refusal detected. Raw output: %r", stripped[:200])
        raise ValueError(
            "The language model returned a conversational refusal instead of generating the requested itinerary."
        )

    days = _try_json_parse(raw_response, day_to_city, actual_expected_days) or _try_regex_parse(
        raw_response, actual_expected_days, day_to_city
    )

    if not days:
        logger.error(
            "All parsing strategies failed. Raw output: %r", raw_response[:500]
        )
        raise ValueError(
            "Failed to parse the generated itinerary into a structured format."
        )

    return Itinerary(
        trip_request=trip_request,
        days=days,
        model_used=model_used,
        raw_response=raw_response,
    )


# ── Strategy 1: JSON parse + Pydantic validation ───────────────────────────────


def _attempt_truncation_recovery(text: str) -> str | None:
    """
    Try to repair a JSON string that was cut off mid-output by the token budget.
    Strategy:
      1. Find the deepest valid partial JSON prefix.
      2. Close any open arrays/objects in reverse stack order.
      3. Return the repaired string, or None if recovery is not feasible.
    """
    # Locate the start of the JSON object
    start = text.find("{")
    if start == -1:
        return None

    fragment = text[start:]

    # Walk the fragment and track open brackets/braces
    stack: list[str] = []
    in_string = False
    escape_next = False
    last_safe_pos = 0  # last position where stack depth == 1 (inside root object)

    for i, ch in enumerate(fragment):
        if escape_next:
            escape_next = False
            continue
        if ch == "\\" and in_string:
            escape_next = True
            continue
        if ch == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
                if len(stack) == 0:
                    last_safe_pos = i + 1
            else:
                # Mismatched bracket — truncate here and close
                fragment = fragment[:i]
                break

    if not stack:
        # Already balanced — return as-is
        return fragment

    # Fragment is truncated — try to close it cleanly
    # Strip trailing incomplete string / key-value pair
    # Remove trailing comma (common before truncation)
    trimmed = fragment.rstrip()
    if trimmed.endswith(","):
        trimmed = trimmed[:-1]

    # Also strip dangling partial string (unclosed quote)
    if in_string or trimmed.count('"') % 2 != 0:
        last_quote = trimmed.rfind('"')
        if last_quote != -1:
            trimmed = trimmed[:last_quote]

    # Re-strip trailing comma after string removal
    trimmed = trimmed.rstrip().rstrip(",")

    # Close all open structures
    closing = "".join(reversed(stack))
    recovered = trimmed + closing

    logger.warning(
        "Truncation recovery: closed %d open bracket(s). Fragment length: %d → %d",
        len(stack),
        len(fragment),
        len(recovered),
    )
    return recovered


def _try_json_parse(raw: str, day_to_city: dict[int, str] | None, expected_days: int) -> list[Day] | None:
    """Extract JSON from the response and validate against the schema."""
    json_str = _extract_json_block(raw)
    if not json_str:
        return None

    try:
        data: dict[str, Any] = json.loads(json_str)
        schema = _ItinerarySchema.model_validate(data)
        if len(schema.days) < expected_days:
            logger.warning("JSON parse succeeded but days are incomplete (%d < %d)", len(schema.days), expected_days)
            return None
        return [_schema_day_to_domain(d, day_to_city) for d in schema.days]
    except (json.JSONDecodeError, ValidationError) as exc:
        logger.warning("JSON parse failed: %s — attempting truncation recovery", exc)
        # Second attempt: try to recover from truncation
        recovered = _attempt_truncation_recovery(json_str)
        if recovered and recovered != json_str:
            try:
                data = json.loads(recovered)
                schema = _ItinerarySchema.model_validate(data)
                if len(schema.days) < expected_days:
                    logger.warning("Truncation recovery parsed but days are incomplete (%d < %d)", len(schema.days), expected_days)
                    return None
                logger.info("Truncation recovery succeeded — parsed %d days.", len(schema.days))
                return [_schema_day_to_domain(d, day_to_city) for d in schema.days]
            except (json.JSONDecodeError, ValidationError) as exc2:
                logger.warning("Truncation recovery also failed: %s", exc2)
        return None


def _extract_json_block(text: str) -> str | None:
    """
    Locate the JSON object in the response.
    Handles:
      - Markdown fences  (```json ... ``` or ``` ... ```)
      - Inline fence-less JSON
      - Responses with preamble/postamble text around the JSON
    """
    # 1. Markdown fences — multi-line (most reliable when present)
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence_match:
        return fence_match.group(1)

    # 2. Fence without closing ticks (truncated)
    fence_open = re.search(r"```(?:json)?\s*(\{.*)", text, re.DOTALL)
    if fence_open:
        candidate = fence_open.group(1).rstrip().rstrip("`").strip()
        if candidate.startswith("{"):
            return candidate

    # 3. Raw JSON object: greedy from first { to last }
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        return brace_match.group(0)

    # 4. Truncated raw JSON — starts with { but no closing }
    first_brace = text.find("{")
    if first_brace != -1:
        return text[first_brace:]  # pass to truncation recovery

    return None


def _schema_day_to_domain(
    d: _DaySchema, day_to_city: dict[int, str] | None = None
) -> Day:
    """Map validated Pydantic day schema to the domain Day entity."""

    # 1. Deterministic city allocation
    expected_city = ""
    if day_to_city and d.day_number in day_to_city:
        expected_city = day_to_city[d.day_number]

    raw_title = (d.title or "").strip()
    if (
        not raw_title
        or raw_title.startswith("[")
        or "title of day" in raw_title.lower()
        or "title not provided" in raw_title.lower()
    ):
        raw_title = (
            f"{expected_city} Highlights & Discovery"
            if expected_city
            else f"Day {d.day_number} Highlights"
        )

    return Day(
        day_number=d.day_number,
        title=raw_title,
        city=expected_city,
        morning=ActivityBlock(
            description=d.morning.description,
            location=d.morning.location,
            why_recommended=d.morning.why_recommended,
            duration_estimate=d.morning.duration_estimate,
            cost_estimate=d.morning.cost_estimate,
            reservation_needed=d.morning.reservation_needed,
            transport_suggestion=d.morning.transport_suggestion,
            city=d.morning.city,
            lat=d.morning.lat,
            lon=d.morning.lon,
        ),
        afternoon=ActivityBlock(
            description=d.afternoon.description,
            location=d.afternoon.location,
            why_recommended=d.afternoon.why_recommended,
            duration_estimate=d.afternoon.duration_estimate,
            cost_estimate=d.afternoon.cost_estimate,
            reservation_needed=d.afternoon.reservation_needed,
            transport_suggestion=d.afternoon.transport_suggestion,
            city=d.afternoon.city,
            lat=d.afternoon.lat,
            lon=d.afternoon.lon,
        ),
        evening=ActivityBlock(
            description=d.evening.description,
            location=d.evening.location,
            why_recommended=d.evening.why_recommended,
            duration_estimate=d.evening.duration_estimate,
            cost_estimate=d.evening.cost_estimate,
            reservation_needed=d.evening.reservation_needed,
            transport_suggestion=d.evening.transport_suggestion,
            city=d.evening.city,
            lat=d.evening.lat,
            lon=d.evening.lon,
        ),
        local_transport=d.local_transport,
        meals=MealSuggestion(
            d.meals.breakfast,
            d.meals.lunch,
            d.meals.dinner,
            d.meals.breakfast_venue,
            d.meals.lunch_venue,
            d.meals.dinner_venue,
            d.meals.breakfast_city,
            d.meals.lunch_city,
            d.meals.dinner_city,
            d.meals.breakfast_lat,
            d.meals.breakfast_lon,
            d.meals.lunch_lat,
            d.meals.lunch_lon,
            d.meals.dinner_lat,
            d.meals.dinner_lon,
        ),
        budget_estimate=BudgetLevel(d.budget_estimate),
        tips=d.tips,
    )


# ── Strategy 2: Regex section-marker parsing ────────────────────────────────────

_DAY_PATTERN = re.compile(
    r"(?:^|\n)\s*(?:#{1,4}\s*)?\*?\*?Day\s+(\d+)\*?\*?(?:[:\-\u2013.]|\s*\([^)]+\))?\s*([^\n]*\n.+?)(?=(?:\n\s*(?:#{1,4}\s*)?\*?\*?Day\s+\d+\b)|\Z)",
    re.DOTALL | re.IGNORECASE,
)
# An empty heading ("Local Transport:" with nothing after it) must not take the next
# heading as its content; that used to drop the meal that followed.
_NOT_EMPTY_SECTION = (
    r"(?!\*{0,2}(?:\s*\([^)]+\)|\s*\d{1,2}[:.]\d{2})?[ \t:\-\u2013*]*\n[\s\-*#]*"
    r"(?:City|Morning|Afternoon|Evening|Local Transport|Transport|Transit|Breakfast|Lunch|Dinner|Tips?)\b"
    r"\*{0,2}(?:\s*\([^)]+\)|\s*\d{1,2}[:.]\d{2})?\s*[:\-\u2013])"
)
_SECTION_PATTERN = re.compile(
    r"(?:^|\n)\s*(?:[-*]\s*)?(?:#{1,4}\s*)?\*?\*?(City|Morning|Afternoon|Evening|Local Transport|Transport|Transit|Breakfast|Lunch|Dinner|Tips?)"
    + _NOT_EMPTY_SECTION
    + r"\*?\*?(?:(?:\s*\([^)]+\))?|(?:\s*\d{1,2}[:.]\d{2})?)\s*[:\-\u2013]?\s*(.+?)(?=(?:\n\s*(?:[-*]\s*)?(?:#{1,4}\s*)?\*?\*?(?:City|Morning|Afternoon|Evening|Local Transport|Transport|Transit|Breakfast|Lunch|Dinner|Tips?)\*?\*?(?:(?:\s*\([^)]+\))?|(?:\s*\d{1,2}[:.]\d{2})?)\s*[:\-\u2013]?)|\Z)",
    re.DOTALL | re.IGNORECASE,
)


def _try_regex_parse(
    raw: str, expected_days: int, day_to_city: dict[int, str] | None = None
) -> list[Day] | None:
    """Parse structured text using section markers as anchors."""
    day_matches = _DAY_PATTERN.findall(raw)
    if not day_matches:
        return None

    days: list[Day] = []
    for day_num_str, day_body in day_matches:
        sections = {
            m.group(1).lower().replace(" ", "_"): m.group(2).strip()
            for m in _SECTION_PATTERN.finditer(day_body)
        }
        day_number_int = int(day_num_str)
        expected_city = ""
        if day_to_city and day_number_int in day_to_city:
            expected_city = day_to_city[day_number_int]

        # Extract clean title from the first line
        first_line = day_body.split("\n")[0].strip()
        clean_title = re.sub(r"^[\s#*\-–—:]+", "", first_line)
        clean_title = re.sub(r"^(?:Day\s+\d+\s*[:\-\u2013.]?\s*)", "", clean_title, flags=re.IGNORECASE).strip()

        day = Day(
            day_number=day_number_int,
            title=clean_title[:120]
            or (f"{expected_city} Highlights" if expected_city else f"Day {day_num_str}"),
            city=expected_city,
            morning=ActivityBlock(sections.get("morning", "")),
            afternoon=ActivityBlock(sections.get("afternoon", "")),
            evening=ActivityBlock(sections.get("evening", "")),
            local_transport=(
                sections.get("local_transport")
                or sections.get("transport")
                or sections.get("transit", "")
            ),
            meals=MealSuggestion(
                sections.get("breakfast", ""),
                sections.get("lunch", ""),
                sections.get("dinner", ""),
            ),
            budget_estimate=BudgetLevel.MEDIUM,
            tips=_extract_tips(sections.get("tips", sections.get("tip", ""))),
        )
        days.append(day)

    logger.info(
        "Regex parser extracted %d days (expected %d)", len(days), expected_days
    )
    return days if days else None


def _extract_tips(raw_tips: str) -> list[str]:
    lines = [line.strip("•- ").strip() for line in raw_tips.split("\n") if line.strip()]
    return (lines + ["", ""])[:2]
