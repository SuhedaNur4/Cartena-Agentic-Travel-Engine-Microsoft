"""Extra sights for trips with more time than the known venues fill."""

from dataclasses import dataclass

import pytest

from backend.application.services.poi_search_service import POISearchService
from backend.domain.models.place import CanonicalPlace
from backend.domain.models.poi import LANDMARK_CATEGORY, DiscoveredPOI, POISearchQuery
from backend.infrastructure.adapters.overpass_poi_adapter import OverpassPOIAdapter

CITY = CanonicalPlace("Lisbon", "Lisbon", "Lisbon", "Portugal", "pt", None, None, 38.71, -9.14, "city", True, "test")
QUERY = POISearchQuery(location=CITY, categories=["culture"])


def sight(name, notability=5, lat=38.70, lon=-9.2, category="museum"):
    return DiscoveredPOI(name=name, category=category, latitude=lat, longitude=lon, provider="overpass", notability=notability)


@dataclass
class Provider:
    found: list

    async def search(self, query):
        assert query.categories == [LANDMARK_CATEGORY] and query.skip_catalog
        return self.found


async def names(found, known=()):
    return [p.name for p in await POISearchService(Provider(found)).find_landmarks(QUERY, list(known))]


async def test_the_best_known_sights_come_first():
    found = [sight("Small House", 1, 38.72), sight("Belém Tower", 90, 38.69), sight("Palace", 40, 38.73)]
    assert await names(found) == ["Belém Tower", "Palace", "Small House"]


async def test_a_place_under_another_name_is_not_added_again():
    known = [sight("Torre de Belém", 0, 38.6916, -9.2160)]
    assert await names([sight("Belém Tower", 90, 38.6917, -9.2161), sight("Palace", 40, 38.73)], known) == ["Palace"]


async def test_obscure_places_are_only_used_in_small_towns():
    famous = [sight(f"Sight {chr(65 + i)}{i}", 9, 38.6 + i / 50) for i in range(10)]
    assert "Unknown Hut" not in await names([*famous, sight("Unknown Hut", 0, 38.95)])
    assert await names([sight("Unknown Hut", 0)]) == ["Unknown Hut"]


async def test_an_unreachable_map_service_adds_nothing():
    class Down:
        async def search(self, query):
            raise TimeoutError

    assert await POISearchService(Down()).find_landmarks(QUERY, []) == []


async def test_map_entries_keep_their_kind_and_embassies_are_left_out():
    class Response:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            def node(i, name, **tags):
                return {"type": "node", "id": i, "lat": 38.7 + i / 100, "lon": -9.1, "tags": {"name": name, **tags}}
            return {"elements": [
                node(1, "Castle", historic="castle", wikidata="Q1", **{"name:de": "Burg", "name:fr": "Château"}),
                node(2, "Garden", leisure="garden", wikidata="Q2"),
                node(3, "Embassy of Spain", tourism="attraction", office="diplomatic", wikidata="Q3"),
            ]}

    adapter = OverpassPOIAdapter(endpoint="http://test")

    async def post(*args, **kwargs):
        return Response()

    adapter._client.post = post
    found = await adapter.search(POISearchQuery(location=CITY, categories=[LANDMARK_CATEGORY]))
    assert [(p.name, p.category, p.notability) for p in found] == [("Castle", "castle", 2), ("Garden", "park", 0)]


async def test_a_little_known_neighbour_does_not_replace_a_famous_sight():
    carriage = sight("Fiaker", 0, lat=48.2089, lon=16.3732, category="culture")
    cathedral = sight("Saint Stephen's Cathedral", 27, lat=48.2085, lon=16.3732, category="historic")
    assert await names([cathedral], known=[carriage]) == ["Saint Stephen's Cathedral"]


async def test_opposite_names_are_two_sights():
    assert await names([sight("Lower Belvedere", 6), sight("Upper Belvedere", 6, lat=38.71)]) == [
        "Lower Belvedere", "Upper Belvedere"]


async def _on_the_map(*elements):
    class Answer:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"elements": [
                {"type": "way", "id": i, "tags": {"name": name, **tags},
                 "bounds": {"minlat": lat - size, "maxlat": lat + size, "minlon": lon - size, "maxlon": lon + size}}
                for i, (name, lat, lon, size, tags) in enumerate(elements)
            ]}

    async def post(*args, **kwargs):
        return Answer()

    adapter = OverpassPOIAdapter(endpoint="http://map.test")
    adapter._client.post = post
    found = await adapter.search(POISearchQuery(location=CITY, categories=[LANDMARK_CATEGORY]))
    return {p.name: p for p in found}


async def test_the_parts_of_a_castle_are_one_sight():
    known = {f"name:{code}": "x" for code in ("de", "fr", "es")}
    found = await _on_the_map(
        ("Closed Palace", 35.684, 139.751, 0.006, {"historic": "castle", "access": "private", **known, "name:it": "x"}),
        ("Old Castle", 35.688, 139.754, 0.0001, {"historic": "castle", **known}),
        ("Residence", 35.684, 139.748, 0.0001, {"historic": "castle"}),
        ("Castle Gate", 35.679, 139.754, 0.0001, {"historic": "city_gate"}),
        ("Castle Church", 35.682, 139.750, 0.0001, {"historic": "church"}),
        ("Castle Garden", 35.683, 139.750, 0.0001, {"leisure": "park"}),
        ("Other Palace", 35.700, 139.750, 0.0001, {"historic": "castle"}),
    )
    assert set(found) == {"Old Castle", "Castle Church", "Castle Garden", "Other Palace"}
    assert found["Old Castle"].latitude == pytest.approx(35.688)


async def test_only_languages_make_a_place_known():
    found = await _on_the_map(("Small Park", 1.0, 1.0, 0.001, {
        "leisure": "park", "name:etymology": "x", "name:etymology:wikidata": "Q1", "name:start_date": "2018",
        "name:ja": "x", "name:ja-Hira": "x", "name:zh-Hans": "x",
    }))
    assert found["Small Park"].notability == 2


async def test_columns_of_one_square_are_one_sight_but_museums_side_by_side_are_not():
    found = [
        sight("Tall Obelisk", 9, category="monument"), sight("Snake Column", 5, lat=38.7005, category="historic"),
        sight("Art House", 8, lat=38.72), sight("Treasury", 6, lat=38.7206),
    ]
    assert await names(found) == ["Tall Obelisk", "Art House", "Treasury"]
