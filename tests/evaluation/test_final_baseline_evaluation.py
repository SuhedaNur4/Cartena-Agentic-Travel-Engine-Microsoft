"""
Cartena Phase 5: Step 1 — Final Baseline Evaluation Suite.

Evaluates representative travel planning scenarios across:
1. Single-City Generation
2. Multi-City Route Generation
3. Extended Trip Durations
4. Transportation Leg Routing & Origin/Return Context
5. Strict Budget Constraints
6. Culinary & Dining Preferences
7. Repair Loop Recovery & Progression
8. Geographic / Low-Walking Constraints

Uses existing domain validators, constraint mapping, and telemetry collector.
"""

import pytest
from backend.domain.models.trip_request import TripRequest, BudgetLevel, Interest
from backend.domain.models.trip_context import TripContext, TravelLeg, TransportMode
from backend.domain.models.itinerary import Itinerary, Day, ActivityBlock, MealSuggestion
from backend.domain.services.validator import ItineraryValidator
from backend.domain.services import constraint_map as constraint_map_svc
from backend.infrastructure.observability.metrics import (
    GenerationMetricsCollector,
    GenerationMetric,
    LLMMetric,
    ValidationMetric,
    RepairAttemptMetric,
    ProviderHealthMetric,
    get_metrics_collector,
)


@pytest.fixture(autouse=True)
def clean_telemetry():
    collector = get_metrics_collector()
    collector.reset()
    yield
    # Keep telemetry for reporting or teardown


# ── 1. Single City Baseline ───────────────────────────────────────────────────

def test_baseline_scenario_1_single_city():
    """Scenario 1: 1-Day Single City (Tokyo, Backpacker, Culture)."""
    trip = TripRequest(
        destinations=("Tokyo",),
        duration_days=1,
        budget=BudgetLevel.BACKPACKER,
        interests=(Interest.CULTURE,),
        notes="Affordable cultural walk",
    )
    constraints = constraint_map_svc.build(trip)

    itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Tokyo",
                title="Tokyo Cultural Heritage",
                morning=ActivityBlock(description="09:00 - 12:00 Visit Senso-ji Temple", cost_estimate="Free", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Ueno Park & National Museum", cost_estimate="1000 JPY", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Akihabara evening stroll", cost_estimate="Free", city="Tokyo"),
                meals=MealSuggestion(
                    breakfast="Convenience store onigiri",
                    lunch="Budget ramen shop in Ueno",
                    dinner="Standing soba near station",
                    breakfast_city="Tokyo",
                    lunch_city="Tokyo",
                    dinner_city="Tokyo",
                ),
                budget_estimate=BudgetLevel.BACKPACKER,
                tips=["Use Tokyo Metro 24-hour pass for affordable travel."],
            )
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(itinerary, constraints)
    assert report.is_valid
    assert report.constraint_score == 1.0


# ── 2. Multi-City Route Baseline ──────────────────────────────────────────────

