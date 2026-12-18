"""Live conditions for the destination (OpenWeatherMap), via utils/weather_info.WeatherForecastTool.

This is *current* weather only: it is shown as a snapshot and never used to claim anything about travel dates.
"""
from __future__ import annotations

import logging

from config.settings import Settings
from tools.resilience import TTLCache
from utils.weather_info import WeatherForecastTool

log = logging.getLogger("travel.tools.weather")
_cache = TTLCache(ttl=900)


def make_current_weather(settings: Settings):
    if not settings.openweather_api_key:
        return None
    service = WeatherForecastTool(settings.openweather_api_key)

    def current_weather(city: str) -> dict | None:
        """-> {"temp_c": float, "description": str} or None."""
        if not city:
            return None
        if (hit := _cache.get(city.lower())) is not None:
            return hit or None
        try:
            data = service.get_current_weather(city) or {}
            temp = data["main"]["temp"]
            out = {"temp_c": round(temp - 273.15 if temp > 150 else temp, 1),   # API default unit is Kelvin
                   "description": (data.get("weather") or [{}])[0].get("description", "")}
        except Exception:
            log.info("current weather unavailable for %s", city)
            out = {}
        _cache.set(city.lower(), out)
        return out or None

    return current_weather
