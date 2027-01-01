"""The program chooses the places, their order and times; the model only describes them."""

import itertools

from backend.domain.models.trip_request import BudgetLevel
from backend.domain.services.day_planner import SLOTS, _dish, clean_sentence, compose_day, plan_day
from backend.domain.services.geographic_clustering import assign_clusters_to_days, cluster_pois, share_out_dining
from backend.domain.services.poi_normalizer import NormalizedPOI
from backend.domain.services.travel import street_km, travel_minutes, travel_mode


def poi(name: str, category: str = "museum", north: float = 0.0, east: float = 0.0) -> NormalizedPOI:
    """A venue `north` and `east` kilometres from the edge of the city."""
    dining = category in ("restaurant", "cafe")
    return NormalizedPOI(
        poi_id=name, name=name, category=category, sub_category="dining" if dining else "activity",
        latitude=1 + north / 111.2, longitude=1 + east / 111.2, canonical_place_id="city",
    )


RESTAURANTS = [poi("Corner Cafe", "cafe"), poi("Lunch Room", "restaurant", 1.2), poi("Dinner Room", "restaurant", 3)]


def compose(activities, answer="", tips=()):
    plan = plan_day(activities, RESTAURANTS)
    return compose_day(1, "City", plan, [*activities, *RESTAURANTS], answer, BudgetLevel.MEDIUM, tips)


class TestPlan:
    def test_every_part_of_the_day_has_several_places_and_none_twice(self):
        places = [poi(f"Museum {i}", north=i / 2) for i in range(5)] + [poi("Beach", "beach", 3), poi("Hill", "viewpoint", 3.4)]
        plan = plan_day(places, RESTAURANTS)
        assert [len(plan[slot]) for slot in SLOTS] == [2, 3, 2]
        names = [name for slot in SLOTS for name in plan[slot]]
        assert sorted(names) == sorted(p.name for p in places)

    def test_places_follow_the_shortest_way_from_breakfast(self):
        places = [poi("Third", north=3), poi("First", north=1), poi("Park", "park", 4), poi("Second", north=2)]
        plan = plan_day(places, RESTAURANTS)
        assert [n for slot in SLOTS for n in plan[slot]] == ["First", "Second", "Third", "Park"]

    def test_a_closed_place_is_not_put_in_the_evening(self):
        museums = [poi(f"Museum {i}", north=i) for i in range(5)]
        assert plan_day(museums, [])["evening"] == []
        # The hill is nearest to breakfast, but it is the only place for the evening
        assert plan_day([poi("Hill", "viewpoint"), *museums[1:]], RESTAURANTS)["evening"] == ["Hill"]

    def test_meals_are_near_the_places_before_and_after(self):
        places = [poi(f"Museum {i}", north=i) for i in range(3)] + [poi("Park", "park", 3)]
        plan = plan_day(places, RESTAURANTS)
        assert (plan["breakfast"], plan["lunch"], plan["dinner"]) == (["Corner Cafe"], ["Lunch Room"], ["Dinner Room"])

    def test_breakfast_is_in_a_cafe_or_left_open(self):
        plan = plan_day([poi("Museum")], RESTAURANTS[1:])
        assert plan["breakfast"] == [] and plan["lunch"] and plan["dinner"]
        day = compose_day(1, "City", plan, [poi("Museum"), *RESTAURANTS[1:]], "", BudgetLevel.MEDIUM)
        assert (day.meals.breakfast, day.meals.breakfast_venue) == ("Local cafe in City", "")

    def test_a_missing_restaurant_is_not_replaced_by_a_repeated_one(self):
        plan = plan_day([poi("Museum")], RESTAURANTS[:1])
        assert sorted(len(plan[m]) for m in ("breakfast", "lunch", "dinner")) == [0, 0, 1]


class TestSentences:
    def test_the_first_sentence_without_claims_is_used(self):
        assert clean_sentence("Tickets cost $20. See the marble halls and the garden.") == "See the marble halls and the garden."

    def test_a_sentence_behind_the_name_starts_like_a_caption(self):
        assert clean_sentence("is a lively square with cafes") == "A lively square with cafes."

    def test_unusable_sentences_are_left_out(self):
        for text in ("Take Metro Line 1 to the entrance.", "Visit.", "Walk through the old rooms and the",
                     "[sentence]", "A hall built around 1890 by the river.", "Come here after the Blue House for tea.",
                     "Commerce Square is a busy place with shops."):
            assert clean_sentence(text, other_names=["Blue House"]) == "", text


    def test_names_the_model_was_not_given_are_not_trusted(self):
        facts = "paris the orangerie shows the water lilies by monet"
        assert clean_sentence("Houses the Water Lilies by Monet in oval rooms.", facts=facts)
        for text in ("An impressive Gothic church with tall windows.", "Known for artists like Picasso and others.",
                     "A large park located close to the tower."):
            assert clean_sentence(text, facts=facts) == "", text


