"""Editing or regenerating one day changes that day in the saved plan and nothing else."""

import json
from datetime import date
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.api.v1.routers import itineraries as router_module
from backend.application.services.cached_poi_provider import CachedPOIProvider
from backend.application.services.knowledge_service import KnowledgeService
from backend.application.services.poi_search_service import POISearchService
from backend.application.use_cases.export_itinerary import ExportItineraryUseCase
from backend.application.use_cases.generate_itinerary import GenerateItineraryUseCase
from backend.application.use_cases.get_itinerary import GetItineraryUseCase
from backend.application.use_cases.update_day import UpdateDayUseCase
from backend.application.use_cases.state_graph import nodes
from backend.application.use_cases.state_graph.state import WorkflowState
from backend.core.exceptions import MapUnavailableError, public_error_message
from backend.domain.models.itinerary import ActivityBlock, Day, Itinerary, MealSuggestion
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import CANONICAL_PROVIDER, DiscoveredPOI, POISearchQuery
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest
from backend.domain.services.poi_normalizer import POINormalizer
from backend.domain.services.poi_registry import POIRegistry
from backend.domain.services.venue_grounding import venue_names
from backend.infrastructure.persistence.sqlite_itinerary_repo import SQLiteItineraryRepository

CITIES = {1: "Smallville", 2: "Smallville", 3: "Otherville"}


def saved_day(number):
    def activity(slot):
        return ActivityBlock(
            f"{slot} old {number}", f"{slot} place {number}", is_verified=True, lat=10.0 + number, lon=20.0
        )

    return Day(
        day_number=number, title=f"Old {number}", city=CITIES[number], local_transport="Tram",
        morning=activity("morning"), afternoon=activity("afternoon"), evening=activity("evening"),
        meals=MealSuggestion(
            breakfast=f"Bakery {number}", lunch=f"Bistro {number} — soup", dinner=f"Tavern {number}",
            lunch_venue=f"Bistro {number}", lunch_lat=1.5, lunch_lon=2.5,
        ),
        budget_estimate=BudgetLevel.MEDIUM, tips=["tip"],
    )


def answer(*numbers):
    """A model answer with a new plan for the given day numbers."""
    def activity(slot, n):
        return {"description": f"{slot} new {n}", "location": ""}

    return json.dumps({"days": [
        {
            "day_number": n, "title": f"New {n}",
            "morning": activity("morning", n), "afternoon": activity("afternoon", n), "evening": activity("evening", n),
            "meals": {"breakfast": f"Cafe {n}", "lunch": f"Diner {n}", "dinner": f"Grill {n}"},
            "budget_estimate": "medium", "tips": ["tip"],
        }
        for n in numbers
    ]})


class FakeLLM:
    model_name = "fake"

    def __init__(self):
        self.text, self.calls, self.while_writing, self.prompt = "", 0, None, ""

    async def stream(self, *args, **kwargs):
        self.calls += 1
        self.prompt = f"{args} {kwargs}"
        if self.while_writing:
            await self.while_writing()
        yield self.text


@pytest.fixture
async def app(tmp_path):
    repo = SQLiteItineraryRepository(db_path=str(tmp_path / "plans.db"))
    plan_id = await repo.save(Itinerary(
        trip_request=TripRequest(
            destinations=("Smallville", "Otherville"), duration_days=3, budget=BudgetLevel.MEDIUM,
            interests=(Interest.CULTURE,), allocations={"Smallville": 2, "Otherville": 1},
        ),
        days=[saved_day(1), saved_day(2), saved_day(3)], model_used="fake",
    ))
    knowledge = AsyncMock(spec=KnowledgeService)
    knowledge.get_context_for_destination.return_value = []
    llm = FakeLLM()
    generate = GenerateItineraryUseCase(
        llm_client=llm, embedding_client=AsyncMock(), vector_store=AsyncMock(),
        itinerary_repo=repo, knowledge_service=knowledge,
    )

    api = FastAPI()
    api.include_router(router_module.router, prefix="/api/v1")
    api.dependency_overrides[router_module.get_get_use_case] = lambda: GetItineraryUseCase(repo)
    api.dependency_overrides[router_module.get_update_day_use_case] = lambda: UpdateDayUseCase(repo)
    api.dependency_overrides[router_module.get_generate_use_case] = lambda: generate
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client:
        client.repo, client.llm = repo, llm
        client.url = f"/api/v1/itineraries/{plan_id}"
        client.plan_id = plan_id
        yield client


