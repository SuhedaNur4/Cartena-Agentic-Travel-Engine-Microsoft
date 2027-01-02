"""The weather endpoint reports measured values and says where they come from."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from backend.api.v1.routers import weather as weather_router

TODAY = datetime.now(timezone.utc).date()


@pytest.fixture
def ask(monkeypatch):
    async def ask(day: date, *, offline=False, archive=True, wind=27.4, rain=0.0, chance=None):
        def answer(request):
            if offline or ("archive" in request.url.host and not archive):
                raise httpx.ConnectError("offline")
            return httpx.Response(200, json={"daily": {
                "time": ["x"], "temperature_2m_max": [20.0], "temperature_2m_min": [10.0],
                "precipitation_sum": [rain], "weather_code": [0],
                # Like the real service: only what was asked for
                **({"precipitation_probability_max": [chance]} if "probability" in str(request.url) else {}),
                **({"wind_speed_10m_max": [wind]} if "wind_speed_10m_max" in str(request.url) else {}),
            }})

        client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        monkeypatch.setattr(weather_router._weather_adapter, "_client", client)
        result = await weather_router.get_weather(
            city="Rome", lat=41.9, lon=12.5, start_date=day.isoformat(), days=1, place_resolver=None
        )
        return result.days[0]

    return ask


async def test_near_date_is_a_forecast(ask):
    day = await ask(TODAY + timedelta(days=3))
    assert (day.source, day.observed_on) == ("forecast", None)


async def test_far_date_names_the_year_it_was_measured_in(ask):
    target = TODAY + timedelta(days=100)
    day = await ask(target)
    assert day.source == "past_year" and day.date == target.isoformat()
    assert date.fromisoformat(day.observed_on) < TODAY


async def test_todays_forecast_is_no_forecast_for_another_date(ask):
    assert (await ask(TODAY + timedelta(days=100), archive=False)).source == "estimate"


async def test_placeholder_values_are_marked(ask):
    assert (await ask(TODAY + timedelta(days=3), offline=True)).source == "estimate"


@pytest.mark.parametrize("days_ahead", [3, 100])
async def test_wind_is_the_measured_one(ask, days_ahead):
    assert (await ask(TODAY + timedelta(days=days_ahead))).wind == 27.4


async def test_unknown_wind_is_not_made_up(ask):
    assert (await ask(TODAY + timedelta(days=3), wind=None)).wind is None
    assert (await ask(TODAY + timedelta(days=3), offline=True)).wind is None


async def test_forecast_has_the_chance_of_rain(ask):
    day = await ask(TODAY + timedelta(days=3), rain=2.0, chance=35)
    assert (day.precip, day.precip_mm) == (35, 2.0)


@pytest.mark.parametrize("rain", [0.0, 2.0, 40.0])
async def test_past_year_has_the_measured_rain_and_no_percentage(ask, rain):
    day = await ask(TODAY + timedelta(days=100), rain=rain, chance=35)
    assert (day.precip, day.precip_mm) == (None, rain)


async def test_no_rain_figure_without_data_for_the_date(ask):
    for day in (await ask(TODAY + timedelta(days=100), archive=False, rain=2.0, chance=35),
                await ask(TODAY + timedelta(days=3), offline=True)):
        assert (day.precip, day.precip_mm) == (None, None)


class Places:
    """Knows Turkey, no other place."""

    async def resolve(self, query):
        return SimpleNamespace(name="Turkey", latitude=39.0, longitude=35.0) if query == "Turkey" else None


@pytest.mark.parametrize("city", ["Nowhereville", "Nowhereville, Turkey", "Nowhereville (old town)"])
async def test_unknown_place_never_gets_the_weather_of_another(city):
    with pytest.raises(HTTPException) as error:
        await weather_router.get_weather(
            city=city, lat=None, lon=None, start_date=None, days=1, place_resolver=Places()
        )
    assert error.value.status_code == 404