class TestDay:
    PLACES = [poi("Old Museum"), poi("New Museum", north=1), poi("Big Museum", north=2), poi("Hill", "viewpoint", 3)]

    def test_the_model_only_adds_sentences_and_dishes(self):
        day = compose(self.PLACES, answer="\n".join([
            "Day 1: City", "Morning:", "- Old Museum — See the bronze figures in the first hall.",
            "- Invented Tower — Enjoy the wonderful view from the top.",
            "Lunch: Lunch Room — grilled fish (~$25)",
        ]), tips=["Wear comfortable shoes for the old streets.", "The day pass is $9."])
        assert [s.location for s in day.stops] == [p.name for p in self.PLACES]
        assert all(s.is_verified and s.lat is not None for s in day.stops)
        assert day.morning.description == "09:00 - 11:30 — Old Museum — See the bronze figures in the first hall."
        assert day.meals.lunch == "Lunch Room — Grilled fish"
        assert day.tips == ["Wear comfortable shoes for the old streets."]

    def test_sentences_that_start_with_the_name_are_used_too(self):
        day = compose(self.PLACES, answer="\n".join([
            "- Old Museum shows bronze figures from the harbour.",
            "- New Museum stands next to the Old Museum by the river.",
            "Lunch:", "- Lunch Room serves flavorful soups with fresh bread.",
        ]))
        assert day.morning.description.endswith("— Old Museum — Shows bronze figures from the harbour.")
        assert "Old Museum" not in day.stops[1].description
        assert day.meals.lunch == "Lunch Room — Flavorful soups with fresh bread"

    def test_one_sentence_for_two_places_is_not_used(self):
        same = "Stands tall amidst the crowds of the old town."
        day = compose(self.PLACES, answer=f"- Old Museum — {same}\n- New Museum — {same}")
        assert not any(same in stop.description for stop in day.stops)

    def test_an_empty_answer_still_gives_a_whole_day(self):
        day = compose(self.PLACES)
        assert all(len(s.description.split(" — ")[2].split()) >= 4 for s in day.stops)
        assert day.title == "Old Museum & New Museum"

    def test_visits_do_not_overlap_and_leave_time_for_the_way(self):
        places = [poi(f"Museum {i}", north=i * 2) for i in range(5)] + [poi("Beach", "beach", 10), poi("Hill", "viewpoint", 11)]
        times = [s.description[:13].split(" - ") for s in compose(places).stops]
        assert all(start < end for start, end in times)
        assert all(a[1] <= b[0] for a, b in itertools.pairwise(times))

    def test_a_part_of_the_day_without_a_place_is_free_time(self):
        day = compose([poi("Old Museum")])
        assert day.evening.location == "" and "Free time around Old Museum" in day.evening.description


class TestDays:
    def test_places_are_near_each_other_and_evenly_shared(self):
        towns = [(0, 0), (6, 0), (0, 6)]
        places = [poi(f"{n}/{e} {i}", "viewpoint" if i == 3 else "museum", n + i / 5, e) for n, e in towns for i in range(4)]
        dining = [poi(f"Table {n}/{e} {i}", "restaurant", n, e + i / 5) for n, e in towns for i in range(3)]
        days = share_out_dining(assign_clusters_to_days(cluster_pois(places), 3, 7), dining)
        assert sorted(days) == [1, 2, 3]
        for venues in days.values():
            assert len(venues) == 7
            assert max(abs(a.latitude - b.latitude) + abs(a.longitude - b.longitude)
                       for a, b in itertools.combinations(venues, 2)) * 111.2 < 2

    def test_no_place_is_on_two_days(self):
        places = [poi(f"P{i}", "park" if i % 3 == 0 else "museum", i % 4, i % 5) for i in range(17)]
        days = assign_clusters_to_days(cluster_pois(places), 4, 7)
        names = [p.name for venues in days.values() for p in venues]
        assert len(names) == len(set(names)) == 17
        assert max(map(len, days.values())) - min(map(len, days.values())) <= 1


def test_nobody_walks_across_the_bosphorus():
    ortakoy, beylerbeyi, besiktas = (41.0472, 29.0269), (41.0427, 29.0400), (41.0422, 29.0067)
    maidens_tower, uskudar, eminonu = (41.0211, 29.0041), (41.0270, 29.0150), (41.0170, 28.9710)
    assert travel_mode(street_km(*ortakoy, *beylerbeyi)) == "transit"
    assert travel_mode(street_km(*eminonu, *maidens_tower)) == "transit"
    assert travel_mode(street_km(*maidens_tower, *uskudar)) == "walk"
    assert street_km(*ortakoy, *besiktas) < 3 < street_km(*ortakoy, *beylerbeyi)


def test_far_places_are_reached_by_public_transport():
    assert (travel_mode(1.6), travel_minutes(1.6)) == ("walk", 20)
    assert travel_mode(6) == "transit" and travel_minutes(6) == 32


def test_a_sentence_about_the_restaurant_is_not_a_dish():
    assert _dish("Le Procope", "Lunch: Le Procope — Is a historic café with sandwiches") == ""
    assert _dish("Le Procope", "Lunch: Le Procope — is known for coq au vin") == "Coq au vin"


def test_the_day_does_not_go_back_and_forth_for_lunch():
    # The palace and its fountain are far out, the restaurants are all in the centre
    places = [poi("Church"), poi("Parliament", north=0.6), poi("Museum", north=1), poi("Gallery", north=1.2),
              poi("Palace", north=7), poi("Palace Fountain", north=7.4)]
    plan = plan_day(places, [poi("Canteen", "restaurant", 0.8), poi("Wine House", "restaurant", 1.1)])
    where = {p.name: "out" if "Palace" in p.name else "centre" for p in places}
    route = [where[n] for n in plan["morning"]] + ["centre"] + [where[n] for n in plan["afternoon"] + plan["evening"]]
    assert sum(a != b for a, b in itertools.pairwise(route)) == 1
