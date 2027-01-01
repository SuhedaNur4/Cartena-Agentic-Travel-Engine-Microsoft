"""The LLM invents restaurants when its [DINING] list has fewer names than meals."""

from types import SimpleNamespace

from backend.application.services.poi_search_service import POISearchService
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import DiscoveredPOI, POISearchQuery
from backend.domain.models.trip_request import BudgetLevel, Interest, TripRequest
from backend.domain.services import prompt_builder
from backend.domain.services.geographic_clustering import balance_dining


def poi(name: str, sub_category: str = "dining", latitude: float = 41.0, category: str = "restaurant"):
    return SimpleNamespace(
        name=name, sub_category=sub_category, category=category, latitude=latitude, longitude=29.0
    )


def dining_counts(daily: dict) -> list[int]:
    return [sum(p.sub_category == "dining" for p in pois) for pois in daily.values()]


class TestBalanceDining:
    def test_spreads_restaurants_evenly(self):
        daily = {
            1: [poi("Museum", "activity")] + [poi(f"A{i}") for i in range(5)],
            2: [poi(f"B{i}") for i in range(3)],
            3: [poi("C0")],
        }

        balanced = balance_dining(daily)

        assert dining_counts(balanced) == [3, 3, 3]
        assert [p.name for p in balanced[1] if p.sub_category == "activity"] == ["Museum"]
        before = sorted(p.name for pois in daily.values() for p in pois)
        assert sorted(p.name for pois in balanced.values() for p in pois) == before

    def test_empty_day_gets_a_restaurant(self):
        balanced = balance_dining({1: [poi("A"), poi("B")], 2: [poi("Park", "activity")]})
        assert dining_counts(balanced) == [1, 1]

    def test_keeps_days_that_already_have_enough(self):
        daily = {1: [poi(f"A{i}") for i in range(6)], 2: [poi(f"B{i}") for i in range(3)]}
        assert balance_dining(daily) == daily

    def test_does_not_send_a_restaurant_to_a_distant_zone(self):
        daily = {1: [poi("A"), poi("B"), poi("C")], 2: [poi("Far Park", "activity", latitude=42.0)]}
        assert dining_counts(balance_dining(daily)) == [3, 0]


    def test_each_day_gets_a_cafe_for_breakfast(self):
        daily = {
            1: [poi("A"), poi("B"), poi("C")],
            2: [poi("Cafe 1", category="cafe"), poi("Cafe 2", category="cafe"), poi("D")],
        }
        balanced = balance_dining(daily)
        assert dining_counts(balanced) == [3, 3]
        assert [sum(p.category == "cafe" for p in pois) for pois in balanced.values()] == [1, 1]


def rome() -> CanonicalPlace:
    return CanonicalPlace(
        raw_query="Rome", name="Rome", display_name="Rome, Italy", country="Italy", country_code="it",
        administrative_area=None, district=None, latitude=41.0, longitude=29.0, place_type="city",
    )


class TestDiningPrompt:
    def build(self, dining: dict[int, list[str]]) -> str:
        request = TripRequest(
            destinations=("Rome",),
            duration_days=2,
            budget=BudgetLevel.MEDIUM,
            interests=(Interest.FOOD,),
        )
        _, user = prompt_builder.build(
            request=request,
            rag_chunks=[],
            daily_poi_context={1: [" - Colosseum (landmark)"], 2: [" - Pantheon (landmark)"]},
            daily_dining_context=dining,
            target_days=[1, 2],
            target_city="Rome",
        )
        return user

    def test_every_meal_line_names_its_restaurant(self):
        user = self.build({
            1: [" - A Tavola (restaurant), Via Roma", " - Bar B (cafe)", " - C (bistro)"],
            2: [" - D (restaurant)"],
        })
        assert "Breakfast: Bar B — [food" in user
        assert "Lunch: A Tavola — [food" in user
        assert "Dinner: C — [food" in user
        assert "Breakfast: D — [food" in user
        assert user.count(": Local restaurant — [food") == 2

    def test_city_without_any_list_keeps_the_open_instruction(self):
        user = self.build({1: [], 2: []})
        assert "Recommend authentic local culinary specialties" in user
        assert "Breakfast: [Name (Area)]" in user


class TestMoreRestaurants:
    async def test_skips_known_generic_and_non_latin_names(self):
        def found(name):
            return DiscoveredPOI(name=name, category="restaurant", latitude=41.0, longitude=29.0, provider="overpass")

        class Provider:
            async def search(self, query):
                assert query.skip_catalog
                return [found(n) for n in ("Roscioli Caffè", "Pizzeria", "喫茶店", "Giolitti")]

        service = POISearchService(Provider())
        query = POISearchQuery(location=rome(), categories=["food"])

        extra = await service.find_more_restaurants(query, known=[found("Roscioli")])

        assert [p.name for p in extra] == ["Giolitti"]

    async def test_provider_failure_returns_nothing(self):
        class Provider:
            async def search(self, query):
                raise TimeoutError

        query = POISearchQuery(location=rome(), categories=["food"])
        assert await POISearchService(Provider()).find_more_restaurants(query, known=[]) == []