async def days(app):
    return (await app.get(app.url)).json()["days"]


async def regenerate(app, number):
    res = await app.post(f"{app.url}/days/{number}/regenerate", json={"reason": "again"})
    events = [json.loads(line[6:]) for line in res.text.splitlines() if line.startswith("data: ")]
    return next(e for e in events if e["type"] in ("done", "error"))


async def test_edited_day_is_saved_and_the_rest_is_kept(app):
    before = await days(app)
    edited = json.loads(json.dumps(before[1]))
    edited["title"] = "My day"
    res = await app.put(f"{app.url}/days/2", json=edited)

    assert res.status_code == 200
    after = await days(app)
    assert after == [before[0], {**before[1], "title": "My day"}, before[2]]
    assert res.json()["day"] == after[1]


async def test_a_replaced_place_does_not_keep_the_old_coordinates(app):
    edited = (await days(app))[1]
    edited["morning"]["location"] = "My Own Garden"
    edited["meals"]["lunch"] = "Grandma's kitchen"
    await app.put(f"{app.url}/days/2", json=edited)

    day = (await days(app))[1]
    assert (day["morning"]["location"], day["morning"]["is_verified"], day["morning"]["lat"]) == ("My Own Garden", False, None)
    assert (day["meals"]["lunch_venue"], day["meals"]["lunch_lat"]) == ("", None)
    assert (day["afternoon"]["is_verified"], day["afternoon"]["lat"]) == (True, 12.0)


async def test_editing_an_unknown_day_is_not_found(app):
    edited = {**(await days(app))[1], "day_number": 9}
    assert (await app.put(f"{app.url}/days/9", json=edited)).status_code == 404


@pytest.mark.parametrize("number,returned", [
    (2, [2]),        # only the day that was asked for
    (2, [1, 2, 3]),  # the whole plan
    (2, [1]),        # numbered from 1
    (3, [1]),        # numbered from 1, in another city
])
async def test_only_the_requested_day_is_regenerated(app, number, returned):
    before = await days(app)
    app.llm.text = answer(*returned)
    event = await regenerate(app, number)

    after = await days(app)
    assert event["type"] == "done" and event["id"] == app.plan_id
    assert event["day"] == after[number - 1]
    assert after[number - 1]["morning"]["description"].startswith("morning new")
    assert (after[number - 1]["day_number"], after[number - 1]["city"]) == (number, CITIES[number])
    assert [d for d in after if d["day_number"] != number] == [d for d in before if d["day_number"] != number]
    assert len(await app.repo.list_all()) == 1
    assert app.llm.calls == 1


async def test_a_day_is_regenerated_in_its_own_city_not_in_the_allocated_one(app):
    plan = await app.repo.get(app.plan_id)
    plan.days[1].city = "Otherville"  # Day 2 is allocated to Smallville
    await app.repo.update_day(app.plan_id, plan.days[1])
    app.llm.text = answer(2)
    assert (await regenerate(app, 2))["type"] == "done"

    assert (await days(app))[1]["city"] == "Otherville"
    assert "Day 2: Otherville" in app.llm.prompt and "Day 2: Smallville" not in app.llm.prompt
    assert app.llm.calls == 1


async def test_days_saved_without_a_city_keep_theirs_when_one_changes(app):
    plan = await app.repo.get(app.plan_id)
    for day, title in zip(plan.days, ("Otherville Walk", "Museums", "Smallville Farewell")):
        day.city, day.title = "", title
        await app.repo.update_day(app.plan_id, day)
    assert [d["city"] for d in await days(app)] == ["Otherville", "Otherville", "Smallville"]

    app.llm.text = answer(1)
    assert (await regenerate(app, 1))["type"] == "done"
    assert [d["city"] for d in await days(app)] == ["Otherville", "Otherville", "Smallville"]


async def test_without_verified_places_the_model_is_told_what_the_trip_already_has(app):
    app.llm.text = answer(2)
    await regenerate(app, 2)
    told = app.llm.prompt.split("Choose other places than these")[1].split("\\n")[0]
    for name in ("morning place 2", "Bistro 2", "evening place 1", "Tavern 3"):
        assert name in told


