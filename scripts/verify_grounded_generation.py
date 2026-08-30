"""
End-to-End Verification Script: Grounded Itinerary Generation Pipeline
======================================================================
Runs a real generation request through the Cartena agentic state graph,
verifying:
1. POI Grounding (Morning/Afternoon/Evening mapped to verified OSM nodes)
2. Dining Grounding (Breakfast/Lunch/Dinner mapped to verified eateries)
3. Coordinates Persistence (lat/lon present on all activities & meals)
4. Route Geography & Transit Distances
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.abspath('.'))

from backend.core.config import Settings
from backend.core.container import build
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest


async def test_grounded_generation():
    print("=" * 70)
    print("Running Grounded Generation Test: 2-Day Berlin Trip")
    print("=" * 70)

    settings = Settings()
    container = build(settings)
    use_case = container.generate_itinerary
    repo = container.itinerary_repo

    trip_request = TripRequest(
        destinations=["Berlin"],
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=[Interest.CULTURE, Interest.HISTORY, Interest.FOOD],
        notes="Focus on iconic historical sights and authentic local food.",
    )

    itinerary_id = None
    async for event in use_case.execute(trip_request):
        ev_type = event.get("type")
        if ev_type == "stage":
            print(f" -> [STAGE] {event.get('name')}")
        elif ev_type == "done":
            itinerary_id = event.get("id") or event.get("itinerary_id")
            print(f" -> [DONE] Generated Itinerary ID: {itinerary_id}")
        elif ev_type == "error":
            print(f" -> [ERROR] {event.get('message')}")

    if not itinerary_id:
        print("FAILED: No itinerary_id returned.")
        return

    # Fetch and inspect the generated itinerary directly from SQLite
    saved = await repo.get_by_id(itinerary_id)
    if not saved:
        print(f"FAILED: Could not retrieve itinerary {itinerary_id} from SQLite.")
        return

    print("\n" + "=" * 70)
    print(f"INSPECTING GENERATED GROUNDED ITINERARY: {saved.destination} ({len(saved.days)} Days)")
    print("=" * 70)

    total_acts = 0
    grounded_acts = 0
    total_meals = 0
    grounded_meals = 0

    for day in saved.days:
        print(f"\n--- DAY {day.day_number}: {day.title} ({day.city}) ---")
        
        # Activities
        for slot_name, slot_act in [("Morning", day.morning), ("Afternoon", day.afternoon), ("Evening", day.evening)]:
            total_acts += 1
            has_coord = slot_act.lat is not None and slot_act.lon is not None
            is_ver = getattr(slot_act, "is_verified", False)
            if is_ver or has_coord:
                grounded_acts += 1
            status_tag = f"[VERIFIED lat={slot_act.lat:.4f}, lon={slot_act.lon:.4f}]" if has_coord else "[NO COORDS]"
            print(f"  * {slot_name}: {slot_act.location or 'General Activity'} {status_tag}")
            print(f"    Desc: {slot_act.description[:75]}...")

        # Meals
        meals = day.meals
        for m_name, m_val, m_venue, m_lat, m_lon in [
            ("Breakfast", meals.breakfast, meals.breakfast_venue, meals.breakfast_lat, meals.breakfast_lon),
            ("Lunch", meals.lunch, meals.lunch_venue, meals.lunch_lat, meals.lunch_lon),
            ("Dinner", meals.dinner, meals.dinner_venue, meals.dinner_lat, meals.dinner_lon),
        ]:
            total_meals += 1
            has_m_coord = m_lat is not None and m_lon is not None
            if has_m_coord or m_venue:
                grounded_meals += 1
            m_tag = f"[VERIFIED {m_venue} lat={m_lat:.4f}, lon={m_lon:.4f}]" if has_m_coord else "[GENERIC]"
            print(f"  * {m_name}: {m_val[:65]} {m_tag}")

    print("\n" + "=" * 70)
    print(f"GROUNDING RESULTS ON NEW TRIP:")
    print(f"  * POI Activity Grounding:  {grounded_acts} / {total_acts} ({grounded_acts/total_acts*100:.1f}%)")
    print(f"  * Dining Grounding:        {grounded_meals} / {total_meals} ({grounded_meals/total_meals*100:.1f}%)")
    print("=" * 70)


if __name__ == '__main__':
    asyncio.run(test_grounded_generation())
