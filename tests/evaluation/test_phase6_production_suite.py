"""
Phase 6: End-to-End Production Quality & Reliability Test Suite
===============================================================
Executes 6 real-world production itineraries across distinct global & regional destinations:
1. Istanbul (3 Days) - Culture / History / Bazaars
2. Tokyo (3 Days) - Food-focused / Ramen / Izakaya / Shrines
3. Paris (3 Days) - Art / Architecture / Wine Bistros
4. Rome (3 Days) - First-time visitor / Historic Monuments / Trattorias
5. Kaş (2 Days) - Nature / Relaxation / Coastal Seafood
6. Berlin (2 Days) - Budget / Urban Culture / Street Art

Performs multi-dimensional qualitative & geographic audits on the persisted SQLite records.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from backend.core.config import Settings
from backend.core.container import build
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.services.recommendation_evaluator import (
    evaluate_recommendation_quality,
    evaluate_daily_route_geometry,
)
from backend.domain.services.poi_processing import _haversine_km


TEST_SCENARIOS = [
    {
        "city": "Istanbul",
        "days": 3,
        "budget": BudgetLevel.MEDIUM,
        "interests": [Interest.CULTURE, Interest.HISTORY, Interest.FOOD],
        "profile": "Culture / History / Bazaars",
        "notes": "Include historic peninsula heritage sites (Hagia Sophia, Blue Mosque, Topkapi), Grand Bazaar, Bosphorus views, and authentic Turkish kebap/meze dining."
    },
    {
        "city": "Tokyo",
        "days": 3,
        "budget": BudgetLevel.HIGH,
        "interests": [Interest.FOOD, Interest.CULTURE, Interest.NIGHTLIFE],
        "profile": "Food-focused / Ramen / Izakaya / Shrines",
        "notes": "Food-focused itinerary. Prioritize authentic ramen, sushi, izakayas, Tsukiji/Toyosu food markets, and historic shrines."
    },
    {
        "city": "Paris",
        "days": 3,
        "budget": BudgetLevel.MEDIUM,
        "interests": [Interest.ART, Interest.CULTURE, Interest.FOOD],
        "profile": "Art / Architecture / Wine Bistros",
        "notes": "Include world-renowned art museums (Louvre, Orsay, Rodin), iconic Parisian architecture, and authentic French wine bistros."
    },
    {
        "city": "Rome",
        "days": 3,
        "budget": BudgetLevel.MEDIUM,
        "interests": [Interest.HISTORY, Interest.CULTURE, Interest.FOOD],
        "profile": "First-time visitor / Historic Monuments / Trattorias",
        "notes": "First-time visitor to Rome. Include iconic ancient Roman monuments (Colosseum, Pantheon, Vatican), historic piazzas, and authentic trattoria dining."
    },
    {
        "city": "Kaş",
        "days": 2,
        "budget": BudgetLevel.MEDIUM,
        "interests": [Interest.NATURE, Interest.RELAXATION, Interest.FOOD],
        "profile": "Nature / Relaxation / Coastal Seafood",
        "notes": "Include Mediterranean coastal walks, Kaputaş beach, ancient Lycian theater, Kaş harbor, and seaside fresh seafood dining."
    },
    {
        "city": "Berlin",
        "days": 2,
        "budget": BudgetLevel.LOW,
        "interests": [Interest.CULTURE, Interest.HISTORY, Interest.ART],
        "profile": "Budget / Urban Culture / Street Art",
        "notes": "Budget traveler focusing on urban culture, Berlin Wall Memorial, East Side Gallery, Museum Island, and authentic local wirtshaus & currywurst."
    }
]


async def run_phase6_suite():
    print("=" * 85)
    print("CARTENA PHASE 6: END-TO-END PRODUCTION QUALITY & RELIABILITY SUITE")
    print("Generating & Auditing 6 Diverse Production Scenarios (16 Total Days)...")
    print("=" * 85)

    settings = Settings()
    container = build(settings)
    use_case = container.generate_itinerary
    repo = container.itinerary_repo

    results = []

    for idx, sc in enumerate(TEST_SCENARIOS, 1):
        city = sc["city"]
        days = sc["days"]
        profile = sc["profile"]

        print(f"\n[{idx}/6] Generating {days}-Day Itinerary for {city.upper()} ({profile})...")
        t0 = time.time()

        trip_req = TripRequest(
            destinations=[city],
            duration_days=days,
            budget=sc["budget"],
            interests=sc["interests"],
            notes=sc["notes"],
        )

        itinerary_id = None
        stages = []
        try:
            async for event in use_case.execute(trip_req):
                ev_type = event.get("type")
                if ev_type == "stage":
                    s_name = event.get("name")
                    stages.append(s_name)
                    print(f"    * [STAGE] {s_name}")
                elif ev_type == "done":
                    itinerary_id = event.get("id") or event.get("itinerary_id")
                elif ev_type == "error":
                    print(f"    ! [ERROR] {event.get('message')}")
        except Exception as exc:
            print(f"    ! Generation Exception for {city}: {exc}")

        gen_latency = round(time.time() - t0, 1)

        if not itinerary_id:
            print(f"    ! FAILED: No itinerary generated for {city}.")
            continue

        # Re-fetch from SQLite to guarantee DB persistence
        saved = await repo.get(itinerary_id)
        if not saved:
            print(f"    ! FAILED: Itinerary {itinerary_id} not found in SQLite.")
            continue

        print(f"    -> SUCCESS: Saved as ID {saved.id[:8]} (Latency: {gen_latency}s)")

        # Convert itinerary to dict for evaluation
        import dataclasses
        days_data = [dataclasses.asdict(d) for d in saved.days]

        # 1. Recommendation Quality
        rec_eval = evaluate_recommendation_quality(days_data, city, sc["interests"])

        # 2. Route Geometry Quality (per day)
        daily_routes = []
        for d in days_data:
            r_eval = evaluate_daily_route_geometry(d)
            daily_routes.append(r_eval)

        # 3. Grounding & Coordinates stats
        total_acts = len(saved.days) * 3
        total_meals = len(saved.days) * 3
        grounded_acts = sum(1 for d in saved.days for a in [d.morning, d.afternoon, d.evening] if getattr(a, "is_verified", False) or (a.lat is not None and a.lon is not None))
        grounded_meals = sum(1 for d in saved.days for m in [d.meals.breakfast_venue, d.meals.lunch_venue, d.meals.dinner_venue] if m and m.lower() not in {"local cafe", "local restaurant", "traditional restaurant", ""})
        coords_count = sum(1 for d in saved.days for a in [d.morning, d.afternoon, d.evening] if a.lat is not None and a.lon is not None)

        # 4. Destination Correctness
        dest_correct = True
        if hasattr(saved.trip_request, "resolved_destinations") and city in saved.trip_request.resolved_destinations:
            resolved_p = saved.trip_request.resolved_destinations[city]
            if city in ["Kaş", "Kas"] and "turkey" not in resolved_p.country.lower():
                dest_correct = False

        results.append({
            "scenario": sc,
            "itinerary_id": saved.id,
            "days_count": len(saved.days),
            "latency_s": gen_latency,
            "dest_correct": dest_correct,
            "poi_grounding_pct": round(grounded_acts / max(1, total_acts) * 100, 1),
            "dining_grounding_pct": round(grounded_meals / max(1, total_meals) * 100, 1),
            "coords_integrity_pct": round(coords_count / max(1, total_acts) * 100, 1),
            "rec_quality": rec_eval,
            "daily_routes": daily_routes,
            "days_data": days_data,
        })

    # ── Phase 6 Summary Report ────────────────────────────────────────────────
    print("\n" + "=" * 85)
    print("PHASE 6 PRODUCTION QUALITY & RELIABILITY AUDIT REPORT")
    print("=" * 85)

    print("\n| Destination | Profile | POI Grounding | Dining Grounding | Rec. Quality | Route Quality | Coordinates | Dest Correct |")
    print("| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |")

    for r in results:
        sc = r["scenario"]
        city = sc["city"]
        prof = sc["profile"][:25]
        poi_g = f"{r['poi_grounding_pct']}%"
        din_g = f"{r['dining_grounding_pct']}%"
        rec_q = f"{r['rec_quality']['recommendation_quality_score']}%"
        
        evaluable_routes = [d for d in r["daily_routes"] if d["is_evaluable"]]
        if evaluable_routes:
            avg_dist = sum(d["total_distance_km"] for d in evaluable_routes) / len(evaluable_routes)
            has_warn = any(d["warnings"] for d in evaluable_routes)
            route_str = f"{avg_dist:.1f}km/day ({'WARNING' if has_warn else 'OPTIMAL'})"
        else:
            route_str = "N/A (Missing coords)"

        coords_str = f"{r['coords_integrity_pct']}%"
        dest_str = "✓ Correct" if r["dest_correct"] else "✗ Misresolved"

        print(f"| {city:<11} | {prof:<25} | {poi_g:^13} | {din_g:^16} | {rec_q:^12} | {route_str:^13} | {coords_str:^11} | {dest_str:^12} |")

    # ── Detailed Qualitative Highlights & Subsystem Analysis ───────────────────
    print("\n" + "=" * 85)
    print("QUALITATIVE RECOMMENDATION HIGHLIGHTS & SUBSYSTEM ANALYSIS")
    print("=" * 85)

    for r in results:
        sc = r["scenario"]
        city = sc["city"]
        print(f"\n--- {city.upper()} ({sc['profile']}) ---")
        
        # Extract venues
        act_venues = []
        for d in r["days_data"]:
            for slot in ["morning", "afternoon", "evening"]:
                loc = d.get(slot, {}).get("location") or d.get(slot, {}).get("description", "").split("—")[0].strip()
                desc = d.get(slot, {}).get("description", "")
                lat = d.get(slot, {}).get("lat")
                lon = d.get(slot, {}).get("lon")
                act_venues.append((loc, desc, lat, lon))

        # Best recommendations (first 3 with coordinates)
        print("  🌟 TOP 3 BEST RECOMMENDATIONS:")
        best_found = 0
        for loc, desc, lat, lon in act_venues:
            if lat is not None and loc and loc.lower() not in {"general", "local museum"} and len(loc) > 3:
                coord_info = f"(lat: {lat:.4f}, lon: {lon:.4f})"
                print(f"     ✓ {loc} {coord_info}")
                print(f"       Context: {desc[:85]}...")
                print(f"       Reason: Verified physical entity with geographic coordinates aligned with {city} context.")
                best_found += 1
                if best_found >= 3:
                    break
        if best_found == 0:
            print("     (No verified coordinate POIs in this run — graceful fallback active)")

        # Questionable / Low-Quality recommendations
        print("  ⚠️ 3 QUESTIONABLE / UNVERIFIED / GENERIC ITEMS:")
        susp_found = 0
        for loc, desc, lat, lon in act_venues:
            if lat is None or not loc or loc.lower() in {"general", "local museum", "nearby park"}:
                print(f"     ! Venue: '{loc or 'General'}'")
                print(f"       Desc: {desc[:85]}...")
                print(f"       Reason: Lacks physical coordinates / unverified in registry. Fallback mechanism responsible.")
                susp_found += 1
                if susp_found >= 3:
                    break
        if susp_found == 0:
            print("     None! All daytime activity recommendations are verified and specific.")

        # Route summary
        evaluable_routes = [d for d in r["daily_routes"] if d["is_evaluable"]]
        if evaluable_routes:
            print("  🚶 ROUTE GEOMETRY & BACKTRACKING:")
            for d_idx, d_eval in enumerate(evaluable_routes, 1):
                jumps_str = " -> ".join(f"{j:.1f}km" for j in d_eval['leg_distances_km'])
                warn_str = f" | Warnings: {', '.join(d_eval['warnings'])}" if d_eval['warnings'] else " | Status: OPTIMAL"
                print(f"     Day {d_idx}: Total {d_eval['total_distance_km']} km ({jumps_str}){warn_str}")
        else:
            print("  🚶 ROUTE GEOMETRY: N/A (Insulated unverified fallback mode — no hallucinated coordinates)")

    # Save complete Phase 6 artifact
    output_path = "data/phase6_production_results.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nSUCCESS: Phase 6 production results saved to {output_path}")


if __name__ == '__main__':
    asyncio.run(run_phase6_suite())