async def test_restaurants_are_searched_until_the_day_has_new_ones():
    def venue(name, category):
        return DiscoveredPOI(name=name, category=category, latitude=40.0, longitude=20.0, id=name, provider="test")

    class Service:
        async def find_venues(self, query):
            return [venue(n, "restaurant") for n in ("Bistro 2", "Tavern 2", "Bakery 2", "Bistro 1")]

        async def find_landmarks(self, query, known):
            return []

        async def find_more_restaurants(self, query, known):
            return [venue(n, "restaurant") for n in ("Tavern 1", "Alfa Grill", "Zeta Kitchen", "Omega Table", "Delta Diner")]

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=2, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    plan = Itinerary(trip_request=request, days=[saved_day(1), saved_day(2)], model_used="fake")
    state = WorkflowState(request=request, planning_mode="PARTIAL", original_itinerary=plan, target_days=[2])
    state.constraints = {"expected_day_mapping": {1: "Smallville", 2: "Smallville"}}

    found = await nodes._discover_city_venues(state, Service(), place, "Smallville", ["food"])
    assert {p.name for p in found if p.day == 2} == {"Alfa Grill", "Zeta Kitchen", "Omega Table"}


def test_places_that_only_the_screen_fills_in_count_as_used():
    """Older plans have blank slots; the client shows a verified venue there."""
    blank = Day(
        day_number=1, title="Old", city="Istanbul", budget_estimate=BudgetLevel.MEDIUM, tips=[],
        morning=ActivityBlock("Hagia Sophia"), afternoon=ActivityBlock(""), evening=ActivityBlock(""),
        meals=MealSuggestion(),
    )
    plan = Itinerary(
        trip_request=TripRequest(
            destinations=("Istanbul",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
        ),
        days=[blank], model_used="fake",
    )
    shown = router_module._to_dto(plan).days[0]
    names = venue_names(router_module._as_shown(plan).days)
    assert len(set(names)) == 6
    assert {shown.afternoon.location, shown.evening.location, shown.meals.breakfast_venue, shown.meals.dinner_venue} <= set(names)
    assert plan.days == [blank]


@pytest.fixture
async def old_plan(app):
    """An older plan: its days were saved with blank slots."""
    def blank_day(number):
        return Day(
            day_number=number, title=f"Old {number}", city="Istanbul", budget_estimate=BudgetLevel.MEDIUM, tips=[],
            morning=ActivityBlock(""), afternoon=ActivityBlock(""), evening=ActivityBlock(""), meals=MealSuggestion(),
        )

    app.plan_id = await app.repo.save(Itinerary(
        trip_request=TripRequest(
            destinations=("Istanbul",), duration_days=2, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
        ),
        days=[blank_day(1), blank_day(2)], model_used="fake",
    ))
    app.url = f"/api/v1/itineraries/{app.plan_id}"
    return app


async def test_regenerating_a_day_of_an_older_plan_does_not_move_the_other_day(old_plan):
    before = await days(old_plan)
    assert before[1]["morning"]["location"] and before[1]["meals"]["lunch_venue"]
    old_plan.llm.text = answer(1)
    assert (await regenerate(old_plan, 1))["type"] == "done"

    after = await days(old_plan)
    assert after[0]["title"] != "Old 1"
    assert after[1] == before[1]


async def test_blank_slots_show_a_place_that_the_plan_does_not_name_elsewhere(old_plan):
    plan = await old_plan.repo.get(old_plan.plan_id)
    first_picks = [(await days(old_plan))[0][part]["location"] for part in ("morning", "evening")]
    plan.days[1].morning.description = f"09:00 - 12:00 — Old town walk, {first_picks[0]} and {first_picks[1]}"
    await old_plan.repo.update_day(old_plan.plan_id, plan.days[1])

    shown = [day[part] for day in await days(old_plan) for part in ("morning", "afternoon", "evening")]
    filled = [slot["location"] for slot in shown if not slot["description"] and slot["location"]]
    assert len(filled) >= 3 and len(set(filled)) == len(filled)
    assert not set(filled) & set(first_picks)


async def test_a_failed_regeneration_of_an_older_plan_changes_nothing_on_screen(old_plan):
    before = await days(old_plan)
    old_plan.llm.text = "Sorry, nothing to see here."
    assert (await regenerate(old_plan, 1))["type"] == "error"
    assert await days(old_plan) == before


async def test_editing_a_day_of_an_older_plan_moves_nothing_else(old_plan):
    before = await days(old_plan)
    edited = json.loads(json.dumps(before[0]))
    edited["morning"].update(description="09:00 - 12:00 — My Own Garden", location="My Own Garden")
    edited["meals"]["breakfast"] = "Grandma's kitchen"
    await old_plan.put(f"{old_plan.url}/days/1", json=edited)

    after = await days(old_plan)
    assert after[1] == before[1]
    assert (after[0]["morning"]["location"], after[0]["meals"]["breakfast_venue"]) == ("My Own Garden", "")
    for part in ("afternoon", "evening"):
        assert after[0][part] == before[0][part]
    assert after[0]["meals"]["lunch_venue"] == before[0]["meals"]["lunch_venue"]


async def test_changes_made_during_the_regeneration_are_kept(app):
    async def edit_day_one():
        await app.repo.toggle_favorite(app.plan_id, True)
        await app.repo.update_day(app.plan_id, Day(**{**vars(saved_day(1)), "title": "Edited meanwhile"}))

    app.llm.text, app.llm.while_writing = answer(2), edit_day_one
    await regenerate(app, 2)

    plan = (await app.get(app.url)).json()
    assert plan["is_favorite"] and [d["title"] for d in plan["days"]] == ["Edited meanwhile", "New 2", "Old 3"]


@pytest.mark.parametrize("text", [
    "Sorry, nothing to see here.",
    answer(2).replace("morning new 2", "").replace("afternoon new 2", "").replace("evening new 2", ""),
])
async def test_an_unusable_answer_keeps_the_saved_day(app, text):
    before = await days(app)
    app.llm.text = text
    event = await regenerate(app, 2)

    assert event["type"] == "error"
    assert await days(app) == before
    assert len(await app.repo.list_all()) == 1


# ── Several places in one part of the day ─────────────────────────────────────


@pytest.fixture
async def full_day(app):
    """Day 1 has two places in the morning, the second one too far from the first to walk."""
    day = saved_day(1)
    day.morning.lat, day.morning.lon = 11.0, 20.0
    day.morning.more_stops = [ActivityBlock("Second old", "Second place", is_verified=True, lat=11.03, lon=20.0)]
    day.afternoon.lat, day.afternoon.lon = 11.035, 20.0
    await app.repo.update_day(app.plan_id, day)
    return app


async def test_all_places_of_a_day_are_saved_and_shown_in_order_with_the_way_between_them(full_day):
    day = (await days(full_day))[0]
    assert [s["location"] for s in day["morning"]["more_stops"]] == ["Second place"]
    assert [(s["part"], s["name"]) for s in day["route"]] == [
        ("morning", "morning place 1"), ("morning", "Second place"), ("lunch", "Bistro 1"),
        ("afternoon", "afternoon place 1"), ("evening", "evening place 1"),
    ]
    first, second = day["route"][:2]
    assert first["km"] is None
    assert (second["km"], second["mode"]) == (4.3, "transit") and second["minutes"] > 15


async def test_editing_one_place_keeps_the_location_of_the_others(full_day):
    day = (await days(full_day))[0]
    day["morning"]["location"] = "My own place"
    saved = (await full_day.put(f"{full_day.url}/days/1", json=day)).json()["day"]
    assert saved["morning"]["lat"] is None and not saved["morning"]["is_verified"]
    assert saved["morning"]["more_stops"][0]["lat"] == 11.03
    assert (await days(full_day))[0]["morning"]["more_stops"][0]["is_verified"]


async def test_an_exchanged_order_keeps_the_locations(full_day):
    """Clearing the first place moves the second one up."""
    day = (await days(full_day))[0]
    second = day["morning"]["more_stops"][0]
    day["morning"] = {**second, "more_stops": []}
    saved = (await full_day.put(f"{full_day.url}/days/1", json=day)).json()["day"]
    assert (saved["morning"]["location"], saved["morning"]["lat"]) == ("Second place", 11.03)


async def test_too_many_places_are_refused(full_day):
    day = (await days(full_day))[0]
    day["morning"]["more_stops"] *= 11
    assert (await full_day.put(f"{full_day.url}/days/1", json=day)).status_code == 422


async def test_exports_have_all_places(full_day):
    plan = await full_day.repo.get(full_day.plan_id)
    use_case = ExportItineraryUseCase(full_day.repo)
    for fmt in ("json", "markdown"):
        assert "Second place" in str(await use_case.execute(full_day.plan_id, fmt))
    assert "Second place" in venue_names(plan.days)


async def test_a_day_is_filled_with_new_places_from_the_map_when_the_known_ones_are_few():
    def venue(name, category, north):
        return DiscoveredPOI(name=name, category=category, latitude=40 + north / 100, longitude=20.0, id=name, provider="test")

    class Service:
        async def find_venues(self, query):
            sights = [venue(f"{name} Museum", "museum", i) for i, name in enumerate(("Coin", "Rail", "Toy"))]
            tables = [venue(n, "restaurant", i) for i, n in enumerate(("Alfa Grill", "Zeta Kitchen", "Omega Table"))]
            return [*sights, venue("morning place 1", "museum", 1), venue("River Park", "park", 4), *tables]

        async def find_landmarks(self, query, known):
            assert {p.name for p in known} >= {"Coin Museum", "River Park"}
            return [venue("Stone Bridge", "monument", 5)]

        async def find_more_restaurants(self, query, known):
            return []

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=2, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    plan = Itinerary(trip_request=request, days=[saved_day(1), saved_day(2)], model_used="fake")
    state = WorkflowState(request=request, planning_mode="PARTIAL", original_itinerary=plan, target_days=[2])
    state.constraints = {"expected_day_mapping": {1: "Smallville", 2: "Smallville"}}

    found = await nodes._discover_city_venues(state, Service(), place, "Smallville", ["culture"])
    chosen = nodes._plan_days(POIRegistry(found), 2)[2]
    names = [name for slot in ("morning", "afternoon", "evening") for name in chosen[slot]]
    assert sorted(names) == ["Coin Museum", "Rail Museum", "River Park", "Stone Bridge", "Toy Museum"]


async def test_free_time_is_not_a_stop_on_the_map(app):
    day = saved_day(1)
    day.evening = ActivityBlock("18:00 - 20:00 — Free time around Second place")
    day.morning.location = "Museum of Art and Design, West Wing"
    await app.repo.update_day(app.plan_id, day)
    names = [s["name"] for s in (await days(app))[0]["route"]]
    assert names == ["Museum of Art and Design, West Wing", "Bistro 1", "afternoon place 1"]


def test_free_time_near_a_known_place_does_not_become_a_visit_to_it():
    slot = ActivityBlock("18:00 - 20:00 — Free time around Hagia Sophia")
    shown = router_module._block_to_dto(slot, "Istanbul", is_evening=True)
    assert (shown.location, shown.is_verified, shown.lat) == ("", False, None)


async def test_a_place_with_two_names_is_offered_once(tmp_path):
    provider = CachedPOIProvider(AsyncMock(search=AsyncMock(return_value=[])), str(tmp_path / "cache.sqlite"))
    place = CanonicalPlace("Madrid", "Madrid", "Madrid", "Spain", "es", None, None, 40.4168, -3.7038, "city", True, "test")
    request = TripRequest(
        destinations=("Madrid",), duration_days=3, budget=BudgetLevel.MEDIUM, interests=(Interest.FOOD,),
    )
    state = WorkflowState(request=request)
    state.constraints = {"expected_day_mapping": {n: "Madrid" for n in (1, 2, 3)}}
    found = await nodes._discover_city_venues(state, POISearchService(provider), place, "Madrid", ["food", "culture"])
    names = {p.name for p in found}
    assert "Casa Botín" in names and "Restaurante Sobrino de Botín" not in names


async def test_a_day_far_from_the_centre_gets_restaurants_near_its_sights():
    def venue(name, category, north):
        return DiscoveredPOI(name=name, category=category, latitude=40 + north / 111, longitude=20.0, id=name, provider="test")

    asked = []

    class Service:
        async def find_venues(self, query):
            centre = [venue(f"{n} Museum", "museum", i / 5) for i, n in enumerate(("Coin", "Rail", "Toy", "Glass"))]
            coast = [venue(f"{n} Fort", "castle", 8 + i / 5) for i, n in enumerate(("Lion", "Eagle", "Falcon", "Raven"))]
            names = ("Alfa Grill", "Zeta Kitchen", "Omega Table", "Delta Diner", "Sigma House", "Kappa Corner")
            return [*centre, *coast, venue("Milk Cafe", "cafe", 0.1), *(venue(n, "restaurant", i / 9) for i, n in enumerate(names))]

        async def find_landmarks(self, query, known):
            return []

        async def find_more_restaurants(self, query, known):
            asked.append(query)
            return [venue("Harbour Cafe", "cafe", 8), venue("Fish Hut", "restaurant", 8.2), venue("Oyster Bar", "restaurant", 8.4)]

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=2, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    state = WorkflowState(request=request)
    state.constraints = {"expected_day_mapping": {1: "Smallville", 2: "Smallville"}}
    found = await nodes._discover_city_venues(state, Service(), place, "Smallville", ["culture"])

    plans = nodes._plan_days(POIRegistry(found), 2).values()
    coast = next(p for p in plans if "Lion Fort" in p["morning"] + p["afternoon"] + p["evening"])
    assert coast["breakfast"] == ["Harbour Cafe"]
    assert {*coast["lunch"], *coast["dinner"]} == {"Fish Hut", "Oyster Bar"}
    assert len(asked) == 1 and abs(asked[0].location.latitude - (40 + 8.3 / 111)) < 0.001


@pytest.mark.parametrize("year, offered", [(2027, False), (2031, True)])
async def test_the_live_map_does_not_bring_back_a_closed_place(tmp_path, year, offered):
    def on_the_map(name, category, lat, lon):
        return DiscoveredPOI(name=name, category=category, latitude=lat, longitude=lon, provider="overpass", id=name)

    found = [
        on_the_map("Centre Georges-Pompidou", "museum", 48.8607, 2.3524),
        on_the_map("Stravinsky Fountain", "monument", 48.8595, 2.3515),
    ]
    provider = CachedPOIProvider(AsyncMock(search=AsyncMock(return_value=found)), str(tmp_path / "cache.sqlite"))
    paris = CanonicalPlace("Paris", "Paris", "Paris", "France", "fr", None, None, 48.8566, 2.3522, "city", True, "test")
    query = POISearchQuery(location=paris, categories=["landmark"], skip_catalog=True, visit_date=date(year, 4, 13))
    for _ in range(2):  # from the map, then from the cache
        names = [p.name for p in await provider.search(query)]
        assert ("Centre Georges-Pompidou" in names) is offered and "Stravinsky Fountain" in names


async def test_a_model_that_does_not_stop_writing_is_stopped():
    stopped = []

    class EndlessLLM:
        async def stream(self, *args, **kwargs):
            try:
                while True:
                    yield "- Old Museum — Fine paintings in old rooms.\n"
            finally:
                stopped.append(True)

    request = TripRequest(
        destinations=("Paris",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,)
    )
    plan = {"morning": ["Old Museum"], **dict.fromkeys(("afternoon", "evening", "breakfast", "lunch", "dinner"), [])}
    state = WorkflowState(request=request, target_days=[1], day_plans={1: plan})
    await nodes.generator_node(state, llm_client=EndlessLLM())
    assert stopped and len(state.generated_text) < 2 * nodes.MAX_ANSWER_CHARS_PER_DAY


def test_little_known_places_that_are_not_worth_the_way_are_left_out():
    venues = {}

    def place(name, km_north, notability=0, category="historic", provider="overpass"):
        venues[name] = DiscoveredPOI(
            name=name, category=category, latitude=37.31 + km_north / 111, longitude=40.74,
            provider=provider, id=name, notability=notability,
        )
        return POINormalizer().normalize(venues[name], CanonicalPlace(
            "Smallville", "Smallville", "Smallville", "", "", None, None, 37.31, 40.74, "city", True, "test"))

    places = [
        place("Listed Beach", 20, provider="canonical_osm", category="beach"), place("Famous Monastery", 6, 9),
        place("Castle", 0, 5), place("Museum", 2, 1), place("Next Museum", 4), place("Fountain", -9, category="nature"),
        place("First Ruin", -30), place("Second Ruin", -31), place("Known Park", 1, 1, "park"),
        place("Corner Park", 1, category="park"), place("Other Park", 1, category="park"),
    ]
    kept = nodes._worth_visiting(places, venues, ["culture", "food"], days=1)
    assert [p.name for p in kept] == [p.name for p in places if p.name not in ("Fountain", "Other Park")]
    assert len(nodes._worth_visiting(places, venues, ["nature"], days=1)) == len(places)


async def test_a_wide_day_gets_a_restaurant_in_its_middle():
    def venue(name, category, north):
        return DiscoveredPOI(name=name, category=category, latitude=40 + north / 111, longitude=20.0, id=name, provider="test")

    class Service:
        async def find_venues(self, query):
            sights = [venue("Coin Museum", "museum", 0), venue("Rail Museum", "museum", 0.5),
                      venue("Lion Fort", "castle", 8), venue("Eagle Fort", "castle", 8.5)]
            food = [venue(n, "restaurant", 0.1) for n in ("Alfa Grill", "Zeta Kitchen", "Omega Table")]
            return [*sights, venue("Milk Cafe", "cafe", 0.1), *food]

        async def find_landmarks(self, query, known):
            return []

        async def find_more_restaurants(self, query, known):
            return [venue("Midway Inn", "restaurant", 4.2), venue("Spare Diner", "restaurant", 4.3)]

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    state = WorkflowState(request=request)
    state.constraints = {"expected_day_mapping": {1: "Smallville"}}
    found = await nodes._discover_city_venues(state, Service(), place, "Smallville", ["culture"])
    assert nodes._plan_days(POIRegistry(found), 1)[1]["lunch"] == ["Midway Inn"]


@pytest.mark.parametrize("known", [["Coin Museum", "Rail Museum"], []])
async def test_a_map_outage_is_told_to_the_user(known):
    class Provider:
        async def search(self, query):
            if query.skip_catalog or not known:
                raise MapUnavailableError("internal")
            return [
                DiscoveredPOI(name=n, category="museum", latitude=40.0 + i / 100, longitude=20.0, id=n, provider="test")
                for i, n in enumerate(known)
            ]

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    request.resolved_destinations["Smallville"] = place
    state = WorkflowState(request=request)
    state.constraints = {"expected_day_mapping": {1: "Smallville"}}
    if known:
        await nodes._discover_venues(state, POISearchService(Provider()))
        assert [(e["type"], "missing for Smallville" in e["message"]) for e in state.sse_events] == [("warning", True)]
    else:  # nothing to plan with: an error that says why, before the model is asked
        with pytest.raises(MapUnavailableError) as error:
            await nodes._discover_venues(state, POISearchService(Provider()))
        assert "no places could be found for Smallville" in public_error_message(error.value)


@pytest.mark.parametrize("landmarks, provider, asked, first", [
    (8, "test", ["food", "landmarks"], "Famous 0"),  # the best known sights fill the day
    (2, "test", ["food", "landmarks", "culture,nature"], "Famous 0"),  # a small town: other places as well
    (8, CANONICAL_PROVIDER, ["food"], "Listed 0"),  # the catalogue lists the best known ones itself
])
async def test_the_best_known_sights_come_first_on_a_short_trip(landmarks, provider, asked, first):
    searches = []

    def places(kind, count, source, notability=0):
        return [
            DiscoveredPOI(name=f"{kind} {i}", category="museum" if i % 2 else "historic", latitude=40.0 + i / 200,
                          longitude=20.0, id=f"{kind}{i}", provider=source, notability=notability)
            for i in range(count)
        ]

    class Service:
        async def find_venues(self, query):
            searches.append(",".join(query.categories))
            if provider == CANONICAL_PROVIDER:
                return places("Listed", 9, provider, 5)
            return places("Unknown", 9, provider) if "culture" in query.categories else []

        async def find_landmarks(self, query, known):
            searches.append("landmarks")
            return places("Famous", landmarks, provider, 30)

        async def find_more_restaurants(self, query, known):
            return []

    place = CanonicalPlace("Smallville", "Smallville", "Smallville", "", "", None, None, 40.0, 20.0, "city", True, "test")
    request = TripRequest(
        destinations=("Smallville",), duration_days=1, budget=BudgetLevel.MEDIUM, interests=(Interest.CULTURE,),
    )
    state = WorkflowState(request=request)
    state.constraints = {"expected_day_mapping": {1: "Smallville"}}
    found = await nodes._discover_city_venues(state, Service(), place, "Smallville", ["culture", "food", "nature"])
    planned = [p.name for p in found if p.day == 1]
    assert searches == asked
    assert len(planned) == nodes.MAX_PLACES_PER_DAY
    assert first in planned
    assert sum(name.startswith("Famous") for name in planned) == (min(landmarks, 7) if provider == "test" else 0)
