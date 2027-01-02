"""A city lookup that failed once must not stay "not found" for good."""

import sqlite3

import httpx
import pytest

from backend.infrastructure.adapters.nominatim_place_resolver import NominatimPlaceResolver

OSMANIYE = [{
    "lat": "37.07", "lon": "36.24", "name": "Osmaniye", "display_name": "Osmaniye, Türkiye",
    "type": "city", "address": {"country": "Türkiye", "country_code": "tr", "city": "Osmaniye"},
}]


class Service:
    """Answers with the given bodies in turn; None stands for a failed request."""

    def __init__(self, *bodies):
        self.bodies = list(bodies)
        self.calls = 0

    async def get(self, url):
        self.calls += 1
        body = self.bodies.pop(0)
        if body is None:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))


def _resolver(tmp_path, *bodies):
    resolver = NominatimPlaceResolver(db_path=str(tmp_path / "places.sqlite"))
    resolver._client = Service(*bodies)
    return resolver


async def test_a_failed_lookup_is_tried_again(tmp_path):
    resolver = _resolver(tmp_path, None, [], OSMANIYE)
    assert not (await resolver.resolve("Osmaniye")).is_verified
    assert not (await resolver.resolve("Osmaniye")).is_verified
    assert (await resolver.resolve("Osmaniye")).latitude == 37.07
    # Now it is known, so the service is left alone
    assert (await resolver.resolve("osmaniye ")).latitude == 37.07
    assert resolver._client.calls == 3


async def test_a_failure_stored_by_an_older_version_is_ignored(tmp_path):
    resolver = _resolver(tmp_path, OSMANIYE)
    with sqlite3.connect(resolver.db_path) as conn:
        conn.execute(
            "INSERT INTO place_resolution_cache VALUES ('osmaniye', '{\"is_verified\": false}')"
        )
    assert (await resolver.resolve("Osmaniye")).is_verified


@pytest.mark.parametrize("query, name, lat, lon", [
    ("Barcelona", "Barcelona", 41.39, 2.17),
    ("Münih, Almanya", "Munich", 48.14, 11.57),
    ("kaş, antalya", "Kaş", 36.2, 29.64),
])
async def test_a_catalogue_city_has_a_location_while_the_service_is_down(tmp_path, query, name, lat, lon):
    place = await _resolver(tmp_path, None).resolve(query)
    assert (place.name, place.is_verified) == (name, True)
    assert place.latitude == pytest.approx(lat, abs=0.05)
    assert place.longitude == pytest.approx(lon, abs=0.05)


async def test_an_unknown_place_stays_unresolved(tmp_path):
    place = await _resolver(tmp_path, []).resolve("Fakeland")
    assert (place.is_verified, place.latitude) == (False, None)


def _answer(name, kind, lat, lon, box=1.0):
    return {
        "lat": str(lat), "lon": str(lon), "name": name, "display_name": name, "addresstype": kind,
        "type": "city" if kind == "city" else "administrative", "address": {"country": "Türkiye"},
        "boundingbox": [str(lat - box), str(lat + box), str(lon - box), str(lon + box)],
    }


PROVINCE, CITY = _answer("Mardin", "province", 37.36, 40.90), _answer("Mardin", "city", 37.31, 40.74, 0.2)


async def test_the_city_is_meant_and_not_the_middle_of_its_province(tmp_path):
    place = await _resolver(tmp_path, [PROVINCE, _answer("Artuklu", "town", 37.32, 40.72), CITY]).resolve("Mardin")
    assert (place.latitude, place.longitude) == (37.31, 40.74)


@pytest.mark.parametrize("others", [
    [],
    [_answer("Mardin", "village", 32.5, -95.6)],  # the same name on another continent
    [_answer("Kayseri", "city", 37.4, 40.8)],
])
async def test_an_area_without_a_city_of_its_name_stays(tmp_path, others):
    assert (await _resolver(tmp_path, [PROVINCE, *others]).resolve("Mardin")).latitude == 37.36


async def test_an_area_stored_by_an_older_version_is_looked_up_once_more(tmp_path):
    resolver = _resolver(tmp_path, [PROVINCE], None, [PROVINCE, CITY])
    await resolver.resolve("Mardin")
    with sqlite3.connect(resolver.db_path) as conn:
        conn.execute("UPDATE place_resolution_cache SET data = json_remove(data, '$.city_checked')")
    assert (await resolver.resolve("Mardin")).latitude == 37.36  # the service is down
    assert (await resolver.resolve("Mardin")).latitude == 37.31
    assert (await resolver.resolve("Mardin")).latitude == 37.31
    assert resolver._client.calls == 3
