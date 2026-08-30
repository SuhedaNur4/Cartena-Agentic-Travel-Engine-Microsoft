"""
Integration Test: Pre-Phase-5 Validation Gate
=============================================
Tests 4 diverse multi-interest generation scenarios to enforce strict grounding,
coordinate mapping, category isolation, cost semantics, and zero-duplicate guarantees.
"""

import pytest
import re
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.validator import ItineraryValidator


def make_poi(name, cat, sub_cat, lat, lon, city, province):
    return NormalizedPOI(
        poi_id=f"{city}_{name}",
        name=name,
        category=cat,
        sub_category=sub_cat,
        latitude=lat,
        longitude=lon,
        province=province,
        city=city,
        district=city,
        formatted_address=f"{name}, {city}",
        canonical_place_id=f"{city.lower()}_place",
        business_status="OPERATIONAL",
        day=1
    )


@pytest.mark.parametrize(
    "scenario_name,city,interests,budget,pois,day",
    [
        # 1. Alaçatı (food + culture)
        (
            "Alaçatı (food + culture)",
            "Alaçatı",
            (Interest.FOOD, Interest.CULTURE),
            BudgetLevel.MEDIUM,
            [
                make_poi("Çeşme Museum", "culture", "activity", 38.3235, 26.3031, "Alaçatı", "İzmir"),
                make_poi("TAYU Beach of Palms", "nature", "activity", 38.2520, 26.3850, "Alaçatı", "İzmir"),
                make_poi("Bubi Sörf Okulu", "nature", "activity", 38.2511, 26.3843, "Alaçatı", "İzmir"),
                make_poi("Köşe Kahve", "food", "dining", 38.2847, 26.3750, "Alaçatı", "İzmir"),
                make_poi("leblebi meyhane", "food", "dining", 38.2847, 26.3738, "Alaçatı", "İzmir"),
                make_poi("Nort Cape Cafe", "food", "dining", 38.2848, 26.3751, "Alaçatı", "İzmir"),
            ],
            Day(
                day_number=1,
                title="Alaçatı Cultural Heritage & Aegean Cuisine",
                morning=ActivityBlock(
                    description="09:00 - 12:00 — Çeşme Museum (~3h, ~$5) — Explore archaeological artifacts at Çeşme Castle.",
                    cost_estimate="~$5"
                ),
                afternoon=ActivityBlock(
                    description="13:30 - 17:00 — TAYU Beach of Palms (Free) — Relax along the scenic Aegean palm coastline.",
                    cost_estimate="Free"
                ),
                evening=ActivityBlock(
                    description="18:30 - 21:00 — Bubi Sörf Okulu (~2.5h, ~$20) — Enjoy windsurfing lessons along the famous bay.",
                    cost_estimate="~$20"
                ),
                meals=MealSuggestion(
                    breakfast="Köşe Kahve (Kemalpaşa) — Traditional Turkish breakfast with Aegean jams and cheeses (~$8-$12/person)",
                    lunch="leblebi meyhane (Old Town) — Fresh local mezes and regional olive oil dishes (~$15-$20/person)",
                    dinner="Nort Cape Cafe (Bay Area) — Fresh Aegean seafood and grilled specialties (~$25-$35/person)"
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                city="Alaçatı"
            )
        ),
        # 2. İstanbul (culture + nightlife)
        (
            "İstanbul (culture + nightlife)",
            "İstanbul",
            (Interest.CULTURE, Interest.NIGHTLIFE),
            BudgetLevel.MEDIUM,
            [
                make_poi("Hagia Sophia", "culture", "activity", 41.0086, 28.9802, "İstanbul", "İstanbul"),
                make_poi("Topkapi Palace", "culture", "activity", 41.0115, 28.9833, "İstanbul", "İstanbul"),
                make_poi("Galata Tower", "culture", "activity", 41.0256, 28.9741, "İstanbul", "İstanbul"),
                make_poi("Van Kahvaltı Evi", "food", "dining", 41.0315, 28.9812, "İstanbul", "İstanbul"),
                make_poi("Pandeli Restaurant", "food", "dining", 41.0167, 28.9708, "İstanbul", "İstanbul"),
                make_poi("Lucca Bebek", "food", "dining", 41.0772, 29.0435, "İstanbul", "İstanbul"),
            ],
            Day(
                day_number=1,
                title="İstanbul Imperial Splendor & Bosphorus Evening",
                morning=ActivityBlock(
                    description="09:00 - 12:00 — Hagia Sophia (~2.5h, ~$25) — Marvel at Byzantine architecture and mosaics.",
                    cost_estimate="~$25"
                ),
                afternoon=ActivityBlock(
                    description="13:30 - 16:30 — Topkapi Palace (~3h, ~$30) — Discover the lavish Ottoman imperial courtyards.",
                    cost_estimate="~$30"
                ),
                evening=ActivityBlock(
                    description="18:00 - 21:00 — Galata Tower (~2h, ~$20) — Take in panoramic sunset views over the Golden Horn.",
                    cost_estimate="~$20"
                ),
                meals=MealSuggestion(
                    breakfast="Van Kahvaltı Evi (Cihangir) — Rich traditional breakfast spread (~$10-$15/person)",
                    lunch="Pandeli Restaurant (Spice Bazaar) — Classic Ottoman palace recipes (~$20-$30/person)",
                    dinner="Lucca Bebek (Bebek) — Vibrant evening bistro and cocktail lounge (~$35-$50/person)"
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                city="İstanbul"
            )
        ),
        # 3. Paris (culture + food)
        (
            "Paris (culture + food)",
            "Paris",
            (Interest.CULTURE, Interest.FOOD),
            BudgetLevel.MEDIUM,
            [
                make_poi("Louvre Museum", "culture", "activity", 48.8606, 2.3376, "Paris", "Île-de-France"),
                make_poi("Musée d'Orsay", "culture", "activity", 48.8599, 2.3265, "Paris", "Île-de-France"),
                make_poi("Sainte-Chapelle", "culture", "activity", 48.8554, 2.3450, "Paris", "Île-de-France"),
                make_poi("Du Pain et des Idées", "food", "dining", 48.8712, 2.3629, "Paris", "Île-de-France"),
                make_poi("Bouillon Chartier", "food", "dining", 48.8719, 2.3430, "Paris", "Île-de-France"),
                make_poi("Le Comptoir du Relais", "food", "dining", 48.8519, 2.3387, "Paris", "Île-de-France"),
            ],
            Day(
                day_number=1,
                title="Paris Masterpieces & Parisian Gastronomy",
                morning=ActivityBlock(
                    description="09:00 - 12:30 — Louvre Museum (~3.5h, ~$22) — Experience iconic masterpieces.",
                    cost_estimate="~$22"
                ),
                afternoon=ActivityBlock(
                    description="14:00 - 17:00 — Musée d'Orsay (~3h, ~$18) — Admire premier Impressionist works.",
                    cost_estimate="~$18"
                ),
                evening=ActivityBlock(
                    description="18:00 - 20:00 — Sainte-Chapelle (~1.5h, ~$15) — Gaze at 13th-century stained glass windows.",
                    cost_estimate="~$15"
                ),
                meals=MealSuggestion(
                    breakfast="Du Pain et des Idées (10th Arr) — Artisan escargot pastry & fresh croissants (~$6-$10/person)",
                    lunch="Bouillon Chartier (Grands Boulevards) — Traditional French bistro dishes (~$18-$25/person)",
                    dinner="Le Comptoir du Relais (Saint-Germain) — Gourmet seasonal Parisian bistro dinner (~$35-$50/person)"
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                city="Paris"
            )
        ),
        # 4. Antalya (nature + relaxation)
        (
            "Antalya (nature + relaxation)",
            "Antalya",
            (Interest.NATURE, Interest.RELAXATION),
            BudgetLevel.MEDIUM,
            [
                make_poi("Düden Waterfalls", "nature", "activity", 36.8524, 30.7844, "Antalya", "Antalya"),
                make_poi("Konyaaltı Beach", "nature", "activity", 36.8778, 30.6389, "Antalya", "Antalya"),
                make_poi("Tünektepe Cable Car", "nature", "activity", 36.8333, 30.5833, "Antalya", "Antalya"),
                make_poi("Börekçi Tevfik", "food", "dining", 36.8850, 30.7050, "Antalya", "Antalya"),
                make_poi("7 Mehmet", "food", "dining", 36.8820, 30.6650, "Antalya", "Antalya"),
                make_poi("Seraser Fine Dining", "food", "dining", 36.8840, 30.7060, "Antalya", "Antalya"),
            ],
            Day(
                day_number=1,
                title="Antalya Coastal Waterfalls & Mediterranean Beaches",
                morning=ActivityBlock(
                    description="09:00 - 12:00 — Düden Waterfalls (~2.5h, ~$3) — Watch cascading waterfalls drop into the sea.",
                    cost_estimate="~$3"
                ),
                afternoon=ActivityBlock(
                    description="13:30 - 17:00 — Konyaaltı Beach (Free) — Swim and relax along the turquoise pebble beach.",
                    cost_estimate="Free"
                ),
                evening=ActivityBlock(
                    description="18:00 - 20:30 — Tünektepe Cable Car (~2h, ~$10) — Ride to the mountaintop viewpoint.",
                    cost_estimate="~$10"
                ),
                meals=MealSuggestion(
                    breakfast="Börekçi Tevfik (Kaleiçi) — Crispy handmade Serpme Börek with Turkish tea (~$5-$8/person)",
                    lunch="7 Mehmet (Atatürk Parkı) — Famous Mediterranean mezes and grilled lamb (~$20-$30/person)",
                    dinner="Seraser Fine Dining (Old Town) — Elegant courtyard dining with fresh local seafood (~$35-$50/person)"
                ),
                budget_estimate=BudgetLevel.MEDIUM,
                city="Antalya"
            )
        )
    ]
)
def test_pre_phase5_validation_gate(scenario_name, city, interests, budget, pois, day):
    registry = POIRegistry(pois)
    request = TripRequest(
        destinations=(city,),
        duration_days=1,
        budget=budget,
        interests=interests,
        notes=""
    )
    itinerary = Itinerary(
        trip_request=request,
        days=[day],
        model_used="pre-phase-5-gate-test"
    )
    constraints = {
        "expected_days": 1,
        "poi_registry": registry
    }

    report = ItineraryValidator.validate(itinerary, constraints)
    day_res = itinerary.days[0]

    # 1. Hard constraint validation
    assert not report.is_repairable
    assert report.constraint_score >= 0.95

    # 2. Activity grounding & coordinates
    acts = [("Morning", day_res.morning), ("Afternoon", day_res.afternoon), ("Evening", day_res.evening)]
    for _, act in acts:
        matched = registry.lookup_by_name(act.location)
        assert matched is not None
        assert act.is_verified is True
        assert act.lat == matched.latitude
        assert act.lon == matched.longitude

    # 3. Dining grounding & coordinates
    meals = ["breakfast", "lunch", "dinner"]
    for m in meals:
        v_name = getattr(day_res.meals, f"{m}_venue")
        v_lat = getattr(day_res.meals, f"{m}_lat")
        v_lon = getattr(day_res.meals, f"{m}_lon")
        matched = registry.lookup_by_name(v_name)
        assert matched is not None
        assert matched.sub_category == "dining"
        assert v_lat == matched.latitude
        assert v_lon == matched.longitude

    # 4. Strict Activity vs Dining Separation
    dining_names_lower = {p.name.lower() for p in registry.filter_dining(1)}
    activity_names_lower = {p.name.lower() for p in registry.filter_activities(1)}
    assert all(act.location.lower() not in dining_names_lower for _, act in acts)
    assert all(getattr(day_res.meals, f"{m}_venue").lower() not in activity_names_lower for m in meals)

    # 5. Cost semantics
    assert all(act.cost_estimate in ("Free", "") or re.match(r'^~\$\d+(?:-\d+)?$', act.cost_estimate) for _, act in acts)
    assert all(bool(re.search(r'~\$\d+(?:-\d+)?(?:/person)?', getattr(day_res.meals, m))) for m in meals)

    # 6. Intraday uniqueness
    used_venues = [act.location for _, act in acts if act.location] + [getattr(day_res.meals, f"{m}_venue") for m in meals if getattr(day_res.meals, f"{m}_venue")]
    assert len(used_venues) == len(set(used_venues))
