"""
Weather MCP Server — wraps the Open-Meteo API and exposes four tools via SSE transport.

Tools:
  • get_current_weather   — current conditions for any location
  • get_weather_forecast  — multi-day forecast (1–16 days)
  • compare_weather       — side-by-side comparison of two locations
  • get_astronomy_info    — sunrise, sunset, and daylight hours
"""

import asyncio
import os

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("weather-mcp-server")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

# WMO Weather Interpretation Codes → human-readable description
WMO_DESCRIPTIONS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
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


def _c_to_f(c: float) -> float:
    return round(c * 9 / 5 + 32, 1)


async def _geocode(location: str) -> tuple[float, float, str]:
    """Resolve a place name to (lat, lon, display_name)."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            GEOCODING_URL,
            params={"name": location, "count": 1, "language": "en", "format": "json"},
        )
        r.raise_for_status()
        data = r.json()

    if not data.get("results"):
        raise ValueError(
            f"Location '{location}' not found. Try a different city name or spelling."
        )

    res = data["results"][0]
    parts = [res["name"], res.get("admin1", ""), res.get("country", "")]
    display = ", ".join(p for p in parts if p)
    return res["latitude"], res["longitude"], display


async def _fetch_current(lat: float, lon: float, place: str) -> dict:
    """Internal helper — fetches current weather given coordinates."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            WEATHER_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "wind_speed_10m,weather_code,precipitation,surface_pressure"
                ),
                "timezone": "auto",
                "wind_speed_unit": "kmh",
            },
        )
        r.raise_for_status()
        data = r.json()

    cur = data["current"]
    code = cur["weather_code"]
    temp_c = cur["temperature_2m"]
    feels_c = cur["apparent_temperature"]

    return {
        "location": place,
        "coordinates": {"latitude": lat, "longitude": lon},
        "temperature": {"celsius": temp_c, "fahrenheit": _c_to_f(temp_c)},
        "feels_like": {"celsius": feels_c, "fahrenheit": _c_to_f(feels_c)},
        "humidity_percent": cur["relative_humidity_2m"],
        "wind_speed_kmh": cur["wind_speed_10m"],
        "precipitation_mm": cur["precipitation"],
        "pressure_hpa": cur["surface_pressure"],
        "condition": WMO_DESCRIPTIONS.get(code, f"Unknown (code {code})"),
        "weather_code": code,
        "observation_time": cur["time"],
        "timezone": data["timezone"],
    }


# ─── MCP Tools ────────────────────────────────────────────────────────────────

@mcp.tool()
async def get_current_weather(location: str) -> dict:
    """
    Get current weather conditions for any city or location worldwide.

    Returns temperature (°C and °F), feels-like, humidity, wind speed,
    precipitation, pressure, and a plain-English weather description.

    Args:
        location: City name or place (e.g. "London", "New York", "Tokyo")
    """
    lat, lon, place = await _geocode(location)
    return await _fetch_current(lat, lon, place)


@mcp.tool()
async def get_weather_forecast(location: str, days: int = 7) -> dict:
    """
    Get a multi-day weather forecast (up to 16 days) for any location.

    Returns daily high/low temperatures, precipitation, max wind speed,
    sunrise, and sunset times.

    Args:
        location: City name or place
        days: Number of forecast days, 1–16 (default 7)
    """
    days = max(1, min(16, days))
    lat, lon, place = await _geocode(location)

    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            WEATHER_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": (
                    "temperature_2m_max,temperature_2m_min,precipitation_sum,"
                    "weather_code,wind_speed_10m_max,sunrise,sunset"
                ),
                "forecast_days": days,
                "timezone": "auto",
                "wind_speed_unit": "kmh",
            },
        )
        r.raise_for_status()
        data = r.json()

    daily = data["daily"]
    forecast = []
    for i in range(len(daily["time"])):
        code = daily["weather_code"][i]
        max_c = daily["temperature_2m_max"][i]
        min_c = daily["temperature_2m_min"][i]
        forecast.append(
            {
                "date": daily["time"][i],
                "condition": WMO_DESCRIPTIONS.get(code, f"Code {code}"),
                "temp_max": {"celsius": max_c, "fahrenheit": _c_to_f(max_c)},
                "temp_min": {"celsius": min_c, "fahrenheit": _c_to_f(min_c)},
                "precipitation_mm": daily["precipitation_sum"][i],
                "max_wind_kmh": daily["wind_speed_10m_max"][i],
                "sunrise": daily["sunrise"][i],
                "sunset": daily["sunset"][i],
            }
        )

    return {
        "location": place,
        "forecast_days": days,
        "timezone": data["timezone"],
        "forecast": forecast,
    }


@mcp.tool()
async def compare_weather(location1: str, location2: str) -> dict:
    """
    Compare current weather conditions between two locations side-by-side.

    Useful for questions like "Is it warmer in Miami or New York?"

    Args:
        location1: First city or place name
        location2: Second city or place name
    """
    (lat1, lon1, place1), (lat2, lon2, place2) = await asyncio.gather(
        _geocode(location1), _geocode(location2)
    )
    w1, w2 = await asyncio.gather(
        _fetch_current(lat1, lon1, place1),
        _fetch_current(lat2, lon2, place2),
    )

    diff = round(w1["temperature"]["celsius"] - w2["temperature"]["celsius"], 1)
    warmer = w1["location"] if diff > 0 else w2["location"]
    abs_diff = abs(diff)

    return {
        place1: w1,
        place2: w2,
        "comparison_summary": {
            "temperature_difference_celsius": abs_diff,
            "warmer_location": warmer,
            "narrative": (
                f"{warmer} is warmer by {abs_diff}°C / {round(abs_diff * 9/5, 1)}°F."
            ),
        },
    }


@mcp.tool()
async def get_astronomy_info(location: str) -> dict:
    """
    Get astronomical data for today at a location: sunrise, sunset,
    total daylight hours, and actual sunshine hours.

    Args:
        location: City name or place
    """
    lat, lon, place = await _geocode(location)

    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            WEATHER_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": "sunrise,sunset,daylight_duration,sunshine_duration",
                "forecast_days": 1,
                "timezone": "auto",
            },
        )
        r.raise_for_status()
        data = r.json()

    daily = data["daily"]
    daylight_h = round(daily["daylight_duration"][0] / 3600, 2)
    sunshine_h = round(daily["sunshine_duration"][0] / 3600, 2)

    return {
        "location": place,
        "date": daily["time"][0],
        "timezone": data["timezone"],
        "sunrise": daily["sunrise"][0],
        "sunset": daily["sunset"][0],
        "daylight_hours": daylight_h,
        "sunshine_hours": sunshine_h,
        "cloud_cover_estimate": f"{round((1 - sunshine_h / daylight_h) * 100)}%" if daylight_h > 0 else "N/A",
    }


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_PORT", "8001"))
    print(f"Starting Weather MCP Server on http://{host}:{port}")
    mcp.run(transport="sse")
