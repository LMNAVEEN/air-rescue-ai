"""Current weather per airport. Priority: an active scenario override > the latest live-feed reading >
Open-Meteo (if enabled) > cached fixture."""
import json
import threading
import urllib.request

from .. import config
from ..database import mock_data as md

COORDS = {"MAA": (12.99, 80.17), "DEL": (28.56, 77.10), "BOM": (19.09, 72.87), "BLR": (13.20, 77.70), "HYD": (17.24, 78.43),
          "CCU": (22.65, 88.45), "COK": (10.15, 76.39), "AMD": (23.07, 72.63), "PNQ": (18.58, 73.92), "GOI": (15.38, 73.83)}
_lock = threading.Lock()
_sim_override: dict[str, dict] = {}
_live: dict[str, dict] = {}


def set_simulated(location: str, scenario: str) -> dict:
    fx = md.WEATHER_FIXTURES.get(location, {}).get(scenario) or dict(md.DEFAULT_WEATHER)
    with _lock:
        _sim_override[location] = dict(fx)
    return get_weather(location)


def clear_simulated(location: str) -> None:
    with _lock:
        _sim_override.pop(location, None)


def overridden(location: str) -> bool:
    return location in _sim_override


def set_live(location: str, reading: dict) -> None:
    with _lock:
        _live[location] = dict(reading)


def reset() -> None:
    with _lock:
        _sim_override.clear()
        _live.clear()


def _open_meteo(location: str) -> dict | None:
    if location not in COORDS:
        return None
    lat, lon = COORDS[location]
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&current=precipitation,wind_gusts_10m,visibility")
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            cur = json.loads(r.read())["current"]
        return {"rainfall_mm_h": cur.get("precipitation", 0.0), "wind_gust_kmh": cur.get("wind_gusts_10m", 0.0),
                "visibility_km": (cur.get("visibility") or 10000) / 1000}
    except Exception:
        return None


def get_weather(location: str) -> dict:
    with _lock:
        ov, live = _sim_override.get(location), _live.get(location)
    if ov:
        return {"location": location, **ov, "source": "scenario"}
    if live:
        return {"location": location, **{k: live[k] for k in ("rainfall_mm_h", "wind_gust_kmh", "visibility_km")},
                "source": live.get("source", "live feed"), "ts": live.get("ts")}
    if config.USE_LIVE_WEATHER:
        om = _open_meteo(location)
        if om:
            return {"location": location, **om, "source": "open-meteo"}
    fx = md.WEATHER_FIXTURES.get(location, {}).get("normal") or md.DEFAULT_WEATHER
    return {"location": location, **fx, "source": "cached"}


def all_current() -> list[dict]:
    return [get_weather(code) for code in md.AIRPORTS]
