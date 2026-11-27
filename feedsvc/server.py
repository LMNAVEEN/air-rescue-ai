"""AeroStream Live Ops Feed - the external real-time data provider AIR-RESCUE consumes.

API-key protected (header X-API-Key). Every request returns fresh, continuously changing readings:
  GET /v1/weather?airports=MAA,DEL     weather per airport (real Open-Meteo baseline when online + live variation,
                                        with storm / fog cells that drift across the network)
  GET /v1/telemetry?aircraft=AC101,..  engine vibration + hydraulic temperature per aircraft (occasional real faults
                                        that persist across consecutive readings)
  GET /v1/flights?ids=FL101,..         flight status (small delays; occasional large operational delays)
Run:  python -m uvicorn feedsvc.server:app --port 8020
"""
import json
import os
import random
import threading
import time
import urllib.request
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException, Query

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # pragma: no cover
    pass

API_KEY = os.getenv("FEED_API_KEY", "ars-live-7f3c9a2e5b")
STORM_PROB = float(os.getenv("FEED_STORM_PROB", "0.008"))      # chance per weather request that a new weather cell forms
FAULT_PROB = float(os.getenv("FEED_FAULT_PROB", "0.01"))      # chance per telemetry request that an aircraft develops a fault
BIG_DELAY_PROB = float(os.getenv("FEED_BIG_DELAY_PROB", "0.003"))

COORDS = {"MAA": (12.99, 80.17), "DEL": (28.56, 77.10), "BOM": (19.09, 72.87), "BLR": (13.20, 77.70), "HYD": (17.24, 78.43),
          "CCU": (22.65, 88.45), "COK": (10.15, 76.39), "AMD": (23.07, 72.63), "PNQ": (18.58, 73.92), "GOI": (15.38, 73.83)}
CLIMATE = {k: {"rainfall_mm_h": 0.6, "wind_gust_kmh": 16.0, "visibility_km": 8.0} for k in COORDS}
CLIMATE["DEL"]["visibility_km"] = 5.0

app = FastAPI(title="AeroStream Live Ops Feed", version="2.1")
rng = random.Random()
lock = threading.Lock()
walk: dict[str, dict] = {}
cell: dict = {}                 # active storm / fog cell
faults: dict[str, int] = {}     # aircraft -> remaining faulty readings
baseline: dict[str, dict] = {}  # latest real Open-Meteo values
stats = {"requests": 0, "started": time.time()}


def _auth(key: str) -> None:
    stats["requests"] += 1
    if key != API_KEY:
        raise HTTPException(status_code=401, detail="invalid or missing API key")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _refresh_baseline() -> None:
    """Pull real current conditions from Open-Meteo every 15 minutes (silently keeps climatology when offline)."""
    while True:
        for code, (lat, lon) in COORDS.items():
            url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                   "&current=precipitation,wind_gusts_10m,visibility")
            try:
                with urllib.request.urlopen(url, timeout=4) as r:
                    cur = json.loads(r.read())["current"]
                baseline[code] = {"rainfall_mm_h": float(cur.get("precipitation") or 0.0),
                                  "wind_gust_kmh": float(cur.get("wind_gusts_10m") or 12.0),
                                  "visibility_km": min(10.0, float(cur.get("visibility") or 10000) / 1000)}
            except Exception:
                pass
        time.sleep(900)


threading.Thread(target=_refresh_baseline, daemon=True).start()


@app.get("/v1/health")
def health():
    return {"status": "ok", "provider": "AeroStream Live Ops Feed", "uptime_s": int(time.time() - stats["started"]),
            "requests": stats["requests"], "real_weather_baseline": sorted(baseline)}


@app.get("/v1/weather")
def weather(airports: str = Query(...), x_api_key: str = Header(default="")):
    _auth(x_api_key)
    codes = [c for c in airports.split(",") if c in COORDS]
    with lock:
        if not cell and codes and rng.random() < STORM_PROB:
            cell.update(airport=rng.choice(codes), kind=rng.choice(["rain", "rain", "wind", "visibility"]), left=rng.randint(6, 12))
        out = []
        for c in codes:
            base = baseline.get(c, CLIMATE[c])
            w = walk.setdefault(c, dict(base))
            w["rainfall_mm_h"] = max(0.0, 0.7 * w["rainfall_mm_h"] + 0.3 * base["rainfall_mm_h"] + rng.gauss(0, 0.3))
            w["wind_gust_kmh"] = max(0.0, 0.7 * w["wind_gust_kmh"] + 0.3 * base["wind_gust_kmh"] + rng.gauss(0, 2.0))
            w["visibility_km"] = min(10.0, max(0.5, 0.7 * w["visibility_km"] + 0.3 * base["visibility_km"] + rng.gauss(0, 0.2)))
            r = {k: round(v, 1) for k, v in w.items()}
            if cell and cell["airport"] == c:
                if cell["kind"] == "rain":
                    r.update(rainfall_mm_h=round(rng.uniform(22, 40), 1), wind_gust_kmh=round(rng.uniform(35, 55), 1), visibility_km=round(rng.uniform(1.8, 3.5), 1))
                elif cell["kind"] == "wind":
                    r.update(wind_gust_kmh=round(rng.uniform(55, 72), 1), rainfall_mm_h=round(rng.uniform(3, 9), 1))
                else:
                    r.update(visibility_km=round(rng.uniform(0.6, 1.6), 1))
            out.append({"airport": c, "ts": _now(), **r, "baseline": "open-meteo" if c in baseline else "climatology"})
        if cell:
            cell["left"] -= 1
            if cell["left"] <= 0:
                cell.clear()
    return {"provider": "AeroStream Live Ops Feed", "ts": _now(), "data": out}


@app.get("/v1/telemetry")
def telemetry(aircraft: str = Query(...), x_api_key: str = Header(default="")):
    _auth(x_api_key)
    ids = [a for a in aircraft.split(",") if a]
    with lock:
        healthy = [a for a in ids if a not in faults]
        if healthy and rng.random() < FAULT_PROB:
            faults[rng.choice(healthy)] = rng.randint(5, 8)
        out = []
        for a in ids:
            vib, hyd = max(0.5, rng.gauss(3.4, 0.5)), rng.gauss(72, 3)
            if a in faults:
                vib = rng.uniform(7.6, 9.8)
                faults[a] -= 1
                if faults[a] <= 0:
                    del faults[a]
            out.append({"aircraft": a, "ts": _now(), "engine_vibration": round(vib, 2), "hydraulic_temp": round(hyd, 1)})
    return {"provider": "AeroStream Live Ops Feed", "ts": _now(), "data": out}


@app.get("/v1/flights")
def flights(ids: str = Query(...), x_api_key: str = Header(default="")):
    _auth(x_api_key)
    out = []
    for f in [x for x in ids.split(",") if x]:
        delay = 0
        if rng.random() < 0.2:
            delay = rng.randint(1, 12)
        if rng.random() < BIG_DELAY_PROB:
            delay = rng.randint(35, 95)
        out.append({"flight": f, "ts": _now(), "delay_minutes": delay})
    return {"provider": "AeroStream Live Ops Feed", "ts": _now(), "data": out}