def test_baseline_scenario_2_multi_city():
    """Scenario 2: 2-Day Multi-City Route (Tokyo -> Kyoto, Medium Budget)."""
    trip = TripRequest(
        destinations=("Tokyo", "Kyoto"),
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE, Interest.FOOD),
        notes="Fast connection to Kyoto",
    )
    constraints = constraint_map_svc.build(trip)
    constraints["expected_day_mapping"] = {1: "Tokyo", 2: "Kyoto"}

    itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Tokyo",
                title="Tokyo Modern & Traditional",
                morning=ActivityBlock(description="09:00 - 12:00 Asakusa exploration", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Shibuya Sky viewpoint", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Shinjuku Omoide Yokocho dinner", city="Tokyo"),
                meals=MealSuggestion(
                    breakfast="Cafe in Asakusa",
                    lunch="Ramen in Shibuya",
                    dinner="Yakitori in Shinjuku",
                    breakfast_city="Tokyo",
                    lunch_city="Tokyo",
                    dinner_city="Tokyo",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
            ),
            Day(
                day_number=2,
                city="Kyoto",
                title="Kyoto Historic Temples",
                morning=ActivityBlock(description="09:00 - 12:00 Fushimi Inari shrine walk", city="Kyoto"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Kinkaku-ji Golden Pavilion", city="Kyoto"),
                evening=ActivityBlock(description="19:00 - 21:00 Gion traditional district walk", city="Kyoto"),
                meals=MealSuggestion(
                    breakfast="Matcha breakfast in Kyoto",
                    lunch="Tofu kaiseki in Arashiyama",
                    dinner="Kyoto style kaiseki dinner",
                    breakfast_city="Kyoto",
                    lunch_city="Kyoto",
                    dinner_city="Kyoto",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
            ),
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(itinerary, constraints)
    assert report.is_valid
    assert len(report.hard_violations) == 0


# ── 3. Extended Duration Baseline ─────────────────────────────────────────────

def test_baseline_scenario_3_extended_duration():
    """Scenario 3: 3-Day Extended Multi-City (Rome -> Florence -> Venice, High Budget)."""
    trip = TripRequest(
        destinations=("Rome", "Florence", "Venice"),
        duration_days=3,
        budget=BudgetLevel.HIGH,
        interests=(Interest.ART, Interest.HISTORY),
        notes="Grand Italy highlights",
    )
    constraints = constraint_map_svc.build(trip)
    constraints["expected_day_mapping"] = {1: "Rome", 2: "Florence", 3: "Venice"}

    itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Rome",
                title="Rome Imperial Antiquities",
                morning=ActivityBlock(description="09:00 - 12:00 Colosseum & Roman Forum tour", city="Rome"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Vatican Museums & Sistine Chapel", city="Rome"),
                evening=ActivityBlock(description="19:00 - 21:00 Trastevere culinary dining", city="Rome"),
                meals=MealSuggestion(breakfast="Espresso in Rome", lunch="Pasta near Navona", dinner="Trastevere trattoria", breakfast_city="Rome", lunch_city="Rome", dinner_city="Rome"),
                budget_estimate=BudgetLevel.HIGH,
            ),
            Day(
                day_number=2,
                city="Florence",
                title="Florence Renaissance Masterpieces",
                morning=ActivityBlock(description="09:00 - 12:00 Uffizi Gallery masterworks", city="Florence"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Duomo & Piazza del Duomo", city="Florence"),
                evening=ActivityBlock(description="19:00 - 21:00 Ponte Vecchio sunset stroll", city="Florence"),
                meals=MealSuggestion(breakfast="Pasticceria in Florence", lunch="Bistecca alla Fiorentina", dinner="Tuscan wine bar", breakfast_city="Florence", lunch_city="Florence", dinner_city="Florence"),
                budget_estimate=BudgetLevel.HIGH,
            ),
            Day(
                day_number=3,
                city="Venice",
                title="Venice Canal & Palaces",
                morning=ActivityBlock(description="09:00 - 12:00 St. Mark's Basilica & Doge's Palace", city="Venice"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Grand Canal private boat tour", city="Venice"),
                evening=ActivityBlock(description="19:00 - 21:00 Rialto Bridge seafood dinner", city="Venice"),
                meals=MealSuggestion(breakfast="Venetian cafe", lunch="Risotto al nero in Venice", dinner="Grand Canal seafood", breakfast_city="Venice", lunch_city="Venice", dinner_city="Venice"),
                budget_estimate=BudgetLevel.HIGH,
            ),
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(itinerary, constraints)
    assert report.is_valid
    assert len(itinerary.days) == 3


# ── 4. Transportation Leg Route Baseline ──────────────────────────────────────

def test_baseline_scenario_4_transport_legs_context():
    """Scenario 4: Multi-city with Origin/Return Context (Istanbul -> Tokyo -> Kyoto -> Istanbul)."""
    legs = [
        TravelLeg(from_destination="Istanbul", from_country="TR", to_destination="Tokyo", to_country="JP", transport_mode=TransportMode.FLIGHT),
        TravelLeg(from_destination="Tokyo", from_country="JP", to_destination="Kyoto", to_country="JP", transport_mode=TransportMode.TRAIN),
        TravelLeg(from_destination="Kyoto", from_country="JP", to_destination="Istanbul", to_country="TR", transport_mode=TransportMode.FLIGHT, is_return=True),
    ]
    trip_ctx = TripContext(
        origin_city="Istanbul",
        origin_country="TR",
        return_city="Kyoto",
        return_country="JP",
        travel_legs=legs,
    )
    trip = TripRequest(
        destinations=("Tokyo", "Kyoto"),
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        trip_context=trip_ctx,
    )
    assert trip.trip_context is not None
    assert len(trip.trip_context.travel_legs) == 3
    assert trip.trip_context.travel_legs[1].transport_mode == TransportMode.TRAIN


# ── 5. Budget Constraints Baseline ────────────────────────────────────────────

def test_baseline_scenario_5_budget_constraint():
    """Scenario 5: Luxury Budget Experience in Paris."""
    trip = TripRequest(
        destinations=("Paris",),
        duration_days=1,
        budget=BudgetLevel.LUXURY,
        interests=(Interest.FOOD, Interest.ART),
    )
    constraints = constraint_map_svc.build(trip)

    itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Paris",
                title="Paris Haute Couture & Fine Art",
                morning=ActivityBlock(description="09:00 - 12:00 Private Louvre guided VIP tour", cost_estimate="250 EUR", reservation_needed=True, city="Paris"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Champs-Élysées luxury boutique shopping", cost_estimate="500 EUR", city="Paris"),
                evening=ActivityBlock(description="19:00 - 22:00 Michelin-starred dining on Seine River", cost_estimate="350 EUR", reservation_needed=True, city="Paris"),
                meals=MealSuggestion(breakfast="Hotel de Crillon breakfast", lunch="Michelin bistro lunch", dinner="3-Star Michelin dinner in Paris", breakfast_city="Paris", lunch_city="Paris", dinner_city="Paris"),
                budget_estimate=BudgetLevel.LUXURY,
            )
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(itinerary, constraints)
    assert report.is_valid
    assert itinerary.days[0].budget_estimate == BudgetLevel.LUXURY


# ── 6. Culinary & Meal Preferences Baseline ───────────────────────────────────

def test_baseline_scenario_6_culinary_preferences():
    """Scenario 6: Culinary Interest in Istanbul (Full 3-meal local gastronomy)."""
    trip = TripRequest(
        destinations=("Istanbul",),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.FOOD, Interest.CULTURE),
        notes="Authentic Turkish culinary heritage",
    )
    constraints = constraint_map_svc.build(trip)

    itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Istanbul",
                title="Istanbul Culinary Discovery",
                morning=ActivityBlock(description="09:00 - 12:00 Spice Bazaar & historical pastry tasting in Eminönü", city="Istanbul"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Kadıköy street food tour and historic market walk", city="Istanbul"),
                evening=ActivityBlock(description="19:00 - 21:00 Bosphorus seafood dining in Karaköy", city="Istanbul"),
                meals=MealSuggestion(
                    breakfast="Traditional Serpme Turkish Breakfast in Çengelköy",
                    lunch="Authentic Lahmacun & Iskender Kebab in Kadıköy",
                    dinner="Bosphorus Fresh Meze & Sea Bass in Karaköy",
                    breakfast_city="Istanbul",
                    lunch_city="Istanbul",
                    dinner_city="Istanbul",
                ),
                budget_estimate=BudgetLevel.MEDIUM,
            )
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(itinerary, constraints)
    assert report.is_valid
    assert bool(itinerary.days[0].meals.breakfast)
    assert bool(itinerary.days[0].meals.lunch)
    assert bool(itinerary.days[0].meals.dinner)


# ── 7. Repair Loop Recovery Baseline ──────────────────────────────────────────

def test_baseline_scenario_7_repair_recovery():
    """Scenario 7: Multi-pass Repair Recovery (Initial failure repaired to clean pass)."""
    collector = get_metrics_collector()

    trip = TripRequest(
        destinations=("Tokyo", "Kyoto"),
        duration_days=2,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
    )
    constraints = constraint_map_svc.build(trip)
    constraints["expected_day_mapping"] = {1: "Tokyo", 2: "Kyoto"}

    # Flawed Draft (Day 2 assigned to Tokyo)
    flawed_draft = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Tokyo",
                title="Day 1",
                morning=ActivityBlock(description="09:00 - 12:00 Asakusa", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Ueno", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Shinjuku", city="Tokyo"),
                meals=MealSuggestion(breakfast="Cafe", lunch="Ramen", dinner="Sushi", breakfast_city="Tokyo", lunch_city="Tokyo", dinner_city="Tokyo"),
                budget_estimate=BudgetLevel.MEDIUM,
            ),
            Day(
                day_number=2,
                city="Tokyo",  # WRONG
                title="Day 2",
                morning=ActivityBlock(description="09:00 - 12:00 Tokyo Temple", city="Tokyo"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Tokyo Park", city="Tokyo"),
                evening=ActivityBlock(description="19:00 - 21:00 Tokyo Dining", city="Tokyo"),
                meals=MealSuggestion(breakfast="Cafe", lunch="Ramen", dinner="Sushi", breakfast_city="Tokyo", lunch_city="Tokyo", dinner_city="Tokyo"),
                budget_estimate=BudgetLevel.MEDIUM,
            ),
        ],
        model_used="phi4-mini",
    )

    report_initial = ItineraryValidator.validate(flawed_draft, constraints)
    assert not report_initial.is_valid

    # Record Initial Validation
    collector.record_validation(
        ValidationMetric(
            request_id="baseline-repair-gen",
            attempt_number=1,
            is_initial=True,
            is_valid=False,
            is_repairable=True,
            constraint_score=0.5,
            quality_score=0.6,
            hard_block_count=len(report_initial.hard_violations),
            soft_warning_count=0,
            violations_by_type={"city_mismatch": 1},
            violations_by_day={"Day 2": 1},
            violations_by_city={"Kyoto": 1},
        )
    )

    # Repaired Draft (Day 2 fixed to Kyoto)
    repaired_draft = Itinerary(
        trip_request=trip,
        days=[
            flawed_draft.days[0],
            Day(
                day_number=2,
                city="Kyoto",  # FIXED
                title="Day 2",
                morning=ActivityBlock(description="09:00 - 12:00 Kinkaku-ji in Kyoto", city="Kyoto"),
                afternoon=ActivityBlock(description="14:00 - 17:00 Fushimi Inari in Kyoto", city="Kyoto"),
                evening=ActivityBlock(description="19:00 - 21:00 Gion walk in Kyoto", city="Kyoto"),
                meals=MealSuggestion(breakfast="Kyoto cafe", lunch="Kyoto soba", dinner="Kyoto Kaiseki", breakfast_city="Kyoto", lunch_city="Kyoto", dinner_city="Kyoto"),
                budget_estimate=BudgetLevel.MEDIUM,
            ),
        ],
        model_used="phi4-mini",
    )

    report_final = ItineraryValidator.validate(repaired_draft, constraints)
    assert report_final.is_valid

    collector.record_validation(
        ValidationMetric(
            request_id="baseline-repair-gen",
            attempt_number=2,
            is_initial=False,
            is_valid=True,
            is_repairable=False,
            constraint_score=1.0,
            quality_score=0.9,
            hard_block_count=0,
            soft_warning_count=0,
            violations_by_type={},
            violations_by_day={},
            violations_by_city={},
        )
    )

    collector.record_repair(
        RepairAttemptMetric(
            request_id="baseline-repair-gen",
            attempt_number=1,
            violations_before=len(report_initial.hard_violations),
            violations_after=0,
            score_before=0.5,
            score_after=1.0,
            is_recovered=True,
            violations_reduced=len(report_initial.hard_violations),
            remaining_violations_by_type={},
        )
    )

    collector.record_generation(
        GenerationMetric(
            request_id="baseline-repair-gen",
            destinations=["Tokyo", "Kyoto"],
            duration_days=2,
            total_latency_ms=2800.0,
            stage_latencies_ms={"planning": 200.0, "generation": 1400.0, "repair": 1200.0},
            status="SUCCESS",
        )
    )

    rep_summary = collector.get_repair_summary()
    assert rep_summary["successful_repairs"] == 1
    assert rep_summary["repair_success_rate_pct"] == 100.0


# ── 8. Geographic / Low-Walking Constraint Baseline ───────────────────────────

def test_baseline_scenario_8_geographic_walking_constraint():
    """Scenario 8: Low-walking constraint enforcement."""
    trip = TripRequest(
        destinations=("Kyoto",),
        duration_days=1,
        budget=BudgetLevel.MEDIUM,
        interests=(Interest.CULTURE,),
        notes="Gentle tempo, minimal walking",
    )
    constraints = constraint_map_svc.build(trip)
    constraints["walking_tolerance"] = "low"

    # Gentle itinerary
    gentle_itinerary = Itinerary(
        trip_request=trip,
        days=[
            Day(
                day_number=1,
                city="Kyoto",
                title="Kyoto Gentle Culture Tour",
                morning=ActivityBlock(description="09:00 - 11:30 Guided taxi tour to Kinkaku-ji Temple", city="Kyoto"),
                afternoon=ActivityBlock(description="13:30 - 15:30 Seated traditional tea ceremony in Gion", city="Kyoto"),
                evening=ActivityBlock(description="18:00 - 20:00 Relaxing riverfront dining overlooking Kamo River", city="Kyoto"),
                meals=MealSuggestion(breakfast="Hotel lounge", lunch="Tofu meal near temple", dinner="Riverside dinner in Kyoto", breakfast_city="Kyoto", lunch_city="Kyoto", dinner_city="Kyoto"),
                budget_estimate=BudgetLevel.MEDIUM,
            )
        ],
        model_used="phi4-mini",
    )

    report = ItineraryValidator.validate(gentle_itinerary, constraints)
    assert report.is_valid
