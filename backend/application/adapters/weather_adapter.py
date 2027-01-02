"""
Online Adapter: Weather Integration using Open-Meteo API.
Provides structured weather context for prompt building.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import httpx
import logging

logger = logging.getLogger(__name__)


@dataclass
class WeatherDayContext:
    day_offset: int
    date: date
    temperature_min: float
    temperature_max: float
    precipitation_probability: int | None
    precipitation_mm: float
    weather_code: int
    is_forecast: bool
    observed_on: date | None = None  # the past day the values were measured on
    wind_speed_max: float | None = None  # km/h

    @property
    def weather_description(self) -> str:
        # WMO Weather interpretation codes (WW)
        codes = {
            0: "Clear sky",
            1: "Mainly clear",
            2: "Partly cloudy",
            3: "Overcast",
            45: "Fog",
            48: "Depositing rime fog",
            51: "Light drizzle",
            53: "Moderate drizzle",
            55: "Dense drizzle",
            56: "Light freezing drizzle",
            57: "Dense freezing drizzle",
            61: "Slight rain",
            63: "Moderate rain",
            65: "Heavy rain",
            66: "Light freezing rain",
            67: "Heavy freezing rain",
            71: "Slight snow fall",
            73: "Moderate snow fall",
            75: "Heavy snow fall",
            77: "Snow grains",
            80: "Slight rain showers",
            81: "Moderate rain showers",
            82: "Violent rain showers",
            85: "Slight snow showers",
            86: "Heavy snow showers",
            95: "Thunderstorm",
            96: "Thunderstorm with slight hail",
            99: "Thunderstorm with heavy hail",
        }
        if self.weather_code in codes:
            return codes[self.weather_code]
        # Resilient fallback based on precipitation
        if self.precipitation_mm > 5.0:
            return "Rain showers"
        if self.precipitation_mm > 0.0:
            return "Light rain"
        return "Partly cloudy"

    @property
    def recommendation(self) -> str:
        if self.precipitation_mm > 5.0 or self.weather_code in [65, 75, 95]:
            return "Prefer indoor activities due to heavy precipitation."
        if self.weather_code in [61, 63]:
            return "Include mix of indoor and outdoor activities. Bring an umbrella."
        if self.temperature_max > 30:
            return "Plan outdoor activities for morning/evening. Avoid midday sun."
        if self.temperature_max < 5:
            return "Plan warm indoor breaks. Dress in layers."
        return "Ideal weather for outdoor sightseeing."

    def to_prompt_string(self) -> str:
        rain_info = (
            f", {self.precipitation_mm}mm rain" if self.precipitation_mm > 0 else ""
        )
        return f"Day {self.day_offset + 1} ({self.date}): {self.temperature_min}-{self.temperature_max}°C, {self.weather_description}{rain_info}. Rec: {self.recommendation}"


from backend.application.ports.online_adapter_port import IOnlineAdapter


def _first_number(values: list | None) -> float | None:
    return float(values[0]) if values and values[0] is not None else None


class WeatherAdapter(IOnlineAdapter):
    """Fetches weather data from Open-Meteo."""

    def __init__(self):
        self._client = httpx.AsyncClient(timeout=10.0)

    @property
    def name(self) -> str:
        return "weather"

    async def is_available(self) -> bool:
        return True

    async def fetch(self, query: str, context: dict) -> list[str]:
        # Expect context to contain lat, lon, start_date, duration_days
        # Fallback to empty if not provided
        lat = context.get("lat")
        lon = context.get("lon")
        start_date_str = context.get("start_date")
        duration_days = context.get("duration_days")

        if not lat or not lon or not start_date_str or not duration_days:
            return []

        # Parse start_date from string
        try:
            if isinstance(start_date_str, date):
                start_date = start_date_str
            else:
                start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except Exception:
            return []

        weather_text = await self.get_weather_context(
            lat, lon, start_date, duration_days
        )
        if weather_text:
            return [weather_text]
        return []

    async def get_weather_day(
        self, lat: float, lon: float, target_date: date, day_offset: int = 0
    ) -> WeatherDayContext | None:
        """
        Fetches structured weather data for a single day and location.
        Uses forecast if within 16 days horizon, otherwise historical archive.
        """
        today = datetime.now(timezone.utc).date()
        days_ahead = (target_date - today).days
        try:
            if 0 <= days_ahead <= 15:
                res = await self._fetch_forecast(lat, lon, target_date, day_offset)
                if res:
                    return res
            # Otherwise try historical archive or current forecast fallback
            hist = await self._fetch_historical(lat, lon, target_date, day_offset)
            if hist:
                return hist
            # Fallback to current day forecast if historical was unavailable
            return await self._fetch_forecast(lat, lon, today, day_offset)
        except Exception as e:
            logger.warning(f"Weather fetch failed for ({lat}, {lon}) on {target_date}: {e}")
            try:
                # Ultimate fallback: fetch today's forecast
                return await self._fetch_forecast(lat, lon, today, day_offset)
            except Exception:
                return None

    async def get_weather_context(
        self, lat: float, lon: float, start_date: date, duration_days: int
    ) -> str:
        """
        Gets weather context. Tries to use forecast if within horizon,
        otherwise falls back to historical data from previous years.
        """
        contexts = []
        for i in range(duration_days):
            target_date = start_date + timedelta(days=i)
            ctx = await self.get_weather_day(lat, lon, target_date, i)
            if ctx:
                contexts.append(ctx.to_prompt_string())

        if not contexts:
            return ""

        return "### Weather Context\n" + "\n\n".join(contexts)

    async def _fetch_forecast(
        self, lat: float, lon: float, target_date: date, day_offset: int
    ) -> WeatherDayContext | None:
        url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code,wind_speed_10m_max&timezone=auto&start_date={target_date}&end_date={target_date}"
        res = await self._client.get(url)
        res.raise_for_status()
        data = res.json()

        daily = data.get("daily", {})
        if not daily or not daily.get("time"):
            return None

        w_codes = daily.get("weather_code", daily.get("weathercode", [0]))
        prob_list = daily.get("precipitation_probability_max", [None])
        p_sum_list = daily.get("precipitation_sum", [0.0])
        t_max_list = daily.get("temperature_2m_max", [22.0])
        t_min_list = daily.get("temperature_2m_min", [16.0])

        return WeatherDayContext(
            day_offset=day_offset,
            date=target_date,
            temperature_max=float(t_max_list[0]) if t_max_list and t_max_list[0] is not None else 22.0,
            temperature_min=float(t_min_list[0]) if t_min_list and t_min_list[0] is not None else 16.0,
            precipitation_probability=int(prob_list[0]) if prob_list and prob_list[0] is not None else None,
            precipitation_mm=float(p_sum_list[0]) if p_sum_list and p_sum_list[0] is not None else 0.0,
            weather_code=int(w_codes[0]) if w_codes and w_codes[0] is not None else 0,
            is_forecast=True,
            wind_speed_max=_first_number(daily.get("wind_speed_10m_max")),
        )

    async def _fetch_historical(
        self, lat: float, lon: float, target_date: date, day_offset: int
    ) -> WeatherDayContext | None:
        today = datetime.now(timezone.utc).date()
        safe_year = target_date.year - 1
        if safe_year >= today.year:
            safe_year = today.year - 1
        try:
            historical_date = target_date.replace(year=safe_year)
        except ValueError:
            historical_date = date(safe_year, target_date.month, 28)

        # Archive only contains dates up to yesterday
        if historical_date >= today:
            historical_date = historical_date.replace(year=historical_date.year - 1)

        url = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={historical_date}&end_date={historical_date}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,wind_speed_10m_max&timezone=auto"
        res = await self._client.get(url)
        res.raise_for_status()
        data = res.json()

        daily = data.get("daily", {})
        if not daily or not daily.get("time"):
            return None

        w_codes = daily.get("weather_code", daily.get("weathercode", [0]))
        p_sum_list = daily.get("precipitation_sum", [0.0])
        t_max_list = daily.get("temperature_2m_max", [22.0])
        t_min_list = daily.get("temperature_2m_min", [16.0])

        return WeatherDayContext(
            day_offset=day_offset,
            date=target_date,
            temperature_max=float(t_max_list[0]) if t_max_list and t_max_list[0] is not None else 22.0,
            temperature_min=float(t_min_list[0]) if t_min_list and t_min_list[0] is not None else 16.0,
            precipitation_probability=None,  # Historical doesn't have probability
            precipitation_mm=float(p_sum_list[0]) if p_sum_list and p_sum_list[0] is not None else 0.0,
            weather_code=int(w_codes[0]) if w_codes and w_codes[0] is not None else 0,
            is_forecast=False,
            observed_on=historical_date,
            wind_speed_max=_first_number(daily.get("wind_speed_10m_max")),
        )
